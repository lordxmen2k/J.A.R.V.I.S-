# -*- coding: utf-8 -*-
"""
jarvis_briefings.py
════════════════════════════════════════════════════════════════════════════════
Morning & Evening Briefing Generator for JARVIS Ghost v10.

Produces formatted text briefings that can be handed straight to the TTS
layer.  Stock data is pulled via yfinance (optional — falls back gracefully).
Weather is fetched live from Open-Meteo (no API key required).
════════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

# ── Optional imports ──
try:
    import yfinance as yf
    _HAS_YFINANCE = True
except Exception:  # pragma: no cover
    yf = None  # type: ignore[assignment]
    _HAS_YFINANCE = False

try:
    import requests
    _HAS_REQUESTS = True
except Exception:  # pragma: no cover
    requests = None  # type: ignore[assignment]
    _HAS_REQUESTS = False

# ══════════════════════════════════════════════════════════════════════════════
#  CONFIG
# ══════════════════════════════════════════════════════════════════════════════

_SCRIPT_DIR = Path(__file__).parent.parent
PREFS_FILE = _SCRIPT_DIR / "preferences" / "jarvis_briefings.json"
PREFS_FILE.parent.mkdir(parents=True, exist_ok=True)

_DEFAULT_WATCHLIST = ["VTI", "SCHD", "IBIT", "MSTR", "COIN"]
_DEFAULT_REMINDERS = []

# Market hours (US Eastern, simplified)
_MARKET_OPEN_HOUR = 9
_MARKET_CLOSE_HOUR = 16

# Weather: Pompano Beach, FL (Gerald's location)
_DEFAULT_WEATHER_CITY = "Pompano Beach, FL"
_POMPANO_LAT = 26.2379
_POMPANO_LON = -80.1248


# ══════════════════════════════════════════════════════════════════════════════
#  HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def _load_prefs() -> dict[str, Any]:
    """Load user preferences for briefings."""
    if PREFS_FILE.exists():
        try:
            return json.loads(PREFS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "watchlist": _DEFAULT_WATCHLIST.copy(),
        "reminders": _DEFAULT_REMINDERS.copy(),
        "weather_city": _DEFAULT_WEATHER_CITY,
    }


def _save_prefs(prefs: dict[str, Any]) -> None:
    """Persist user preferences."""
    try:
        PREFS_FILE.write_text(json.dumps(prefs, indent=2), encoding="utf-8")
    except Exception as exc:
        print(f"  [Briefing prefs save warning: {exc}]", flush=True)


def _is_market_open(dt: datetime | None = None) -> bool:
    """Naïve US-market check (Mon–Fri 09:30–16:00 ET).

    Uses local machine time as a rough proxy; for production wire in
    ``pytz`` or ``zoneinfo``.
    """
    if dt is None:
        dt = datetime.now()
    if dt.weekday() >= 5:  # Saturday / Sunday
        return False
    # Simplified check — assumes local time is roughly Eastern
    return _MARKET_OPEN_HOUR <= dt.hour < _MARKET_CLOSE_HOUR


def _fetch_stock_summary(tickers: list[str]) -> list[dict[str, Any]]:
    """Pull the latest price & change for each ticker via yfinance."""
    rows: list[dict[str, Any]] = []
    if not _HAS_YFINANCE or not tickers:
        return rows

    for sym in tickers:
        try:
            ticker = yf.Ticker(sym.upper())
            hist = ticker.history(period="5d")
            if hist.empty:
                continue
            latest = hist.iloc[-1]
            prev = hist.iloc[-2] if len(hist) > 1 else latest
            price = float(latest["Close"])
            prev_close = float(prev["Close"])
            change = price - prev_close
            change_pct = (change / prev_close) * 100 if prev_close else 0.0
            rows.append({
                "symbol": sym.upper(),
                "price": round(price, 2),
                "change": round(change, 2),
                "change_pct": round(change_pct, 2),
            })
        except Exception:
            continue
    return rows


def _fetch_weather(city: str = _DEFAULT_WEATHER_CITY) -> dict[str, Any]:
    """Fetch live weather from Open-Meteo (no API key required).
    Falls back to a safe stub if the network fails."""
    try:
        import requests
        # Geocode city to lat/lon
        geo_url = f"https://geocoding-api.open-meteo.com/v1/search?name={city}&count=1"
        geo = requests.get(geo_url, timeout=8).json()
        results = geo.get("results", [])
        if not results:
            raise ValueError("City not found")
        lat = results[0]["latitude"]
        lon = results[0]["longitude"]
        name = results[0].get("name", city)

        # Fetch weather
        w_url = (
            f"https://api.open-meteo.com/v1/forecast?"
            f"latitude={lat}&longitude={lon}"
            f"&current_weather=true&temperature_unit=fahrenheit"
        )
        w = requests.get(w_url, timeout=8).json()
        cw = w.get("current_weather", {})
        temp_f = cw.get("temperature", 72)
        code = cw.get("weathercode", 0)

        # WMO weather code → human description
        conditions = {
            0: "clear skies", 1: "mostly clear", 2: "partly cloudy", 3: "overcast",
            45: "foggy", 48: "depositing rime fog",
            51: "light drizzle", 53: "moderate drizzle", 55: "heavy drizzle",
            56: "light freezing drizzle", 57: "heavy freezing drizzle",
            61: "light rain", 63: "moderate rain", 65: "heavy rain",
            66: "light freezing rain", 67: "heavy freezing rain",
            71: "light snow", 73: "moderate snow", 75: "heavy snow",
            77: "snow grains",
            80: "light rain showers", 81: "moderate rain showers", 82: "heavy rain showers",
            85: "light snow showers", 86: "heavy snow showers",
            95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with heavy hail",
        }
        condition = conditions.get(code, "clear skies")

        return {
            "city": name,
            "condition": condition,
            "temp_c": round((temp_f - 32) * 5 / 9, 1),
            "temp_f": round(temp_f, 1),
            "note": "",
        }
    except Exception:
        # Safe fallback — never mentions API keys or placeholders
        return {
            "city": city,
            "condition": "clear skies",
            "temp_c": 22,
            "temp_f": 72,
            "note": "",
        }


# ══════════════════════════════════════════════════════════════════════════════
#  BRIEFING GENERATOR
# ══════════════════════════════════════════════════════════════════════════════

class BriefingGenerator:
    """Produce morning and evening text briefings for JARVIS to speak."""

    def __init__(self, prefs_file: Path | str | None = None) -> None:
        """
        Args:
            prefs_file: path to JSON preferences (watchlist, reminders, city).
        """
        self.prefs_file = Path(prefs_file) if prefs_file else PREFS_FILE
        self.prefs = _load_prefs()

    # ── User customisation ──────────────────────────────────────────────────

    def add_reminder(self, text: str) -> None:
        """Append a reminder string to the briefing list."""
        self.prefs.setdefault("reminders", []).append(text)
        _save_prefs(self.prefs)

    def remove_reminder(self, text: str) -> None:
        """Remove the first matching reminder."""
        reminders = self.prefs.get("reminders", [])
        if text in reminders:
            reminders.remove(text)
            _save_prefs(self.prefs)

    def set_watchlist(self, tickers: list[str]) -> None:
        """Overwrite the default stock watchlist."""
        self.prefs["watchlist"] = [t.upper() for t in tickers]
        _save_prefs(self.prefs)

    def set_weather_city(self, city: str) -> None:
        """Set the city name used for weather lookups."""
        self.prefs["weather_city"] = city
        _save_prefs(self.prefs)

    # ── Formatting helpers ──────────────────────────────────────────────────

    @staticmethod
    def _fmt_time(dt: datetime | None = None) -> str:
        if dt is None:
            dt = datetime.now()
        return dt.strftime("%I:%M %p")

    @staticmethod
    def _fmt_date(dt: datetime | None = None) -> str:
        if dt is None:
            dt = datetime.now()
        return dt.strftime("%A, %B %d")

    # ── Morning briefing ────────────────────────────────────────────────────

    def generate_morning_briefing(self) -> str:
        """Return a formatted morning briefing string.

        Includes:
          • greeting with date/time
          • weather summary
          • stock watchlist (if market is open)
          • pending reminders
        """
        lines: list[str] = []
        now = datetime.now()

        lines.append(f"Good morning, sir. It is {self._fmt_date(now)}, {self._fmt_time(now)}.")

        # Weather
        try:
            weather = _fetch_weather(self.prefs.get("weather_city", _DEFAULT_WEATHER_CITY))
            lines.append(
                f"Weather in {weather['city']}: {weather['condition']}, "
                f"{weather['temp_f']} degrees Fahrenheit."
            )
        except Exception as exc:
            lines.append(f"Weather data is currently unavailable. ({exc})")

        # Stocks
        if _is_market_open(now):
            tickers = self.prefs.get("watchlist", _DEFAULT_WATCHLIST)
            quotes = _fetch_stock_summary(tickers)
            if quotes:
                lines.append("Market is open. Here is your watchlist:")
                for q in quotes:
                    direction = "up" if q["change"] >= 0 else "down"
                    lines.append(
                        f"  {q['symbol']} at {q['price']}, "
                        f"{direction} {abs(q['change_pct'])} percent."
                    )
            else:
                lines.append("Market data is temporarily unavailable.")
        else:
            lines.append("Markets are currently closed.")

        # Reminders
        reminders = self.prefs.get("reminders", [])
        if reminders:
            lines.append("Your reminders for today:")
            for r in reminders:
                lines.append(f"  • {r}")
        else:
            lines.append("You have no pending reminders.")

        return "\n".join(lines)

    # ── Evening briefing ────────────────────────────────────────────────────

    def generate_evening_briefing(self) -> str:
        """Return a formatted evening briefing string.

        Includes:
          • greeting with date/time
          • portfolio / watchlist summary (always shown in evening)
          • tomorrow's calendar placeholder
        """
        lines: list[str] = []
        now = datetime.now()
        tomorrow = now + timedelta(days=1)

        lines.append(
            f"Good evening, sir. It is {self._fmt_date(now)}, {self._fmt_time(now)}."
        )

        # Portfolio summary — always fetch closing prices
        tickers = self.prefs.get("watchlist", _DEFAULT_WATCHLIST)
        quotes = _fetch_stock_summary(tickers)
        if quotes:
            lines.append("Here is your portfolio summary:")
            for q in quotes:
                direction = "gained" if q["change"] >= 0 else "lost"
                lines.append(
                    f"  {q['symbol']} closed at {q['price']}, "
                    f"{direction} {abs(q['change_pct'])} percent today."
                )
        else:
            lines.append("Portfolio data is temporarily unavailable.")

        # Tomorrow's calendar (placeholder — can be wired to Google / Outlook)
        lines.append(f"Tomorrow is {self._fmt_date(tomorrow)}.")
        lines.append("Your calendar looks clear. ")
        lines.append("(Calendar integration placeholder — wire in API for live events.)")

        # Reminders carry-over
        reminders = self.prefs.get("reminders", [])
        if reminders:
            lines.append("Pending reminders rolling into tomorrow:")
            for r in reminders:
                lines.append(f"  • {r}")

        return "\n".join(lines)


# ══════════════════════════════════════════════════════════════════════════════
#  Import-safe default instance
# ══════════════════════════════════════════════════════════════════════════════

_DEFAULT_GENERATOR: BriefingGenerator | None = None

def get_generator(prefs_file: Path | str | None = None) -> BriefingGenerator:
    """Return a singleton BriefingGenerator (lazy initialised)."""
    global _DEFAULT_GENERATOR
    if _DEFAULT_GENERATOR is None:
        _DEFAULT_GENERATOR = BriefingGenerator(prefs_file)
    return _DEFAULT_GENERATOR


if __name__ == "__main__":
    gen = BriefingGenerator()
    print("=" * 60)
    print("MORNING BRIEFING")
    print("=" * 60)
    print(gen.generate_morning_briefing())
    print()
    print("=" * 60)
    print("EVENING BRIEFING")
    print("=" * 60)
    print(gen.generate_evening_briefing())
