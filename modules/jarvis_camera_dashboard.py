# -*- coding: utf-8 -*-
"""
modules/jarvis_camera_dashboard.py
═══════════════════════════════════════════════════════════════════════════════
JARVIS Camera Dashboard — YouTube Live, cascading geographic fallback.
  • Search city → state/country → region, going up one level at a time
  • Randomly pick 4, show location name on each tile
  • 2×2 grid, 640×480 per tile
  • "Exit camera mode" voice command closes the window
═══════════════════════════════════════════════════════════════════════════════
"""
from __future__ import annotations

import json, queue, random, re, threading, time
from pathlib import Path
from typing import Any

try:
    import cv2
    import numpy as np
    _HAS_CV2 = True
except Exception:
    cv2 = None; np = None; _HAS_CV2 = False

try:
    import yt_dlp
    _HAS_YTDLP = True
except Exception:
    yt_dlp = None; _HAS_YTDLP = False


# ── Search throttle tracking ──────────────────────────────────────────────────
_last_search_success: float | None = None
_throttle_detected_at: float | None = None
_SEARCH_COOLDOWN_SEC: float = 3600.0  # 60 minutes

# Optional static cookies file (works even while Chrome is running)
_COOKIES_TXT_PATH = Path(__file__).parent.parent / "config" / "youtube_cookies.txt"

# ── Geocoding cache ───────────────────────────────────────────────────────────
_GEOCODE_CACHE: dict[str, dict[str, Any]] = {}


def _geocode(location: str) -> dict[str, Any] | None:
    """Geocode a location using Nominatim (free, no key).
    Returns {lat, lon, city, state, country, display_name}.
    """
    loc_key = location.lower().strip()
    if loc_key in _GEOCODE_CACHE:
        return _GEOCODE_CACHE[loc_key]
    try:
        import requests
        url = "https://nominatim.openstreetmap.org/search"
        params = {"q": location, "format": "json", "limit": 1, "addressdetails": 1}
        headers = {"User-Agent": "JARVIS-CameraDashboard/1.0", "Accept-Language": "en-US,en"}
        r = requests.get(url, params=params, headers=headers, timeout=6)
        data = r.json()
        if not data:
            return None
        result = data[0]
        addr = result.get("address", {})
        geo = {
            "lat": float(result["lat"]),
            "lon": float(result["lon"]),
            "city": addr.get("city") or addr.get("town") or addr.get("village") or addr.get("suburb") or "",
            "state": addr.get("state") or addr.get("province") or "",
            "country": addr.get("country") or "",
            "county": addr.get("county") or "",
            "display_name": result.get("display_name", location),
        }
        _GEOCODE_CACHE[loc_key] = geo
        return geo
    except Exception as exc:
        print(f"  [Cam] Geocode failed: {exc}", flush=True)
        return None


