# -*- coding: utf-8 -*-
"""
JARVIS v13 — Visual Cortex
═══════════════════════════════════════════════════════════════════════════════
Expands screen reading (jarvis_vision.py) to full visual intelligence:
  • Screen analysis — reads what's on screen, answers questions about it
  • UI anomaly detection — flags scam patterns, urgent language, suspicious URLs
  • Chart/graph extraction — reads data points, narrates trends
  • Error dialog parsing — reads error text, suggests fixes

Extends the existing ScreenReader from v12.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

# v12 ScreenReader
try:
    from modules.jarvis_vision import ScreenReader
    _HAS_VISION = True
except ImportError:
    _HAS_VISION = False


class VisualCortex:
    """
    Understands what the user is looking at on their screen.
    Uses OCR + heuristics (no LLM required).
    """

    # Scam/heuristic patterns
    _SCAM_PATTERNS = [
        r"urgent.*act now",
        r"your account.*suspended",
        r"verify.*immediately",
        r"click here.*claim",
        r"winner.*selected",
        r"\$\d{1,3},\d{3}.*waiting",
        r"limited time.*hours? left",
        r"confirm.*password",
        r"unexpected.*login",
        r"\b[A-Za-z0-9]{30,}\b",  # suspicious long tokens
    ]

    def __init__(self, screenshot_dir: Path | None = None):
        self.screenshot_dir = screenshot_dir or Path("outputs/screenshots")
        self.screenshot_dir.mkdir(parents=True, exist_ok=True)
        self._screen_reader = ScreenReader() if _HAS_VISION else None

    def available(self) -> bool:
        return self._screen_reader is not None

    def analyze_screen(
        self,
        prompt: str,
        bbox: tuple[int, int, int, int] | None = None,
    ) -> str:
        """
        Capture screen and answer a question about what's visible.

        prompt examples:
          "What's wrong with this code?"
          "Summarize this chart"
          "Is this website sketchy?"
          "What does this error say?"
        """
        if not self.available():
            return "Screen reading requires Pillow + pytesseract. Install them first."

        img = self._screen_reader.capture(bbox=bbox)
        if img is None:
            return "Could not capture the screen."

        text = self._screen_reader.read_text(img)
        if not text:
            return "I can see your screen but couldn't read any text from it."

        # Route to the right analyzer based on prompt
        p = prompt.lower()

        if any(w in p for w in ("wrong", "bug", "fix", "error", "debug")):
            return self._analyze_code(text)
        if any(w in p for w in ("chart", "graph", "data", "trend", "summary", "numbers")):
            return self._analyze_chart(text)
        if any(w in p for w in ("sketchy", "scam", "fake", "safe", "legit", "phish")):
            return self._analyze_safety(text)
        if any(w in p for w in ("error", "dialog", "popup", "message", "say", "read")):
            return self._analyze_dialog(text)
        if any(w in p for w in ("code", "script", "function", "class")):
            return self._analyze_code(text)

        # Default: just narrate what's visible
        return self._narrate_screen(text)

    # ── Analysis methods ────────────────────────────────────────────────────────

    def _analyze_code(self, text: str) -> str:
        """Try to spot obvious code issues."""
        issues = []
        t = text.lower()

        # Common syntax errors / smells
        if "undefined" in t or "nameerror" in t or "is not defined" in t:
            issues.append("I see an undefined variable or function error — likely a missing import or typo.")
        if "indentation" in t or "IndentationError" in text:
            issues.append("Indentation error detected. Check your tabs vs spaces.")
        if "syntax error" in t:
            issues.append("Syntax error. Usually a missing colon, bracket, or quote.")
        if "typeerror" in t:
            issues.append("TypeError — you're using the wrong type somewhere (e.g., string where number expected).")
        if "indexerror" in t or "index out of range" in t:
            issues.append("IndexError — you're accessing a list index that doesn't exist.")
        if "keyerror" in t or "key error" in t:
            issues.append("KeyError — dictionary key not found.")
        if "modulenotfound" in t or "no module named" in t or "importerror" in t:
            issues.append("ModuleNotFoundError — missing import or package not installed.")

        # Check for obvious code smells
        lines = text.split("\n")
        for i, line in enumerate(lines, 1):
            if "print(" in line and "password" in line.lower():
                issues.append(f"Line {i}: Looks like you're printing a password. Don't do that.")
            if "hardcoded" in line.lower() or "api_key" in line.lower():
                if "=" in line and "env" not in line.lower():
                    issues.append(f"Line {i}: Hardcoded credential detected. Use environment variables.")

        if issues:
            return "I spotted a few things:\n" + "\n".join(f"  • {issue}" for issue in issues)
        return "Code looks syntactically clean from what I can see. Want me to run it in the sandbox?"

    def _analyze_chart(self, text: str) -> str:
        """Extract numbers and narrate trends."""
        # Extract all numbers
        numbers = []
        for m in re.finditer(r"\$?([\d,]+(?:\.\d{2})?)\s*(%|percent)?", text):
            val_str = m.group(1).replace(",", "")
            try:
                val = float(val_str)
                suffix = m.group(2) or ""
                numbers.append((val, suffix, m.group(0)))
            except ValueError:
                pass

        if len(numbers) >= 3:
            values = [n[0] for n in numbers]
            first, last = values[0], values[-1]
            delta = last - first
            pct = (delta / first * 100) if first != 0 else 0
            direction = "up" if delta > 0 else "down"
            return (
                f"I see {len(numbers)} data points. "
                f"The trend is {direction} — from {numbers[0][2]} to {numbers[-1][2]}, "
                f"a change of {delta:,.2f} ({abs(pct):.1f}%). "
                f"Highest point I can see: {max(values):,.2f}. "
                f"Lowest: {min(values):,.2f}."
            )
        elif numbers:
            return f"I can see {len(numbers)} number on screen: {', '.join(n[2] for n in numbers)}."
        return "I can see your screen but I don't see any clear numerical data to summarize."

    def _analyze_safety(self, text: str) -> str:
        """Check for scam patterns."""
        text_lower = text.lower()
        hits = []
        for pattern in self._SCAM_PATTERNS:
            if re.search(pattern, text_lower):
                hits.append(pattern)

        # URL checks
        urls = re.findall(r'https?://[^\s<>"\']+', text)
        suspicious_domains = []
        for url in urls:
            domain = re.sub(r'^https?://', '', url).split('/')[0]
            if any(s in domain for s in ("login", "verify", "secure", "account", "update")):
                if not any(trusted in domain for trusted in (".google.", ".microsoft.", ".apple.", ".amazon.")):
                    suspicious_domains.append(domain)

        if hits or suspicious_domains:
            warnings = []
            if hits:
                warnings.append("The page uses urgency language ('act now', 'verify immediately') — common in phishing.")
            if suspicious_domains:
                warnings.append(f"Suspicious domain(s) detected: {', '.join(suspicious_domains)}.")
            return (
                "⚠️ I'd be cautious here. " + " ".join(warnings) +
                " Check the URL carefully and don't enter credentials unless you're certain."
            )

        return "Nothing obviously sketchy jumps out. The page looks normal from what I can see."

    def _analyze_dialog(self, text: str) -> str:
        """Read and explain error dialogs."""
        # Try to extract the core error message
        lines = text.strip().split("\n")
        # Error dialogs often have the error type in the first line
        if lines:
            first = lines[0].strip()
            if any(err in first for err in ("Error", "Exception", "Failed", "Could not", "Unable to")):
                explanation = self._explain_error(first)
                return f"Error: '{first}'. {explanation}"
        return f"Dialog says: '{text[:300]}...' It's cut off, but that's what I can read."

    def _explain_error(self, error_text: str) -> str:
        """Map common errors to plain-English explanations."""
        error_map = {
            "connection refused": "The server rejected the connection. Check if the service is running.",
            "timeout": "The request took too long. Network issue or server is slow.",
            "permission denied": "You don't have access. Check file permissions or run as admin.",
            "file not found": "The file or path doesn't exist where expected.",
            "out of memory": "Your system is low on RAM. Close some programs.",
            "disk full": "No space left on the drive. Clean up some files.",
            "module not found": "A required Python package is missing. Install it with pip.",
            "syntax error": "There's a typo or missing character in the code.",
            "index out of range": "Trying to access something that doesn't exist in a list.",
            "key error": "Dictionary key not found.",
            "type error": "Wrong data type used somewhere.",
        }
        text_lower = error_text.lower()
        for key, explanation in error_map.items():
            if key in text_lower:
                return explanation
        return "That's a generic error. Check the logs for more details."

    def _narrate_screen(self, text: str) -> str:
        """Just describe what's visible."""
        words = text.split()
        if len(words) > 50:
            summary = " ".join(words[:50]) + "..."
        else:
            summary = text
        return f"I can see: '{summary[:300]}'"


# ── Smoke test ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    vc = VisualCortex()
    print(f"Available: {vc.available()}")

    # Test text-based analysis (no actual screenshot needed)
    test_scam = "URGENT: Your account has been suspended. Click here to verify immediately."
    print(f"\nSafety check:\n{vc._analyze_safety(test_scam)}")

    test_code = """Traceback (most recent call last):
  File "app.py", line 42
    print(user_password)
NameError: name 'user_password' is not defined"""
    print(f"\nCode analysis:\n{vc._analyze_code(test_code)}")

    test_chart = "Q1: $12,340\nQ2: $15,600\nQ3: $14,200\nQ4: $18,900"
    print(f"\nChart analysis:\n{vc._analyze_chart(test_chart)}")
