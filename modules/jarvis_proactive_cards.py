# -*- coding: utf-8 -*-
"""
modules/jarvis_proactive_cards.py
═══════════════════════════════════════════════════════════════════════════════
Proactive Card Generators for JARVIS Scheduler.

Each card is a self-contained function that returns a text string for TTS.
No LLM. No summarization. Just formatted data from live sources.

Cards are time-aware — they use _time_context() to frame suggestions
around the current hour ("Good afternoon", "Market closes in 30 min", etc.).
═══════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import json, time, random
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

# ── Optional imports ──
try:
    import yfinance as yf
    _HAS_YFINANCE = True
except Exception:
    yf = None  # type: ignore[assignment]
    _HAS_YFINANCE = False

try:
    import requests
    _HAS_REQUESTS = True
except Exception:
    requests = None  # type: ignore[assignment]
    _HAS_REQUESTS = False

try:
    from duckduckgo_search import DDGS
    _HAS_DDGS = True
except Exception:
    DDGS = None  # type: ignore[assignment]
    _HAS_DDGS = False


# ══════════════════════════════════════════════════════════════════════════════
#  CONFIG
# ══════════════════════════════════════════════════════════════════════════════

_SCRIPT_DIR = Path(__file__).parent.parent

# Gerald's default portfolio
_DEFAULT_STOCKS = ["VTI", "SCHD", "IBIT", "MSTR", "COIN"]

# Pompano Beach coordinates
_POMPANO_LAT = 26.2379
_POMPANO_LON = -80.1248

# Market hours (US Eastern)
_MARKET_OPEN_HOUR  = 9
_MARKET_OPEN_MIN   = 30
_MARKET_CLOSE_HOUR = 16
_MARKET_CLOSE_MIN  = 0


# ══════════════════════════════════════════════════════════════════════════════
#  TIME CONTEXT
# ══════════════════════════════════════════════════════════════════════════════

def _now() -> datetime:
    """Current local time."""
    return datetime.now()


def _time_context() -> dict[str, Any]:
    """
    Return time-aware context for framing proactive messages.
    Includes: greeting, market_status, time_until_close, etc.
    """
    now = _now()
    hour = now.hour
    minute = now.minute
    weekday = now.weekday()  # 0=Mon

    # Greeting
    if 5 <= hour < 12:
        greeting = "Good morning"
    elif 12 <= hour < 17:
        greeting = "Good afternoon"
    elif 17 <= hour < 22:
        greeting = "Good evening"
    else:
        greeting = "Hey"

    # Market status
    is_weekday = weekday < 5
    market_open = is_weekday and (
        (hour == _MARKET_OPEN_HOUR and minute >= _MARKET_OPEN_MIN) or
        (_MARKET_OPEN_HOUR < hour < _MARKET_CLOSE_HOUR) or
        (hour == _MARKET_CLOSE_HOUR and minute < _MARKET_CLOSE_MIN)
    )
    market_pre = is_weekday and (hour < _MARKET_OPEN_HOUR or (hour == _MARKET_OPEN_HOUR and minute < _MARKET_OPEN_MIN))
    market_post = is_weekday and (hour > _MARKET_CLOSE_HOUR or (hour == _MARKET_CLOSE_HOUR and minute >= _MARKET_CLOSE_MIN))

    # Time until market close
    mins_until_close = None
    if market_open:
        close_dt = now.replace(hour=_MARKET_CLOSE_HOUR, minute=_MARKET_CLOSE_MIN, second=0, microsecond=0)
        if close_dt <= now:
            close_dt += timedelta(days=1)
        mins_until_close = int((close_dt - now).total_seconds() / 60)

    # Time until market open
    mins_until_open = None
    if market_pre:
        open_dt = now.replace(hour=_MARKET_OPEN_HOUR, minute=_MARKET_OPEN_MIN, second=0, microsecond=0)
        if open_dt <= now:
            open_dt += timedelta(days=1)
        mins_until_open = int((open_dt - now).total_seconds() / 60)

    return {
        "greeting": greeting,
        "hour": hour,
        "minute": minute,
        "weekday": weekday,
        "weekday_name": now.strftime("%A"),
        "is_weekday": is_weekday,
        "market_open": market_open,
        "market_pre": market_pre,
        "market_post": market_post,
        "mins_until_close": mins_until_close,
        "mins_until_open": mins_until_open,
        "time_str": now.strftime("%I:%M %p").lstrip("0"),
        "date_str": now.strftime("%A, %B %d"),
    }


# ══════════════════════════════════════════════════════════════════════════════
#  MARKET CARDS
# ══════════════════════════════════════════════════════════════════════════════

def market_open_bell() -> str | None:
    """Market open announcement."""
    ctx = _time_context()
    if not ctx["market_open"]:
        return None

    # Fetch pre-market / early prices
    stocks = _DEFAULT_STOCKS
    rows = _fetch_stock_rows(stocks)
    if not rows:
        return f"{ctx['greeting']}, sir. Markets are open."

    parts = [f"{r['symbol']} at {r['price']:.2f} ({r['change_pct']:+.2f}%)" for r in rows[:3]]
    return f"{ctx['greeting']}, sir. The bell just rang. Markets are open. {', '.join(parts)}."


def market_close_bell() -> str | None:
    """Market close summary."""
    ctx = _time_context()
    if not ctx["market_post"]:
        return None

    stocks = _DEFAULT_STOCKS
    rows = _fetch_stock_rows(stocks)
    if not rows:
        return f"Markets are closed for the day, sir."

    # Find biggest gainer and loser
    rows_sorted = sorted(rows, key=lambda r: r["change_pct"], reverse=True)
    top = rows_sorted[0]
    bottom = rows_sorted[-1]

    overall = ', '.join(f"{r['symbol']} {r['change_pct']:+.2f}%" for r in rows[:3])
    return (
        f"Markets are closed, sir. {top['symbol']} led your watchlist, up {top['change_pct']:+.2f}%, "
        f"while {bottom['symbol']} was down {abs(bottom['change_pct']):.2f}%. "
        f"Overall: {overall}."
    )


def portfolio_snapshot(tickers: list[str] | None = None) -> str | None:
    """Quick portfolio check with time-aware framing."""
    ctx = _time_context()
    stocks = tickers or _DEFAULT_STOCKS
    rows = _fetch_stock_rows(stocks)
    if not rows:
        return "I couldn't reach the market data right now, sir."

    parts = []
    for r in rows:
        direction = "up" if r["change_pct"] >= 0 else "down"
        parts.append(f"{r['symbol']} at {r['price']:.2f}, {direction} {abs(r['change_pct']):.2f}%")

    # Time-aware framing
    if ctx["market_open"] and ctx["mins_until_close"] is not None:
        if ctx["mins_until_close"] <= 30:
            frame = f"Market closes in {ctx['mins_until_close']} minutes."
        else:
            frame = f"Midday check — {ctx['time_str']}."
    elif ctx["market_pre"] and ctx["mins_until_open"] is not None:
        frame = f"Pre-market — opens in about {ctx['mins_until_open']} minutes."
    else:
        frame = ctx["greeting"]

    return f"{frame} Your stocks: {'; '.join(parts)}."


def _fetch_stock_rows(tickers: list[str]) -> list[dict]:
    """Pull price + change for tickers via yfinance."""
    rows: list[dict] = []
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
            change_pct = ((price - prev_close) / prev_close * 100) if prev_close else 0.0
            rows.append({
                "symbol": sym.upper(),
                "price": price,
                "change": price - prev_close,
                "change_pct": change_pct,
            })
        except Exception:
            continue
    return rows


# ══════════════════════════════════════════════════════════════════════════════
#  WEATHER CARDS
# ══════════════════════════════════════════════════════════════════════════════

def weather_current(lat: float = _POMPANO_LAT, lon: float = _POMPANO_LON) -> str | None:
    """Current weather for Pompano Beach via Open-Meteo (free, no key)."""
    ctx = _time_context()
    data = _fetch_weather(lat, lon)
    if not data:
        return "Weather data is unavailable right now, sir."

    temp_f = data.get("temp_f", 72)
    condition = data.get("condition", "clear")
    humidity = data.get("humidity", 50)
    wind = data.get("wind_mph", 5)
    feels_like = data.get("feels_like_f", temp_f)

    # Time-aware suggestion
    suggestion = ""
    if temp_f > 90 and humidity > 70:
        suggestion = "It's pretty muggy out there. Stay hydrated if you head out."
    elif temp_f < 55:
        suggestion = "Chilly for Florida. You might want a light jacket."
    elif 75 <= temp_f <= 85 and humidity < 70:
        suggestion = "Beautiful weather for a walk or some time outside."

    return (
        f"{ctx['greeting']}, sir. It's {temp_f:.0f} degrees in Pompano Beach, {condition}. "
        f"Feels like {feels_like:.0f}. Humidity at {humidity}%, wind {wind:.0f} miles per hour. {suggestion}"
    )


def weather_forecast(lat: float = _POMPANO_LAT, lon: float = _POMPANO_LON) -> str | None:
    """Short forecast for today + tomorrow."""
    data = _fetch_weather(lat, lon, forecast=True)
    if not data or "forecast" not in data:
        return None

    today = data["forecast"][0] if data["forecast"] else {}
    tomorrow = data["forecast"][1] if len(data["forecast"]) > 1 else {}

    parts = []
    if today:
        parts.append(f"Today: high of {today.get('max_f', '?')}°, low of {today.get('min_f', '?')}°, {today.get('condition', 'clear')}.")
    if tomorrow:
        parts.append(f"Tomorrow: high of {tomorrow.get('max_f', '?')}°, {tomorrow.get('condition', 'clear')}.")

    return f"Weather outlook, sir. {' '.join(parts)}" if parts else None


def _fetch_weather(lat: float, lon: float, forecast: bool = False) -> dict | None:
    """Fetch current weather from Open-Meteo (no API key required)."""
    if not _HAS_REQUESTS:
        return None
    try:
        url = (
            f"https://api.open-meteo.com/v1/forecast?"
            f"latitude={lat}&longitude={lon}"
            f"&current=temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m"
            f"&temperature_unit=fahrenheit&wind_speed_unit=mph"
        )
        if forecast:
            url += "&daily=temperature_2m_max,temperature_2m_min,weather_code&forecast_days=3"

        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        payload = resp.json()

        current = payload.get("current", {})
        # WMO weather code → human text
        code = current.get("weather_code", 0)
        condition = _wmo_code_to_text(code)

        result = {
            "temp_f": current.get("temperature_2m", 72),
            "feels_like_f": current.get("apparent_temperature", 72),
            "humidity": current.get("relative_humidity_2m", 50),
            "wind_mph": current.get("wind_speed_10m", 5),
            "condition": condition,
        }

        if forecast:
            daily = payload.get("daily", {})
            days = []
            for i in range(len(daily.get("time", []))):
                days.append({
                    "date": daily["time"][i],
                    "max_f": daily["temperature_2m_max"][i],
                    "min_f": daily["temperature_2m_min"][i],
                    "condition": _wmo_code_to_text(daily["weather_code"][i]),
                })
            result["forecast"] = days

        return result
    except Exception:
        return None


def _wmo_code_to_text(code: int) -> str:
    """Convert WMO weather code to plain English."""
    mapping = {
        0: "clear skies", 1: "mostly clear", 2: "partly cloudy", 3: "overcast",
        45: "foggy", 48: "foggy",
        51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
        61: "light rain", 63: "rain", 65: "heavy rain",
        71: "light snow", 73: "snow", 75: "heavy snow",
        80: "rain showers", 81: "moderate showers", 82: "heavy showers",
        95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail",
    }
    return mapping.get(code, "mixed conditions")


# ══════════════════════════════════════════════════════════════════════════════
#  NEWS CARDS
# ══════════════════════════════════════════════════════════════════════════════

def news_digest(region: str = "us", count: int = 5) -> str | None:
    """Top news headlines via DuckDuckGo."""
    ctx = _time_context()
    headlines = _fetch_news_headlines(region, count)
    if not headlines:
        return "News feed is quiet right now, sir."

    # Time-aware framing
    if ctx["hour"] < 12:
        frame = "Here's your morning news briefing, sir."
    elif ctx["hour"] < 18:
        frame = "News update for you, sir."
    else:
        frame = "Evening headlines, sir."

    items = ". ".join(headlines)
    return f"{frame} {items}."


def _fetch_news_headlines(region: str = "us", count: int = 5) -> list[str]:
    """Fetch news headlines via DuckDuckGo."""
    if not _HAS_DDGS:
        return []
    try:
        query = "top news" if region == "us" else "international news"
        with DDGS() as ddgs:
            results = list(ddgs.news(query, max_results=count))
        headlines = []
        for r in results:
            title = r.get("title", "").strip()
            if title and len(title) > 10:
                headlines.append(title)
        return headlines[:count]
    except Exception:
        return []


# ══════════════════════════════════════════════════════════════════════════════
#  ACTIVITY CARDS
# ══════════════════════════════════════════════════════════════════════════════

_WALKING_PATHS = [
    {
        "name": "Pompano Beach Pier Loop",
        "distance_mi": 1.2,
        "description": "Start at the pier, walk north along the sand, loop back via A1A.",
        "surface": "sand + sidewalk",
        "shade": "minimal",
        "best_time": "sunrise or sunset",
    },
    {
        "name": "Sample Road Park Trail",
        "distance_mi": 0.8,
        "description": "Shaded loop through the park off Sample Road, benches every quarter mile.",
        "surface": "paved",
        "shade": "heavy",
        "best_time": "midday",
    },
    {
        "name": "Military Trail Linear Park",
        "distance_mi": 2.0,
        "description": "Paved path running parallel to Military Trail, flat, good for cycling too.",
        "surface": "asphalt",
        "shade": "moderate",
        "best_time": "morning",
    },
    {
        "name": "Downtown Pompano Stroll",
        "distance_mi": 0.6,
        "description": "Walk the new downtown development, restaurants, murals, public art.",
        "surface": "brick + concrete",
        "shade": "moderate",
        "best_time": "evening",
    },
    {
        "name": "Hillsboro Inlet Walk",
        "distance_mi": 1.5,
        "description": "Scenic walk around the inlet, watch boats, lighthouse views.",
        "surface": "paved + sand",
        "shade": "minimal",
        "best_time": "morning",
    },
]


def activity_suggestion(location: str = "Pompano Beach, FL") -> str | None:
    """Suggest a walking path based on current weather and time."""
    ctx = _time_context()
    weather = _fetch_weather(_POMPANO_LAT, _POMPANO_LON)

    # Filter paths by weather conditions
    temp_f = weather.get("temp_f", 75) if weather else 75
    condition = weather.get("condition", "clear") if weather else "clear"
    is_raining = "rain" in condition.lower() or "shower" in condition.lower() or "storm" in condition.lower()

    candidates = _WALKING_PATHS.copy()

    # Avoid unshaded paths in midday heat
    if 11 <= ctx["hour"] <= 15 and temp_f > 88:
        candidates = [p for p in candidates if p["shade"] in ("heavy", "moderate")]

    # Avoid all outdoor if raining
    if is_raining:
        return (
            f"It's {condition} out there right now, sir. "
            f"Maybe save the walk for later. Temperature is {temp_f:.0f} degrees."
        )

    if not candidates:
        candidates = _WALKING_PATHS  # fallback

    path = random.choice(candidates)

    # Time-aware suggestion
    if ctx["hour"] < 10:
        time_note = "Great way to start the day."
    elif 10 <= ctx["hour"] <= 14:
        time_note = "Good midday break."
    else:
        time_note = "Nice evening stroll."

    return (
        f"Sir, if you're looking to get out, try the {path['name']}. "
        f"{path['description']} It's about {path['distance_mi']} miles, "
        f"{path['surface']}. {time_note}"
    )


def time_announcement() -> str | None:
    """Simple time check with contextual framing."""
    ctx = _time_context()
    parts = [f"It's {ctx['time_str']}, {ctx['weekday_name']}."]

    if ctx["market_open"] and ctx["mins_until_close"] is not None:
        if ctx["mins_until_close"] <= 60:
            parts.append(f"Market closes in {ctx['mins_until_close']} minutes.")
        else:
            parts.append("Markets are open.")
    elif ctx["market_pre"] and ctx["mins_until_open"] is not None:
        parts.append(f"Markets open in {ctx['mins_until_open']} minutes.")
    elif not ctx["is_weekday"]:
        parts.append("Markets are closed for the weekend.")
    elif ctx["market_post"]:
        parts.append("Markets are closed for the day.")

    return " ".join(parts)


# ══════════════════════════════════════════════════════════════════════════════
#  CARD GENERATOR CLASS (convenience wrapper)
# ══════════════════════════════════════════════════════════════════════════════

class CardGenerator:
    """Convenience wrapper for all card generators with config overrides."""

    def __init__(self, stocks: list[str] | None = None, weather_lat: float = _POMPANO_LAT, weather_lon: float = _POMPANO_LON, dashboard=None):
        self.stocks = stocks or _DEFAULT_STOCKS
        self.weather_lat = weather_lat
        self.weather_lon = weather_lon
        self._dashboard = dashboard  # CameraDashboard instance (optional)

    def market_open_bell(self) -> str | None:
        return market_open_bell()

    def market_close_bell(self) -> str | None:
        return market_close_bell()

    def portfolio_snapshot(self) -> str | None:
        return portfolio_snapshot(self.stocks)

    def weather_current(self) -> str | None:
        return weather_current(self.weather_lat, self.weather_lon)

    def weather_forecast(self) -> str | None:
        return weather_forecast(self.weather_lat, self.weather_lon)

    def news_digest(self, region: str = "us", count: int = 5) -> str | None:
        return news_digest(region, count)

    def activity_suggestion(self) -> str | None:
        return activity_suggestion()

    def time_announcement(self) -> str | None:
        return time_announcement()

    def rotate_dashboard(self) -> str | None:
        """Cycle camera dashboard to next layout. Returns None (no speech)."""
        if self._dashboard is not None:
            try:
                layout = self._dashboard.rotate_layout()
                print(f"  [Dashboard] Rotated to {layout}", flush=True)
            except Exception as e:
                print(f"  [Dashboard] Rotate error: {e}", flush=True)
        return None