def _haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance in km between two lat/lng points."""
    from math import radians, cos, sin, asin, sqrt
    lat1, lon1, lat2, lon2 = map(radians, [lat1, lon1, lat2, lon2])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return 6371 * 2 * asin(sqrt(a))


# Rough coordinates for US states (geographic centers) — used for neighbor calc
_STATE_COORDS: dict[str, tuple[float, float]] = {
    "florida": (28.0, -81.5), "georgia": (33.0, -83.5), "alabama": (32.5, -86.5),
    "south carolina": (33.8, -80.9), "north carolina": (35.5, -79.5),
    "tennessee": (35.8, -86.3), "mississippi": (32.7, -89.7),
    "louisiana": (31.0, -92.0), "texas": (31.0, -99.9), "arkansas": (34.8, -92.3),
    "california": (36.8, -119.4), "nevada": (39.3, -116.6), "arizona": (34.0, -111.9),
    "new york": (42.9, -75.5), "new jersey": (40.1, -74.7), "pennsylvania": (40.9, -77.6),
    "illinois": (40.0, -89.0), "michigan": (43.3, -84.5), "ohio": (40.4, -82.9),
    "washington": (47.4, -120.3), "oregon": (43.9, -120.6), "colorado": (39.0, -105.5),
    "massachusetts": (42.3, -71.8), "virginia": (37.5, -78.0), "kentucky": (37.5, -85.0),
    "oklahoma": (35.6, -96.9), "kansas": (38.5, -98.3), "missouri": (38.3, -92.5),
    "indiana": (39.9, -86.3), "wisconsin": (44.6, -89.8), "minnesota": (46.0, -94.0),
    "iowa": (42.0, -93.0), "nebraska": (41.5, -99.8), "south dakota": (44.4, -100.2),
    "north dakota": (47.5, -100.5), "montana": (47.0, -109.6), "wyoming": (43.0, -107.5),
    "idaho": (44.0, -114.0), "utah": (39.3, -111.7), "new mexico": (34.4, -106.1),
    "maine": (45.3, -69.0), "vermont": (44.0, -72.7), "new hampshire": (43.7, -71.6),
    "rhode island": (41.7, -71.5), "connecticut": (41.6, -72.7), "delaware": (39.0, -75.5),
    "maryland": (39.0, -76.7), "west virginia": (38.6, -80.6), "hawaii": (20.8, -156.3),
    "alaska": (64.2, -149.5), "dc": (38.9, -77.0),
}

# Country coordinates for cross-border neighbor search
_COUNTRY_COORDS: dict[str, tuple[float, float]] = {
    "ethiopia": (9.15, 40.5), "kenya": (-0.02, 37.9), "uganda": (1.37, 32.3),
    "tanzania": (-6.37, 34.9), "somalia": (5.15, 46.2), "djibouti": (11.8, 42.6),
    "eritrea": (15.18, 39.8), "sudan": (15.5, 30.2), "south sudan": (6.88, 31.3),
    "egypt": (26.8, 30.8), "south africa": (-29.0, 24.0), "morocco": (31.8, -7.1),
    "nigeria": (9.08, 8.68), "ghana": (7.95, -1.03),
    "germany": (51.2, 10.5), "france": (46.2, 2.2), "italy": (41.9, 12.6),
    "spain": (40.4, -3.7), "united kingdom": (55.4, -3.4), "netherlands": (52.1, 5.3),
    "portugal": (39.4, -8.2), "greece": (39.1, 21.8), "turkey": (38.9, 35.2),
    "russia": (61.5, 105.3), "poland": (51.9, 19.1),
    "japan": (36.2, 138.3), "china": (35.9, 104.2), "south korea": (36.5, 127.9),
    "thailand": (15.9, 100.9), "vietnam": (14.1, 108.3), "indonesia": (-2.5, 117.0),
    "philippines": (12.9, 121.8), "malaysia": (4.2, 101.9), "india": (20.6, 78.9),
    "brazil": (-14.2, -51.9), "colombia": (4.6, -74.1), "peru": (-9.2, -75.0),
    "argentina": (-38.4, -63.6), "mexico": (23.6, -102.5), "chile": (-35.7, -71.5),
    "canada": (56.1, -106.3), "united states": (37.1, -95.7),
    "australia": (-25.3, 133.8), "new zealand": (-40.9, 174.9),
}

# Continent fallback mapping
_COUNTRY_TO_CONTINENT: dict[str, str] = {
    "ethiopia": "africa", "kenya": "africa", "uganda": "africa", "tanzania": "africa",
    "somalia": "africa", "djibouti": "africa", "eritrea": "africa", "sudan": "africa",
    "south sudan": "africa", "egypt": "africa", "south africa": "africa",
    "morocco": "africa", "nigeria": "africa", "ghana": "africa",
    "germany": "europe", "france": "europe", "italy": "europe", "spain": "europe",
    "united kingdom": "europe", "netherlands": "europe", "portugal": "europe",
    "greece": "europe", "turkey": "europe", "russia": "europe", "poland": "europe",
    "japan": "asia", "china": "asia", "south korea": "asia", "thailand": "asia",
    "vietnam": "asia", "indonesia": "asia", "philippines": "asia", "malaysia": "asia",
    "india": "asia",
    "brazil": "south america", "colombia": "south america", "peru": "south america",
    "argentina": "south america", "chile": "south america",
    "mexico": "north america", "canada": "north america", "united states": "north america",
    "australia": "oceania", "new zealand": "oceania",
}

# Coordinates for hardcoded fallback cameras (approximate)
_CAMERA_COORDS: dict[str, tuple[float, float]] = {
    "5YCajRjvWCg": (25.79, -80.18),   # Miami
    "ZksWoEAhmTU": (29.90, -81.30),   # St. Augustine
    "V7sUbjD_e3I": (27.98, -82.83),   # Clearwater
    "S8afSTXKkdw": (29.90, -81.30),   # Vilano (St. Augustine area)
    "Li3Dvqlo5uE": (52.52, 13.40),    # Germany
    "aYtgGjMDagw": (52.52, 13.40),    # Germany
    "IRqboacDNFg": (52.52, 13.40),    # Berlin
    "z-jYdOIKcTQ": (40.76, -73.98),   # Times Square
    "ZvYvZLfPatQ": (36.17, -115.14),  # Vegas
    "gCu45mPX77Y": (35.69, 139.69),   # Japan
    "DjdUEyjx8GM": (35.69, 139.69),   # Tokyo
    "M3EYAY2MftI": (51.53, -0.18),    # London
    "wo0wNhAy4NE": (48.89, 2.34),     # Paris
    "bI9Po4-k6U0": (-33.92, 18.42),   # Cape Town
    "bQq6L2b7x-U": (-1.29, 36.82),    # Nairobi
    "eN6e0p0J8-0": (31.63, -7.99),    # Marrakech
}


def _sort_by_distance(cameras: list[dict[str, Any]], lat: float, lon: float) -> list[dict[str, Any]]:
    """Sort cameras by distance from a lat/lng point."""
    scored = []
    for cam in cameras:
        vid = cam.get("url", "")
        coords = _CAMERA_COORDS.get(vid)
        if coords:
            dist = _haversine(lat, lon, coords[0], coords[1])
        else:
            dist = 999999
        scored.append((dist, cam))
    scored.sort(key=lambda x: x[0])
    return [c for _, c in scored]


def _detect_query_type(location: str, geo: dict[str, Any] | None) -> str:
    """Detect if query is city, state, or country. Returns 'city' | 'state' | 'country'."""
    loc_lower = location.lower().strip()
    if loc_lower in _COUNTRY_COORDS or (geo and geo.get("country", "").lower().strip() == loc_lower):
        return "country"
    if loc_lower in _STATE_COORDS or (geo and geo.get("state", "").lower().strip() == loc_lower):
        return "state"
    return "city"


def _build_proximity_chain(location: str, geo: dict[str, Any] | None) -> list[str]:
    """Build search cascade: exact → city → state → neighbors → country → world.
    
    Query-type aware:
      • Country query (Ethiopia, Italy): exact → neighboring countries → continent → world
      • State query (Florida, NC): exact → neighboring states → country → world (no foreign neighbors)
      • City query (Rome, Miami): exact → city → state → country → world (no foreign neighbors)
    """
    chain: list[str] = [location]
    if geo is None:
        # Text-only fallback
        current = location.lower().strip()
        while current:
            if current not in chain:
                chain.append(current.title())
            nxt = _GEO_PARENT.get(current)
            current = nxt
        if "world" not in [c.lower() for c in chain]:
            chain.append("world")
        return list(dict.fromkeys(chain))

    # Geo-aware chain
    # Patch: Nominatim sometimes returns empty state for US state queries
    loc_lower = location.lower().strip()
    if not geo.get("state") and loc_lower in _STATE_COORDS:
        geo["state"] = loc_lower.title()

    qtype = _detect_query_type(location, geo)

    if geo["city"] and geo["city"].lower() != location.lower().strip():
        chain.append(geo["city"])

    # State / province level (US + others)
    if geo["state"]:
        if geo["state"].lower() not in [c.lower() for c in chain]:
            chain.append(geo["state"])
        # Neighboring US states (always add for city/state queries)
        slat, slon = _STATE_COORDS.get(geo["state"].lower(), (geo["lat"], geo["lon"]))
        if geo["state"].lower() in _STATE_COORDS:
            state_neighbors = []
            for state, (clat, clon) in _STATE_COORDS.items():
                if state == geo["state"].lower():
                    continue
                dist = _haversine(slat, slon, clat, clon)
                state_neighbors.append((dist, state.title()))
            state_neighbors.sort(key=lambda x: x[0])
            for _, name in state_neighbors[:4]:
                if name.lower() not in [c.lower() for c in chain]:
                    chain.append(name)

    # Country level
    country = geo.get("country", "").lower().strip()
    if country and country not in [c.lower() for c in chain]:
        chain.append(geo["country"])

    # Neighboring countries + continent ONLY for country-level queries
    if qtype == "country" and country:
        clat, clon = _COUNTRY_COORDS.get(country, (geo["lat"], geo["lon"]))
        country_neighbors = []
        for cname, (plat, plon) in _COUNTRY_COORDS.items():
            if cname == country:
                continue
            dist = _haversine(clat, clon, plat, plon)
            country_neighbors.append((dist, cname.title()))
        country_neighbors.sort(key=lambda x: x[0])
        for _, name in country_neighbors[:5]:
            if name.lower() not in [c.lower() for c in chain]:
                chain.append(name)

        # Continent fallback
        continent = _COUNTRY_TO_CONTINENT.get(country)
        if continent and continent not in [c.lower() for c in chain]:
            chain.append(continent.title())

    # Same-country major cities (for city queries only)
    if qtype == "city" and country:
        for city in _MAJOR_CITIES.get(country, []):
            if city.lower() not in [c.lower() for c in chain] and city.lower() != location.lower().strip():
                chain.append(city)

    if "world" not in [c.lower() for c in chain]:
        chain.append("world")
    chain = [c for c in chain if c and c.strip()]
    return list(dict.fromkeys(chain))


def _calculate_layout(count: int) -> list[dict[str, int]]:
    """Return tile placement configs [{x, y, w, h}, ...] for camera count 1-4."""
    if count == 1:
        return [{"x": 0, "y": 0, "w": _WIN_W, "h": _WIN_H}]
    if count == 2:
        return [
            {"x": 0, "y": 0, "w": _WIN_W // 2, "h": _WIN_H},
            {"x": _WIN_W // 2, "y": 0, "w": _WIN_W // 2, "h": _WIN_H},
        ]
    if count == 3:
        return [
            {"x": 0, "y": 0, "w": _WIN_W // 2, "h": _WIN_H // 2},
            {"x": _WIN_W // 2, "y": 0, "w": _WIN_W // 2, "h": _WIN_H // 2},
            {"x": 0, "y": _WIN_H // 2, "w": _WIN_W, "h": _WIN_H // 2},
        ]
    # 4+ : 2x2 grid
    return [
        {"x": 0, "y": 0, "w": _TILE_W, "h": _TILE_H},
        {"x": _TILE_W, "y": 0, "w": _TILE_W, "h": _TILE_H},
        {"x": 0, "y": _TILE_H, "w": _TILE_W, "h": _TILE_H},
        {"x": _TILE_W, "y": _TILE_H, "w": _TILE_W, "h": _TILE_H},
    ]


def _build_ydl_opts(extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build yt-dlp options that never touch a locked browser cookie DB.
    
    1. If config/youtube_cookies.txt exists, use it (most reliable).
    2. Otherwise disable browser cookies entirely — public live webcams
       don't need auth, so a locked Chrome DB should never break us.
    3. Use Node.js (already installed) to solve YouTube JS challenges.
       Without a JS runtime yt-dlp cannot extract HLS stream URLs at all.
    """
    opts: dict[str, Any] = {
        "quiet": True,
        "js_runtimes": {"node": {}},   # Node v24 is installed; required for stream extraction
    }
    if _COOKIES_TXT_PATH.exists():
        opts["cookies"] = str(_COOKIES_TXT_PATH)
    else:
        opts["cookiesfrombrowser"] = None
    if extra:
        opts.update(extra)
    return opts


