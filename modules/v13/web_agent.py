# -*- coding: utf-8 -*-
"""
JARVIS v13 — Web Agent
═══════════════════════════════════════════════════════════════════════════════
Playwright-powered task executor.
Search, compare prices, check statuses, fill forms.
Screenshots every step. Never auto-confirms purchases.

Requires: playwright (already installed for v12 Relax Mode)
"""

from __future__ import annotations

import tempfile
import time
from pathlib import Path
from typing import Any, Callable

try:
    from playwright.sync_api import sync_playwright, Page, Browser
    _HAS_PLAYWRIGHT = True
except ImportError:
    _HAS_PLAYWRIGHT = False


class WebAgent:
    """
    Performs web-based tasks on behalf of the user.
    All actions are logged and screenshotted for approval.
    """

    def __init__(self, screenshot_dir: Path | None = None):
        self.screenshot_dir = screenshot_dir or Path("outputs/screenshots")
        self.screenshot_dir.mkdir(parents=True, exist_ok=True)
        self._pw = None
        self._browser = None

    def available(self) -> bool:
        return _HAS_PLAYWRIGHT

    def _ensure_browser(self):
        """Lazy-init Playwright browser."""
        if self._browser is None and _HAS_PLAYWRIGHT:
            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.launch(
                headless=True,
                args=["--disable-gpu", "--no-sandbox"],
            )
        return self._browser

    def _close_browser(self):
        """Clean shutdown."""
        if self._browser:
            try:
                self._browser.close()
            except Exception:
                pass
            self._browser = None
        if self._pw:
            try:
                self._pw.stop()
            except Exception:
                pass
            self._pw = None

    def _screenshot(self, page: Page, step_name: str) -> Path:
        """Take a screenshot and return the path."""
        ts = int(time.time())
        safe_name = "".join(c if c.isalnum() else "_" for c in step_name)[:30]
        path = self.screenshot_dir / f"{ts}_{safe_name}.png"
        page.screenshot(path=str(path))
        return path

    # ── Public actions ──────────────────────────────────────────────────────────

    def search_and_compare(
        self,
        query: str,
        sites: list[str] | None = None,
    ) -> dict[str, Any]:
        """
        Search multiple sites and extract price/feature data.
        Returns structured comparison data.
        """
        if not self.available():
            return {"status": "unavailable", "reason": "Playwright not installed"}

        sites = sites or ["amazon.com", "newegg.com", "bestbuy.com"]
        results: list[dict] = []

        try:
            browser = self._ensure_browser()
            context = browser.new_context(viewport={"width": 1280, "height": 900})
            page = context.new_page()

            for site in sites[:3]:  # limit to 3 for speed
                try:
                    url = f"https://{site}/s?k={query.replace(' ', '+')}"
                    page.goto(url, timeout=15000)
                    page.wait_for_load_state("domcontentloaded", timeout=10000)
                    self._screenshot(page, f"search_{site}")

                    # Extract prices (very site-specific, this is a heuristic)
                    prices = page.locator("text=/\\$[\\d,]+\\.\\d{2}/i").all_text_contents()[:5]
                    titles = page.locator("h2, [data-testid='product-title'], .sr-item-title").all_text_contents()[:5]

                    results.append({
                        "site": site,
                        "prices": prices,
                        "titles": titles[:3],
                    })
                except Exception as e:
                    results.append({"site": site, "error": str(e)})

            context.close()

            # Build summary
            cheapest = None
            for r in results:
                if "prices" in r and r["prices"]:
                    for p in r["prices"]:
                        try:
                            val = float(p.replace("$", "").replace(",", ""))
                            if cheapest is None or val < cheapest[0]:
                                cheapest = (val, r["site"], p)
                        except ValueError:
                            pass

            summary = f"Compared {len(sites)} sites for '{query}'."
            if cheapest:
                summary += f" Best price: {cheapest[2]} on {cheapest[1]}."

            return {
                "status": "ok",
                "summary": summary,
                "results": results,
                "screenshots": list(self.screenshot_dir.glob("*.png")),
            }

        except Exception as e:
            return {"status": "error", "reason": str(e)}
        finally:
            self._close_browser()

    def check_status(self, url: str, extract_selectors: dict[str, str] | None = None) -> dict[str, Any]:
        """
        Navigate to a page and extract status information.
        Use cases: flight status, delivery tracking, order status.
        """
        if not self.available():
            return {"status": "unavailable", "reason": "Playwright not installed"}

        try:
            browser = self._ensure_browser()
            context = browser.new_context(viewport={"width": 1280, "height": 900})
            page = context.new_page()

            page.goto(url, timeout=20000)
            page.wait_for_load_state("domcontentloaded", timeout=15000)
            self._screenshot(page, "status_check")

            # Extract requested data
            extracted = {}
            if extract_selectors:
                for name, selector in extract_selectors.items():
                    try:
                        el = page.locator(selector).first
                        extracted[name] = el.text_content(timeout=5000) or "N/A"
                    except Exception:
                        extracted[name] = "N/A"
            else:
                # Default: extract page title and any status-looking text
                extracted["title"] = page.title()
                status_texts = page.locator("text=/(status|delivered|shipped|arrived|delayed|on time)/i").all_text_contents()[:3]
                extracted["status_hints"] = status_texts

            context.close()

            summary = f"Checked {url}. Status: {extracted.get('status', 'page loaded successfully')}."
            return {
                "status": "ok",
                "summary": summary,
                "extracted": extracted,
                "screenshot": str(self._screenshot(page, "final_status")),
            }

        except Exception as e:
            return {"status": "error", "reason": str(e)}
        finally:
            self._close_browser()

    def fill_form(
        self,
        url: str,
        fields: dict[str, str],
        submit_selector: str | None = None,
    ) -> dict[str, Any]:
        """
        Fill a web form and screenshot the result BEFORE submitting.
        Never auto-submits — returns screenshot for user approval.
        """
        if not self.available():
            return {"status": "unavailable", "reason": "Playwright not installed"}

        try:
            browser = self._ensure_browser()
            context = browser.new_context(viewport={"width": 1280, "height": 900})
            page = context.new_page()

            page.goto(url, timeout=20000)
            page.wait_for_load_state("domcontentloaded", timeout=15000)

            # Fill each field
            filled = []
            for selector, value in fields.items():
                try:
                    page.locator(selector).fill(value)
                    filled.append(selector)
                except Exception as e:
                    filled.append(f"{selector}: FAILED ({e})")

            self._screenshot(page, "form_filled")

            context.close()

            summary = (
                f"Form filled on {url}. {len(filled)} fields populated. "
                f"Screenshot saved. Say 'confirm' to submit, or tell me what to change."
            )
            return {
                "status": "ok",
                "summary": summary,
                "filled_fields": filled,
                "screenshots": list(self.screenshot_dir.glob("*.png")),
            }

        except Exception as e:
            return {"status": "error", "reason": str(e)}
        finally:
            self._close_browser()

    def book_appointment(
        self,
        url: str,
        details: dict[str, str],
    ) -> dict[str, Any]:
        """
        Navigate to a booking page, fill in details, and screenshot for approval.
        Never auto-submits — user must say 'confirm' to finalize.

        details keys (flexible mapping):
            date, time, party_size, name, phone, email, notes
        """
        if not self.available():
            return {"status": "unavailable", "reason": "Playwright not installed"}

        try:
            browser = self._ensure_browser()
            context = browser.new_context(viewport={"width": 1280, "height": 900})
            page = context.new_page()

            page.goto(url, timeout=20000)
            page.wait_for_load_state("domcontentloaded", timeout=15000)
            self._screenshot(page, "booking_page_loaded")

            # Heuristic form filling — try common selectors
            filled = []
            field_map = {
                "date": [
                    'input[type="date"]',
                    'input[name*="date" i]',
                    'input[id*="date" i]',
                    'input[placeholder*="date" i]',
                ],
                "time": [
                    'input[type="time"]',
                    'select[name*="time" i]',
                    'input[name*="time" i]',
                ],
                "party_size": [
                    'select[name*="party" i]',
                    'select[name*="guest" i]',
                    'input[name*="party" i]',
                    'input[name*="guest" i]',
                ],
                "name": [
                    'input[name*="name" i]',
                    'input[placeholder*="name" i]',
                    'input[id*="name" i]',
                    'input[type="text"]:first-of-type',
                ],
                "phone": [
                    'input[type="tel"]',
                    'input[name*="phone" i]',
                    'input[name*="tel" i]',
                ],
                "email": [
                    'input[type="email"]',
                    'input[name*="email" i]',
                ],
                "notes": [
                    'textarea[name*="note" i]',
                    'textarea[name*="request" i]',
                    'textarea',
                ],
            }

            for key, selectors in field_map.items():
                value = details.get(key)
                if not value:
                    continue
                for sel in selectors:
                    try:
                        locator = page.locator(sel).first
                        if locator.count() > 0:
                            locator.fill(str(value))
                            filled.append(f"{key} → {sel}")
                            break
                    except Exception:
                        continue

            self._screenshot(page, "booking_form_filled")
            context.close()

            summary = (
                f"Booking form on {url} filled with {len(filled)} fields. "
                f"Screenshot saved. Say 'confirm booking' when you're ready, "
                f"or tell me what to change."
            )
            return {
                "status": "ok",
                "summary": summary,
                "filled_fields": filled,
                "details": details,
                "screenshots": list(self.screenshot_dir.glob("*.png")),
            }

        except Exception as e:
            return {"status": "error", "reason": str(e)}
        finally:
            self._close_browser()

    def get_screenshot(self, url: str) -> dict[str, Any]:
        """Simple screenshot of a URL."""
        if not self.available():
            return {"status": "unavailable"}

        try:
            browser = self._ensure_browser()
            context = browser.new_context(viewport={"width": 1280, "height": 900})
            page = context.new_page()
            page.goto(url, timeout=20000)
            page.wait_for_load_state("domcontentloaded", timeout=15000)
            path = self._screenshot(page, "screenshot")
            context.close()
            return {"status": "ok", "path": str(path), "url": url}
        except Exception as e:
            return {"status": "error", "reason": str(e)}
        finally:
            self._close_browser()


# ── Smoke test ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    agent = WebAgent()
    print(f"Available: {agent.available()}")
    if agent.available():
        # Test screenshot
        result = agent.get_screenshot("https://example.com")
        print(f"Screenshot: {result}")