def is_search_throttled() -> bool:
    """Return True if YouTube search appears to be rate-limited right now."""
    if _throttle_detected_at is None:
        return False
    return (time.time() - _throttle_detected_at) < _SEARCH_COOLDOWN_SEC


# ════════════════════════════════════════════════════════════════════════════════
#  AMBIGUOUS LOCATION DETECTION
# ════════════════════════════════════════════════════════════════════════════════

_AMBIGUOUS_LOCS: dict[str, list[str]] = {
    "naples":      ["Naples, Florida", "Naples, Italy"],
    "melbourne":   ["Melbourne, Florida", "Melbourne, Australia"],
    "paris":       ["Paris, France", "Paris, Texas"],
    "birmingham":  ["Birmingham, Alabama", "Birmingham, UK"],
    "glasgow":     ["Glasgow, Scotland", "Glasgow, Kentucky"],
    "san jose":    ["San Jose, California", "San Jose, Costa Rica"],
    "santiago":    ["Santiago, Chile", "Santiago, Cuba"],
    "manchester":  ["Manchester, UK", "Manchester, New Hampshire"],
    "perth":       ["Perth, Australia", "Perth, Scotland"],
    "newcastle":   ["Newcastle, UK", "Newcastle, Australia"],
    "bristol":     ["Bristol, UK", "Bristol, Tennessee"],
    "hamilton":    ["Hamilton, Ontario", "Hamilton, New Zealand"],
    "milan":       ["Milan, Italy", "Milan, Tennessee"],
    "adelaide":    ["Adelaide, Australia", "Adelaide, South Africa"],
    "springfield": ["Springfield, Missouri", "Springfield, Illinois", "Springfield, Massachusetts"],
    "salem":       ["Salem, Massachusetts", "Salem, Oregon", "Salem, India"],
    "kingston":    ["Kingston, Jamaica", "Kingston, Ontario", "Kingston, UK"],
    "malaga":      ["Malaga, Spain", "Malaga, New Jersey"],
    "valencia":    ["Valencia, Spain", "Valencia, California"],
    "portland":    ["Portland, Oregon", "Portland, Maine"],
    "auburn":      ["Auburn, Alabama", "Auburn, California"],
    "greenville":  ["Greenville, South Carolina", "Greenville, North Carolina"],
}

_CAMERA_PREFS_PATH = Path(__file__).parent.parent / "preferences" / "camera_prefs.json"
_CAMERA_PREFS_PATH.parent.mkdir(parents=True, exist_ok=True)


def _load_camera_prefs() -> dict[str, str]:
    if _CAMERA_PREFS_PATH.exists():
        try:
            return json.loads(_CAMERA_PREFS_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _save_camera_prefs(prefs: dict[str, str]) -> None:
    try:
        _CAMERA_PREFS_PATH.write_text(json.dumps(prefs, indent=2), encoding="utf-8")
    except Exception:
        pass


def _check_ambiguous(location: str) -> tuple[bool, list[str] | None, str | None]:
    """Check if location is ambiguous. Returns (is_ambiguous, options, resolved)."""
    loc_lower = location.lower().strip()
    prefs = _load_camera_prefs()
    if loc_lower in prefs:
        return (False, None, prefs[loc_lower])
    if loc_lower in _AMBIGUOUS_LOCS:
        return (True, _AMBIGUOUS_LOCS[loc_lower], None)
    return (False, None, None)


def _resolve_ambiguous(location: str, choice: str) -> None:
    """Store user's preference for an ambiguous location."""
    loc_lower = location.lower().strip()
    prefs = _load_camera_prefs()
    prefs[loc_lower] = choice
    _save_camera_prefs(prefs)


# ════════════════════════════════════════════════════════════════════════════════
#  GEOGRAPHIC FALLBACK CHAIN
#  City → State/Province → Country → Region
# ════════════════════════════════════════════════════════════════════════════════

_GEO_PARENT: dict[str, str] = {
    # Florida cities
    "pompano beach": "Florida", "fort lauderdale": "Florida", "boca raton": "Florida",
    "key west": "Florida", "daytona beach": "Florida", "naples": "Florida",
    "jacksonville": "Florida", "sarasota": "Florida", "clearwater": "Florida",
    "pensacola": "Florida", "destin": "Florida", "panama city": "Florida",
    "west palm": "Florida", "melbourne": "Florida", "cocoa beach": "Florida",
    "st. augustine": "Florida", "gainesville": "Florida",
    # New York boroughs
    "brooklyn": "New York", "manhattan": "New York", "bronx": "New York",
    "queens": "New York", "staten island": "New York",
    # California areas
    "hollywood": "California", "santa monica": "California", "malibu": "California",
    "san diego": "California", "sacramento": "California", "monterey": "California",
    "silicon valley": "California",
    # Massachusetts
    "cambridge": "Massachusetts", "somerville": "Massachusetts",
    # New Jersey
    "camden": "New Jersey", "newark": "New Jersey", "jersey city": "New Jersey",
    # Michigan
    "ann arbor": "Michigan", "grand rapids": "Michigan",
    # Colorado
    "boulder": "Colorado", "fort collins": "Colorado", "aspen": "Colorado",
    # Japan cities
    "shibuya": "Japan", "shinjuku": "Japan", "ginza": "Japan", "akihabara": "Japan",
    "yokohama": "Japan", "sapporo": "Japan", "fukuoka": "Japan", "kyoto": "Japan",
    "osaka": "Japan",
    # UK cities
    "oxford": "United Kingdom", "cambridge uk": "United Kingdom", "bath": "United Kingdom",
    "manchester": "United Kingdom", "liverpool": "United Kingdom", "birmingham": "United Kingdom",
    "edinburgh": "United Kingdom", "glasgow": "United Kingdom",
    # France cities
    "nice": "France", "lyon": "France", "marseille": "France", "toulouse": "France",
    "bordeaux": "France", "strasbourg": "France",
    # Italy cities
    "venice": "Italy", "milan": "Italy", "naples": "Italy", "florence": "Italy",
    "turin": "Italy", "pisa": "Italy", "verona": "Italy", "genoa": "Italy",
    # Germany cities
    "munich": "Germany", "hamburg": "Germany", "cologne": "Germany",
    "frankfurt": "Germany", "stuttgart": "Germany", "dresden": "Germany",
    # Spain cities
    "valencia": "Spain", "seville": "Spain", "bilbao": "Spain", "malaga": "Spain",
    # Greece islands
    "santorini": "Greece", "mykonos": "Greece", "crete": "Greece", "rhodes": "Greece",
    # South Korea cities
    "busan": "South Korea", "incheon": "South Korea", "daejeon": "South Korea",
    # India cities
    "delhi": "India", "bangalore": "India", "chennai": "India",
    "kolkata": "India", "hyderabad": "India", "pune": "India",
    # Turkey cities
    "ankara": "Turkey", "izmir": "Turkey", "antalya": "Turkey",
    # Australia cities
    "brisbane": "Australia", "perth": "Australia", "adelaide": "Australia",
    # New Zealand cities
    "wellington": "New Zealand", "christchurch": "New Zealand", "queenstown": "New Zealand",
    # Brazil cities
    "sao paulo": "Brazil", "brasilia": "Brazil", "salvador": "Brazil",
    # Argentina cities
    "cordoba": "Argentina", "mendoza": "Argentina",
    # Mexico cities
    "tulum": "Mexico", "playa del carmen": "Mexico", "cozumel": "Mexico",
    "guadalajara": "Mexico", "cabo": "Mexico", "puerto vallarta": "Mexico",
    # Thailand cities
    "chiang mai": "Thailand", "phuket": "Thailand", "pattaya": "Thailand", "krabi": "Thailand",
    # China cities
    "shanghai": "China", "guangzhou": "China", "shenzhen": "China", "chengdu": "China",
    "hangzhou": "China", "xi'an": "China", "nanjing": "China",
    # Taiwan / Macau / HK
    "macau": "China", "taipei": "Taiwan", "kaohsiung": "Taiwan",
    # Malaysia
    "kuala lumpur": "Malaysia", "penang": "Malaysia",
    # Egypt cities
    "alexandria": "Egypt", "luxor": "Egypt", "sharm el sheikh": "Egypt",
    # South Africa cities
    "johannesburg": "South Africa", "durban": "South Africa", "pretoria": "South Africa",
    # Morocco cities
    "casablanca": "Morocco", "fes": "Morocco", "rabat": "Morocco", "tangier": "Morocco",
    # Kenya cities
    "mombasa": "Kenya", "kisumu": "Kenya",
    # Israel cities
    "tel aviv": "Israel", "haifa": "Israel", "eilat": "Israel",
    # Jordan cities
    "amman": "Jordan", "aqaba": "Jordan",
    # Costa Rica
    "guanacaste": "Costa Rica", "tamarindo": "Costa Rica", "manuel antonio": "Costa Rica",
    # Ecuador
    "quito": "Ecuador", "guayaquil": "Ecuador", "cuenca": "Ecuador",
    # Venezuela
    "maracaibo": "Venezuela", "valencia venezuela": "Venezuela",
    # Colombia cities
    "medellin": "Colombia", "cali": "Colombia", "barranquilla": "Colombia",
    # Panama
    "colon": "Panama", "david panama": "Panama",
    # Peru
    "cusco": "Peru", "arequipa": "Peru", "machu picchu": "Peru",
    # US states (fallback to country)
    "florida": "United States", "california": "United States", "texas": "United States",
    "new york": "United States", "hawaii": "United States", "illinois": "United States",
    "nevada": "United States", "colorado": "United States", "massachusetts": "United States",
    "new jersey": "United States", "michigan": "United States", "washington": "United States",
    "arizona": "United States", "oregon": "United States", "pennsylvania": "United States",
    "georgia": "United States", "north carolina": "United States", "virginia": "United States",
    "tennessee": "United States", "missouri": "United States", "indiana": "United States",
    "maryland": "United States", "wisconsin": "United States", "minnesota": "United States",
    "south carolina": "United States", "alabama": "United States", "louisiana": "United States",
    "kentucky": "United States", "oklahoma": "United States", "connecticut": "United States",
    "utah": "United States", "iowa": "United States", "arkansas": "United States",
    "mississippi": "United States", "kansas": "United States", "new mexico": "United States",
    "nebraska": "United States", "west virginia": "United States", "idaho": "United States",
    "hawaii": "United States", "new hampshire": "United States", "maine": "United States",
    "montana": "United States", "rhode island": "United States", "delaware": "United States",
    "south dakota": "United States", "north dakota": "United States", "alaska": "United States",
    "vermont": "United States", "wyoming": "United States", "dc": "United States",
    # Countries (fallback to continent/region)
    "costa rica": "Central America", "panama": "Central America",
    "guatemala": "Central America", "belize": "Central America",
    "colombia": "South America", "ecuador": "South America", "venezuela": "South America",
    "peru": "South America", "bolivia": "South America", "paraguay": "South America",
    "uruguay": "South America", "chile": "South America",
    "france": "Europe", "germany": "Europe", "italy": "Europe", "spain": "Europe",
    "netherlands": "Europe", "belgium": "Europe", "switzerland": "Europe",
    "austria": "Europe", "sweden": "Europe", "norway": "Europe", "denmark": "Europe",
    "finland": "Europe", "poland": "Europe", "czech republic": "Europe",
    "hungary": "Europe", "romania": "Europe", "portugal": "Europe",
    "ireland": "Europe", "scotland": "United Kingdom", "england": "United Kingdom",
    "united kingdom": "Europe",
    "south korea": "Asia", "taiwan": "Asia", "malaysia": "Asia",
    "indonesia": "Asia", "philippines": "Asia", "vietnam": "Asia",
    "cambodia": "Asia", "laos": "Asia", "myanmar": "Asia",
    "egypt": "Africa", "south africa": "Africa", "morocco": "Africa",
    "kenya": "Africa", "nigeria": "Africa", "ghana": "Africa",
    "ethiopia": "Africa", "tanzania": "Africa", "uganda": "Africa",
    "zimbabwe": "Africa", "botswana": "Africa", "namibia": "Africa",
    "israel": "Middle East", "jordan": "Middle East", "saudi arabia": "Middle East",
    "uae": "Middle East", "qatar": "Middle East", "kuwait": "Middle East",
    "oman": "Middle East", "bahrain": "Middle East",
    "new zealand": "Oceania", "fiji": "Oceania",
}


# ════════════════════════════════════════════════════════════════════════════════
#  YOUTUBE SEARCH
# ════════════════════════════════════════════════════════════════════════════════

# Hardcoded fallback cameras for when YouTube search fails or returns nothing
_FALLBACK_CAMERAS: dict[str, list[dict[str, Any]]] = {
    "florida": [
        {"name": "Miami Biscayne Bay", "url": "5YCajRjvWCg", "type": "youtube", "lat": 25.79, "lon": -80.18},
        {"name": "St. Augustine LIVE", "url": "ZksWoEAhmTU", "type": "youtube", "lat": 29.90, "lon": -81.30},
        {"name": "Clearwater Beach", "url": "V7sUbjD_e3I", "type": "youtube", "lat": 27.98, "lon": -82.83},
        {"name": "Vilano Boat Ramp", "url": "S8afSTXKkdw", "type": "youtube", "lat": 29.90, "lon": -81.30},
    ],
    "germany": [
        {"name": "Destination Deutschland", "url": "Li3Dvqlo5uE", "type": "youtube", "lat": 52.52, "lon": 13.40},
        {"name": "Spotlight Germany", "url": "aYtgGjMDagw", "type": "youtube", "lat": 52.52, "lon": 13.40},
        {"name": "Berlin Alexanderplatz", "url": "IRqboacDNFg", "type": "youtube", "lat": 52.52, "lon": 13.40},
    ],
    "united states": [
        {"name": "Miami Biscayne Bay", "url": "5YCajRjvWCg", "type": "youtube", "lat": 25.79, "lon": -80.18},
        {"name": "St. Augustine LIVE", "url": "ZksWoEAhmTU", "type": "youtube", "lat": 29.90, "lon": -81.30},
        {"name": "Times Square", "url": "z-jYdOIKcTQ", "type": "youtube", "lat": 40.76, "lon": -73.98},
        {"name": "Fremont Street Vegas", "url": "ZvYvZLfPatQ", "type": "youtube", "lat": 36.17, "lon": -115.14},
    ],
    "japan": [
        {"name": "LIVE Japan Armchair", "url": "gCu45mPX77Y", "type": "youtube", "lat": 35.69, "lon": 139.69},
        {"name": "Tokyo Shinjuku", "url": "DjdUEyjx8GM", "type": "youtube", "lat": 35.69, "lon": 139.69},
    ],
    "europe": [
        {"name": "London Abbey Road", "url": "M3EYAY2MftI", "type": "youtube", "lat": 51.53, "lon": -0.18},
        {"name": "Paris Sacre Coeur", "url": "wo0wNhAy4NE", "type": "youtube", "lat": 48.89, "lon": 2.34},
        {"name": "Berlin Alexanderplatz", "url": "IRqboacDNFg", "type": "youtube", "lat": 52.52, "lon": 13.40},
    ],
    "africa": [
        {"name": "Cape Town Sea Point", "url": "bI9Po4-k6U0", "type": "youtube", "lat": -33.92, "lon": 18.42},
        {"name": "Nairobi City Live", "url": "bQq6L2b7x-U", "type": "youtube", "lat": -1.29, "lon": 36.82},
        {"name": "Marrakech Morocco", "url": "eN6e0p0J8-0", "type": "youtube", "lat": 31.63, "lon": -7.99},
    ],
    "world": [
        {"name": "Miami Biscayne Bay", "url": "5YCajRjvWCg", "type": "youtube", "lat": 25.79, "lon": -80.18},
        {"name": "St. Augustine LIVE", "url": "ZksWoEAhmTU", "type": "youtube", "lat": 29.90, "lon": -81.30},
        {"name": "Destination Deutschland", "url": "Li3Dvqlo5uE", "type": "youtube", "lat": 52.52, "lon": 13.40},
        {"name": "LIVE Japan Armchair", "url": "gCu45mPX77Y", "type": "youtube", "lat": 35.69, "lon": 139.69},
    ],
}


# ── Location aliases for robust title matching ────────────────────────────────
_LOCATION_ALIASES: dict[str, list[str]] = {
    "ethiopia":      ["ethiopia", "ethiopian", "addis ababa", "addis"],
    "kenya":         ["kenya", "kenyan", "nairobi", "mombasa", "kisumu"],
    "nigeria":       ["nigeria", "nigerian", "lagos", "abuja", "ibadan"],
    "ghana":         ["ghana", "ghanaian", "accra", "kumasi"],
    "tanzania":      ["tanzania", "tanzanian", "dar es salaam", "zanzibar", "arusha"],
    "uganda":        ["uganda", "ugandan", "kampala"],
    "south africa":  ["south africa", "south african", "cape town", "johannesburg", "durban", "pretoria"],
    "morocco":       ["morocco", "moroccan", "marrakech", "casablanca", "fes", "rabat", "tangier"],
    "egypt":         ["egypt", "egyptian", "cairo", "alexandria", "luxor", "giza"],
    "india":         ["india", "indian", "mumbai", "delhi", "bangalore", "chennai", "kolkata", "hyderabad"],
    "japan":         ["japan", "japanese", "tokyo", "osaka", "kyoto", "yokohama", "sapporo", "fukuoka"],
    "china":         ["china", "chinese", "beijing", "shanghai", "guangzhou", "shenzhen", "chengdu"],
    "south korea":   ["south korea", "korean", "seoul", "busan", "incheon"],
    "thailand":      ["thailand", "thai", "bangkok", "chiang mai", "phuket", "pattaya"],
    "vietnam":       ["vietnam", "vietnamese", "hanoi", "ho chi minh", "saigon", "da nang"],
    "indonesia":     ["indonesia", "indonesian", "jakarta", "bali", "surabaya"],
    "philippines":   ["philippines", "filipino", "manila", "cebu"],
    "malaysia":      ["malaysia", "malaysian", "kuala lumpur", "penang"],
    "brazil":        ["brazil", "brazilian", "rio de janeiro", "sao paulo", "brasilia", "salvador"],
    "colombia":      ["colombia", "colombian", "bogota", "medellin", "cali", "cartagena"],
    "peru":          ["peru", "peruvian", "lima", "cusco", "machu picchu"],
    "argentina":     ["argentina", "argentinian", "buenos aires", "cordoba", "mendoza"],
    "mexico":        ["mexico", "mexican", "ciudad de mexico", "guadalajara", "monterrey", "tulum", "cancun"],
    "france":        ["france", "french", "paris", "nice", "lyon", "marseille", "bordeaux"],
    "germany":       ["germany", "german", "berlin", "munich", "hamburg", "cologne", "frankfurt", "deutschland"],
    "italy":         ["italy", "italian", "rome", "milan", "venice", "florence", "naples"],
    "spain":         ["spain", "spanish", "madrid", "barcelona", "seville", "valencia", "bilbao"],
    "united kingdom":["united kingdom", "uk", "england", "british", "london", "manchester", "birmingham", "liverpool", "edinburgh"],
    "netherlands":   ["netherlands", "dutch", "amsterdam", "rotterdam", "the hague"],
    "portugal":      ["portugal", "portuguese", "lisbon", "porto"],
    "greece":        ["greece", "greek", "athens", "thessaloniki", "santorini", "mykonos"],
    "turkey":        ["turkey", "turkish", "istanbul", "ankara", "izmir", "antalya"],
    "russia":        ["russia", "russian", "moscow", "st. petersburg", "saint petersburg"],
    "australia":     ["australia", "australian", "sydney", "melbourne", "brisbane", "perth", "adelaide"],
    "new zealand":   ["new zealand", "kiwi", "auckland", "wellington", "christchurch", "queenstown"],
    "canada":        ["canada", "canadian", "toronto", "montreal", "vancouver", "calgary", "ottawa"],
    "united states": ["united states", "usa", "america", "american"],
    "florida":       ["florida", "miami", "tampa", "orlando", "jacksonville", "fort lauderdale",
                      "pensacola", "sarasota", "clearwater", "key west", "daytona"],
    "california":    ["california", "los angeles", "san francisco", "san diego", "sacramento",
                      "hollywood", "santa monica", "malibu", "silicon valley"],
    "new york":      ["new york", "nyc", "manhattan", "brooklyn", "bronx", "queens"],
    "north carolina":["north carolina", "nc", "charlotte", "raleigh", "outer banks"],
    "texas":         ["texas", "houston", "dallas", "austin", "san antonio"],
    "africa":        ["africa", "african"],
    "asia":          ["asia", "asian"],
    "europe":        ["europe", "european"],
    "south america": ["south america"],
    "central america":["central america"],
    "middle east":   ["middle east"],
    "oceania":       ["oceania", "pacific"],
}

# Well-known cities that disqualify a result if they appear
# and don't belong to the requested location.
_DISQUALIFYING_CITIES: list[str] = [
    "rome", "paris", "london", "berlin", "tokyo", "sydney", "dubai",
    "moscow", "beijing", "shanghai", "istanbul", "bangkok", "singapore",
    "amsterdam", "barcelona", "madrid", "vienna", "prague", "budapest",
    "miami", "new york", "los angeles", "chicago", "las vegas",
    "toronto", "montreal", "vancouver",
    "cairo", "nairobi", "johannesburg", "cape town", "lagos",
    "mumbai", "delhi", "bangalore",
    "seoul", "hong kong",
    "rio de janeiro", "sao paulo", "buenos aires", "bogota",
    "mexico city", "lima", "santiago",
    "addis ababa", "accra", "kampala", "dar es salaam",
]


def _safe_print(text: str) -> None:
    """Print safely on Windows consoles that can't handle Unicode emojis."""
    try:
        print(text, flush=True)
    except UnicodeEncodeError:
        clean = text.encode("ascii", "ignore").decode("ascii")
        print(clean, flush=True)


# Major cities per country — used for same-country fallback when city query has 0 results
_MAJOR_CITIES: dict[str, list[str]] = {
    "france": ["Paris", "Nice", "Lyon", "Marseille", "Bordeaux", "Strasbourg"],
    "italy": ["Rome", "Venice", "Milan", "Naples", "Florence", "Turin", "Pisa", "Verona"],
    "germany": ["Berlin", "Munich", "Hamburg", "Cologne", "Frankfurt", "Stuttgart"],
    "spain": ["Madrid", "Barcelona", "Seville", "Valencia", "Bilbao", "Malaga"],
    "united kingdom": ["London", "Manchester", "Birmingham", "Liverpool", "Edinburgh", "Glasgow"],
    "netherlands": ["Amsterdam", "Rotterdam", "The Hague"],
    "portugal": ["Lisbon", "Porto"],
    "greece": ["Athens", "Thessaloniki", "Santorini", "Mykonos"],
    "turkey": ["Istanbul", "Ankara", "Izmir", "Antalya"],
    "united states": ["New York", "Los Angeles", "Chicago", "Miami", "Las Vegas", "San Francisco", "Boston", "Seattle"],
    "japan": ["Tokyo", "Osaka", "Kyoto", "Yokohama", "Sapporo", "Fukuoka"],
    "china": ["Beijing", "Shanghai", "Guangzhou", "Shenzhen", "Chengdu"],
    "india": ["Mumbai", "Delhi", "Bangalore", "Chennai", "Kolkata"],
    "brazil": ["Rio de Janeiro", "Sao Paulo", "Brasilia", "Salvador"],
    "mexico": ["Mexico City", "Guadalajara", "Monterrey", "Tulum", "Cancun"],
    "canada": ["Toronto", "Montreal", "Vancouver", "Calgary", "Ottawa"],
    "australia": ["Sydney", "Melbourne", "Brisbane", "Perth", "Adelaide"],
    "south africa": ["Cape Town", "Johannesburg", "Durban", "Pretoria"],
    "egypt": ["Cairo", "Alexandria", "Luxor"],
    "morocco": ["Marrakech", "Casablanca", "Fes", "Rabat", "Tangier"],
    "kenya": ["Nairobi", "Mombasa"],
    "nigeria": ["Lagos", "Abuja"],
    "ethiopia": ["Addis Ababa"],
    "ghana": ["Accra", "Kumasi"],
    "tanzania": ["Dar es Salaam", "Zanzibar", "Arusha"],
    "uganda": ["Kampala"],
    "russia": ["Moscow", "St. Petersburg"],
    "south korea": ["Seoul", "Busan", "Incheon"],
    "thailand": ["Bangkok", "Chiang Mai", "Phuket", "Pattaya"],
    "vietnam": ["Hanoi", "Ho Chi Minh City", "Da Nang"],
    "indonesia": ["Jakarta", "Bali", "Surabaya"],
    "malaysia": ["Kuala Lumpur", "Penang"],
    "philippines": ["Manila", "Cebu"],
    "colombia": ["Bogota", "Medellin", "Cali", "Cartagena"],
    "peru": ["Lima", "Cusco"],
    "argentina": ["Buenos Aires", "Cordoba", "Mendoza"],
    "chile": ["Santiago"],
    "new zealand": ["Auckland", "Wellington", "Christchurch"],
}


def _location_matches_title(location: str, title: str, parent_terms: list[str] | None = None) -> bool:
    """Return True if video title plausibly matches the requested location.
    Two-stage check:
      1. POSITIVE: an alias/synonym for the location appears in the title.
      2. NEGATIVE: no well-known city from a *different* region appears.

    parent_terms: optional extra terms accepted for first-level leniency.
    e.g. searching "Paris" also accepts titles mentioning "France".
    """
    loc_lower = location.lower().strip()
    text = title.lower()

    # ── Positive check ──
    aliases = _LOCATION_ALIASES.get(loc_lower, [loc_lower])
    # Expand with children for region/continent searches
    expanded = list(aliases)
    for child, p in _GEO_PARENT.items():
        if p.lower() == loc_lower:
            expanded.extend(_LOCATION_ALIASES.get(child, [child]))

    # Also accept parent terms (e.g. "France" for "Paris" search)
    if parent_terms:
        expanded.extend(t.lower() for t in parent_terms)

    # Also accept individual words from the location query
    # (e.g. "Paris, France" → also match "paris" alone)
    for word in re.split(r"[\s,]+", loc_lower):
        if len(word) > 2 and word not in expanded:
            expanded.append(word)

    positive_hit = any(alias in text for alias in expanded)
    if not positive_hit:
        return False

    # ── Negative check ──
    accepted_terms: set[str] = set(expanded)
    parent = _GEO_PARENT.get(loc_lower)
    if parent:
        accepted_terms.update(_LOCATION_ALIASES.get(parent.lower(), [parent.lower()]))
    # Parent terms are also accepted in negative check
    if parent_terms:
        accepted_terms.update(t.lower() for t in parent_terms)

    for city in _DISQUALIFYING_CITIES:
        if city in text and city not in accepted_terms:
            return False
    return True


def _filter_by_location(cameras: list[dict], location: str, parent_terms: list[str] | None = None) -> list[dict]:
    """Filter camera dicts, keeping only those whose title matches the location."""
    validated = []
    for cam in cameras:
        # Use full title for filtering if available
        title = cam.get("full_name", cam.get("name", ""))
        if _location_matches_title(location, title, parent_terms):
            validated.append(cam)
        else:
            _safe_print(f"  [Cam] Filtered out (wrong location): {title[:60]}")
    return validated


def _search_youtube(location: str, max_results: int = 8, parent_terms: list[str] | None = None) -> list[dict[str, Any]]:
    """Search YouTube for live webcams. Returns [{name, url(video_id), type}]."""
    global _last_search_success, _throttle_detected_at

    loc_lower = location.lower().strip()

    def _get_fallback() -> list[dict[str, Any]]:
        fb = _FALLBACK_CAMERAS.get(loc_lower, [])
        if fb:
            _safe_print(f"  [Cam] Using fallback cameras for {location}")
        return list(fb)

    if not _HAS_YTDLP:
        return _get_fallback()

    found: list[dict[str, Any]] = []
    throttled_error_seen = False
    queries = [
        f"{location} live webcam 24/7",
        f"{location} live camera",
        f"{location} live stream",
    ]

    _THROTTLE_PHRASES = (
        "429", "too many requests", "rate limit",
        "sign in to confirm", "unable to download", "po token",
    )
    _COOKIE_ERR_PHRASES = ("failed to load cookies", "could not copy", "cookie database")

    def _run_search(ydl_opts: dict[str, Any]) -> list[dict[str, Any]]:
        """Run one search pass and return entries."""
        out: list[dict[str, Any]] = []
        ydl = yt_dlp.YoutubeDL(ydl_opts)
        for q in queries:
            if len(out) >= max_results:
                break
            try:
                res = ydl.extract_info(f"ytsearch{max_results}:{q}", download=False)
                entries = res.get("entries", []) if res else []
                for e in entries:
                    vid = e.get("id")
                    title = e.get("title", "Camera")
                    if vid and not any(vid == f.get("url") for f in out):
                        # Store full title for filtering; truncate only for display
                        out.append({"name": title[:50], "full_name": title, "url": vid, "type": "youtube"})
            except Exception as exc:
                msg = str(exc).lower()
                _safe_print(f"  [Cam] Search query failed: {exc}")
                if any(s in msg for s in _THROTTLE_PHRASES):
                    nonlocal throttled_error_seen
                    throttled_error_seen = True
                if any(s in msg for s in _COOKIE_ERR_PHRASES):
                    raise  # bubble up so caller can retry without cookies
        return out

    # ── First pass: cookies.txt or no cookies ──
    try:
        opts = _build_ydl_opts({"playlistend": max_results, "extract_flat": True, "ignoreerrors": True})
        found = _run_search(opts)
    except Exception:
        # Cookie failure — retry clean
        print("  [Cam] Cookie error, retrying without cookies...", flush=True)
        try:
            opts = _build_ydl_opts({"playlistend": max_results, "extract_flat": True, "ignoreerrors": True})
            found = _run_search(opts)
        except Exception as exc:
            _safe_print(f"  [Cam] YouTube search failed: {exc}")
            msg = str(exc).lower()
            if any(s in msg for s in _THROTTLE_PHRASES):
                throttled_error_seen = True

    if found:
        # Validate: keep only results that actually match the requested location
        validated = _filter_by_location(found, location, parent_terms)
        if validated:
            _safe_print(f"  [Cam] {len(validated)}/{len(found)} results passed location check for '{location}'")
            _last_search_success = time.time()
            _throttle_detected_at = None
            return validated
        else:
            _safe_print(f"  [Cam] All {len(found)} results failed location check for '{location}' -- using fallback")

    if throttled_error_seen:
        _throttle_detected_at = time.time()
        _safe_print("  [Cam] Throttle detected -- search paused for 60 minutes.")

    return _get_fallback()


def _yt_stream_url(video_id: str) -> str | None:
    """Resolve a YouTube video ID to an HLS stream URL."""
    if not _HAS_YTDLP:
        return None

    _COOKIE_ERR_PHRASES = ("failed to load cookies", "could not copy", "cookie database")

    def _run_extract(opts: dict[str, Any]) -> str | None:
        ydl = yt_dlp.YoutubeDL(opts)
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)
        return info.get("url") if info else None

    try:
        opts = _build_ydl_opts({"format": "best[height<=720]"})
        return _run_extract(opts)
    except Exception as exc:
        msg = str(exc).lower()
        if any(s in msg for s in _COOKIE_ERR_PHRASES):
            print("  [Cam] Cookie error on extract, retrying without cookies...", flush=True)
            try:
                opts = _build_ydl_opts({"format": "best[height<=720]"})
                return _run_extract(opts)
            except Exception as exc2:
                _safe_print(f"  [Cam] Stream extract failed for {video_id}: {exc2}")
                return None
        _safe_print(f"  [Cam] Stream extract failed for {video_id}: {exc}")
        return None


def _extract_location_from_title(title: str) -> str:
    """Try to extract a city/place name from the video title."""
    t = title.lower()
    known = {
        "miami", "tampa", "orlando", "key west", "fort lauderdale", "pompano",
        "daytona", "naples", "jacksonville", "sarasota", "clearwater",
        "pensacola", "destin", "panama city", "west palm", "boca raton",
        "melbourne", "cocoa beach", "st. augustine", "gainesville",
        "tokyo", "osaka", "kyoto", "yokohama", "sapporo", "fukuoka", "shibuya",
        "new york", "los angeles", "chicago", "san francisco", "seattle",
        "las vegas", "honolulu", "boston", "denver", "austin", "dallas",
        "houston", "phoenix", "atlanta", "portland", "san diego", "philadelphia",
        "london", "paris", "berlin", "rome", "barcelona", "amsterdam", "madrid",
        "dubai", "singapore", "bangkok", "seoul", "sydney", "melbourne",
        "florida", "california", "japan", "germany", "france", "italy", "spain",
        "costa rica", "brazil", "mexico", "canada", "australia", "india",
    }
    for city in sorted(known, key=len, reverse=True):
        if city in t:
            return city.title()
    words = re.findall(r'[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*', title)
    for w in words:
        if len(w) > 3 and w.lower() not in {"live", "webcam", "camera", "stream", "youtube", "video", "watch", "from", "the", "and", "with", "for", "this", "that", "cam", "world", "earth", "weather", "traffic"}:
            return w
    return "Camera"


# ════════════════════════════════════════════════════════════════════════════════
#  CAMERA SLOT
# ════════════════════════════════════════════════════════════════════════════════

class _Slot:
    def __init__(self, cam: dict[str, Any], w: int, h: int, location_label: str):
        self.cam = dict(cam)
        self.w = w
        self.h = h
        self.label = location_label
        self.cap: Any = None
        self.frame: np.ndarray | None = None
        self.name = cam.get("name", "Camera")[:36]
        self.status = "init"
        self._opened_at = 0.0

    def _open(self) -> bool:
        vid = self.cam.get("url", "")
        if self.cam.get("type") == "youtube":
            url = _yt_stream_url(vid)
        else:
            url = vid
        if not url:
            self.status = "failed"
            return False
        self.cap = cv2.VideoCapture(url)
        if not self.cap.isOpened():
            self.cap.release()
            self.cap = None
            self.status = "failed"
            return False
        self.status = "ok"
        self._opened_at = time.time()
        return True

    def read(self) -> np.ndarray | None:
        if self.cap is None:
            if self.status == "init":
                if not self._open():
                    return None
            else:
                return None

        ret, frame = self.cap.read()
        if ret and frame is not None and frame.size > 0:
            self.frame = frame
            return frame

        if time.time() - self._opened_at < 10:
            return None

        self.close()
        self.status = "failed"
        return None

    def close(self) -> None:
        if self.cap:
            self.cap.release()
            self.cap = None

    def display(self) -> np.ndarray:
        if self.frame is not None:
            return cv2.resize(self.frame, (self.w, self.h), interpolation=cv2.INTER_LINEAR)
        ph = np.zeros((self.h, self.w, 3), dtype=np.uint8)
        text = "Offline" if self.status == "failed" else "Loading..."
        cv2.putText(ph, text, (20, self.h // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 100, 100), 2)
        return ph


# ════════════════════════════════════════════════════════════════════════════════
#  DASHBOARD
# ════════════════════════════════════════════════════════════════════════════════

_TILE_W, _TILE_H = 640, 480
_WIN_W = _TILE_W * 2
_WIN_H = _TILE_H * 2


class CameraDashboard:
    def __init__(self):
        self._cmd_q: queue.Queue[dict] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._running = False
        self._last_info: dict[str, Any] = {}

    def _ensure_thread(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._stop.clear()
            self._running = True
            self._thread = threading.Thread(target=self._loop, name="CamDash", daemon=True)
            self._thread.start()

    def _cascade_search(self, location: str) -> tuple[list[dict[str, Any]], list[str], str, int]:
        """Proximity-aware cascade: exact → city → state → neighbors → country → world.
        Returns: (cameras, tried[], source_location, total_found_count)"""
        geo = _geocode(location)
        chain = _build_proximity_chain(location, geo)
        _safe_print(f"  [Cam] Proximity chain: {str(chain)}")

        tried: list[str] = []
        all_cams: list[dict[str, Any]] = []
        seen_urls: set[str] = set()
        source = location.lower().strip()
        total_found = 0

        for idx, search_term in enumerate(chain):
            term_lower = search_term.lower().strip()
            if not term_lower or term_lower in tried:
                continue
            tried.append(term_lower)
            _safe_print(f"  [Cam] Searching: {search_term}")

            if idx == 0:
                # Exact query: yt-dlp search with lenient filtering (accept parent country)
                parent_terms: list[str] = []
                if geo:
                    if geo.get("country"):
                        parent_terms.append(geo["country"])
                    if geo.get("state"):
                        parent_terms.append(geo["state"])
                cams = _search_youtube(search_term, max_results=8, parent_terms=parent_terms)
            else:
                # Fallback levels: hardcoded first, then yt-dlp for regions
                cams = list(_FALLBACK_CAMERAS.get(term_lower, []))
                if cams:
                    _safe_print(f"  [Cam] Using fallback cameras for {search_term}")
                else:
                    cams = _search_youtube(search_term, max_results=4)

            before = len(all_cams)
            for c in cams:
                if c["url"] not in seen_urls:
                    seen_urls.add(c["url"])
                    all_cams.append(c)
            added = len(all_cams) - before
            total_found += added
            if added:
                source = term_lower

            # Rule: first level (exact query) — if ANY cameras found, stop.
            # Don't mix exact-match cameras with neighbor fallbacks.
            # Only start accumulating across the cascade if exact level returns 0.
            if idx == 0 and all_cams:
                break
            if idx > 0 and len(all_cams) >= 4:
                break

        # Sort by distance from request point so closest cameras appear first
        if geo and all_cams:
            all_cams = _sort_by_distance(all_cams, geo["lat"], geo["lon"])

        return all_cams, tried, source, total_found

    def show_dashboard(self, location: str) -> dict[str, Any]:
        """Search YouTube with geographic fallback, then show cameras.
        Returns info dict with keys: requested, tried[], count, fallback_from, shown,
        or ambiguous=True, options=[...] when clarification is needed."""
        if not _HAS_CV2:
            return {"error": "OpenCV not available", "count": 0}

        # Check for ambiguous location first
        is_ambig, options, resolved = _check_ambiguous(location)
        if is_ambig and options:
            return {
                "requested": location,
                "ambiguous": True,
                "options": options,
                "count": 0,
            }
        # Use resolved preference if stored
        search_loc = resolved if resolved else location

        results, tried, source, total_found = self._cascade_search(search_loc)
        info = {
            "requested": location,
            "search_location": source,
            "tried": tried,
            "count": len(results),
            "total_found": total_found,
            "fallback_from": None,
            "shown": 0,
            "ambiguous": False,
        }
        # If we ended up with cameras from a different location than requested
        if source.lower() != search_loc.lower().strip():
            info["fallback_from"] = search_loc

        info["throttled"] = is_search_throttled()

        # Build layout config based on actual camera count
        layout = _calculate_layout(len(results))
        self._ensure_thread()
        self._cmd_q.put({"action": "dashboard", "cameras": results, "layout": layout})
        self._last_info = info
        return info

    def close(self) -> None:
        """Signal the display thread to exit."""
        self._stop.set()
        self._cmd_q.put({"action": "close"})
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running and self._thread is not None and self._thread.is_alive()

    @property
    def last_info(self) -> dict[str, Any]:
        return dict(self._last_info)

    def rotate_layout(self) -> str:
        """No-op rotation for scheduler compatibility."""
        return "default"

    def _loop(self) -> None:
        screen_w, screen_h = 3440, 1440
        try:
            import tkinter as tk
            root = tk.Tk()
            screen_w = root.winfo_screenwidth()
            screen_h = root.winfo_screenheight()
            root.destroy()
        except Exception:
            pass

        win_name = "JARVIS Cameras"
        win_created = False
        slots: list[_Slot] = []
        font = cv2.FONT_HERSHEY_SIMPLEX
        pos_x = max(0, screen_w - _WIN_W - 40)
        pos_y = max(0, (screen_h - _WIN_H) // 2)
        _layout_rebuilt = False
        _first_frame_time: float | None = None

        while not self._stop.is_set():
            # ── drain commands ──
            while True:
                try:
                    cmd = self._cmd_q.get_nowait()
                except queue.Empty:
                    break
                a = cmd.get("action")
                if a == "close":
                    self._stop.set()
                    break
                elif a == "dashboard":
                    cams = list(cmd.get("cameras", []))
                    layout = cmd.get("layout", _calculate_layout(len(cams)))
                    for s in slots:
                        s.close()
                    slots = []
                    self._current_layout = layout
                    # Randomly pick up to 4, but keep order (proximity sorted)
                    if len(cams) > 4:
                        cams = cams[:4]
                    for i, cam in enumerate(cams):
                        cfg = layout[i] if i < len(layout) else {"w": _TILE_W, "h": _TILE_H}
                        label = _extract_location_from_title(cam.get("name", ""))
                        slots.append(_Slot(cam, cfg["w"], cfg["h"], label))
                    win_created = False
                    self._last_info["shown"] = len(slots)

            if self._stop.is_set():
                break

            if not slots:
                time.sleep(0.05)
                continue

            # Create window
            if not win_created:
                cv2.namedWindow(win_name, cv2.WINDOW_NORMAL)
                cv2.resizeWindow(win_name, _WIN_W, _WIN_H)
                cv2.moveWindow(win_name, pos_x, pos_y)
                win_created = True
                print(f"  [Cam] Window: {_WIN_W}x{_WIN_H} at ({pos_x},{pos_y})", flush=True)

            # Detect if user closed window via OS X button
            try:
                if cv2.getWindowProperty(win_name, cv2.WND_PROP_VISIBLE) < 1:
                    print("  [Cam] Window closed by user.", flush=True)
                    self._stop.set()
                    break
            except Exception:
                pass

            # Read frames
            for slot in slots:
                try:
                    slot.read()
                except Exception as e:
                    safe = str(e).encode('ascii', 'ignore').decode()
                    print(f"  [Cam] Read error: {safe}", flush=True)
                    slot.status = "failed"

            # ── Auto re-layout: close dead cameras, expand live ones ──
            if slots and not _layout_rebuilt:
                # Track when we first get actual video frames
                any_frame = any(s.frame is not None for s in slots)
                if any_frame and _first_frame_time is None:
                    _first_frame_time = time.time()

                if _first_frame_time and (time.time() - _first_frame_time) > 8:
                    live_slots = [s for s in slots if s.frame is not None]
                    dead_slots = [s for s in slots if s.frame is None]
                    assigned = len(slots)
                    live_count = len(live_slots)

                    if live_count > 0 and live_count < assigned and live_count <= 4:
                        _safe_print(f"  [Cam] Re-layout: {live_count}/{assigned} cameras live")
                        for s in dead_slots:
                            s.close()
                        # Rebuild layout for live cameras only
                        new_layout = _calculate_layout(live_count)
                        self._current_layout = new_layout
                        for i, s in enumerate(live_slots):
                            if i < len(new_layout):
                                s.w = new_layout[i]["w"]
                                s.h = new_layout[i]["h"]
                        slots = live_slots
                        self._last_info["shown"] = len(slots)
                    _layout_rebuilt = True

            # Build canvas using dynamic layout
            canvas = np.zeros((_WIN_H, _WIN_W, 3), dtype=np.uint8)
            layout = getattr(self, "_current_layout", _calculate_layout(len(slots)))
            for i, slot in enumerate(slots):
                if i >= len(layout):
                    break
                frame = slot.display()
                cfg = layout[i]
                x, y, w, h = cfg["x"], cfg["y"], cfg["w"], cfg["h"]
                # Ensure frame matches slot size
                if frame.shape[1] != w or frame.shape[0] != h:
                    frame = cv2.resize(frame, (w, h), interpolation=cv2.INTER_LINEAR)
                canvas[y:y+h, x:x+w] = frame
                # Location label
                cv2.putText(canvas, slot.label, (x + 10, y + 22), font, 0.55, (255, 255, 0), 2)
                # Stream name
                cv2.putText(canvas, slot.name, (x + 10, y + 44), font, 0.45, (0, 255, 170), 1)
                # X close button (top-right of this tile)
                x2 = x + w
                cv2.line(canvas, (x2 - 18, y + 6), (x2 - 6, y + 18), (0, 0, 255), 2)
                cv2.line(canvas, (x2 - 6, y + 6), (x2 - 18, y + 18), (0, 0, 255), 2)

            cv2.imshow(win_name, canvas)
            key = cv2.waitKey(30) & 0xFF
            if key == 27:
                print("  [Cam] ESC pressed.", flush=True)
                self._stop.set()
                break

        # ── cleanup ──
        for s in slots:
            s.close()
        try:
            cv2.destroyWindow(win_name)
        except Exception:
            pass
        self._running = False
        print("  [Cam] Display thread exited.", flush=True)