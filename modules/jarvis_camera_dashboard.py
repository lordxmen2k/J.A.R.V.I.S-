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
        {"name": "Miami Biscayne Bay", "url": "5YCajRjvWCg", "type": "youtube"},
        {"name": "St. Augustine LIVE", "url": "ZksWoEAhmTU", "type": "youtube"},
        {"name": "Clearwater Beach", "url": "V7sUbjD_e3I", "type": "youtube"},
        {"name": "Vilano Boat Ramp", "url": "S8afSTXKkdw", "type": "youtube"},
    ],
    "germany": [
        {"name": "Destination Deutschland", "url": "Li3Dvqlo5uE", "type": "youtube"},
        {"name": "Spotlight Germany", "url": "aYtgGjMDagw", "type": "youtube"},
        {"name": "Berlin Alexanderplatz", "url": "IRqboacDNFg", "type": "youtube"},
    ],
    "united states": [
        {"name": "Miami Biscayne Bay", "url": "5YCajRjvWCg", "type": "youtube"},
        {"name": "St. Augustine LIVE", "url": "ZksWoEAhmTU", "type": "youtube"},
        {"name": "Times Square", "url": "z-jYdOIKcTQ", "type": "youtube"},
        {"name": "Fremont Street Vegas", "url": "ZvYvZLfPatQ", "type": "youtube"},
    ],
    "japan": [
        {"name": "LIVE Japan Armchair", "url": "gCu45mPX77Y", "type": "youtube"},
        {"name": "Tokyo Shinjuku", "url": "DjdUEyjx8GM", "type": "youtube"},
    ],
    "europe": [
        {"name": "London Abbey Road", "url": "M3EYAY2MftI", "type": "youtube"},
        {"name": "Paris Sacre Coeur", "url": "wo0wNhAy4NE", "type": "youtube"},
        {"name": "Berlin Alexanderplatz", "url": "IRqboacDNFg", "type": "youtube"},
    ],
}


def _search_youtube(location: str, max_results: int = 8) -> list[dict[str, Any]]:
    """Search YouTube for live webcams. Returns [{name, url(video_id), type}]."""
    global _last_search_success, _throttle_detected_at

    loc_lower = location.lower().strip()

    def _get_fallback() -> list[dict[str, Any]]:
        fb = _FALLBACK_CAMERAS.get(loc_lower, [])
        if fb:
            print(f"  [Cam] Using fallback cameras for {location}", flush=True)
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
                        out.append({"name": title[:50], "url": vid, "type": "youtube"})
            except Exception as exc:
                msg = str(exc).lower()
                print(f"  [Cam] Search query failed: {exc}", flush=True)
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
            print(f"  [Cam] YouTube search failed: {exc}", flush=True)
            msg = str(exc).lower()
            if any(s in msg for s in _THROTTLE_PHRASES):
                throttled_error_seen = True

    if found:
        _last_search_success = time.time()
        _throttle_detected_at = None
        return found

    if throttled_error_seen:
        _throttle_detected_at = time.time()
        print(f"  [Cam] Throttle detected — search paused for 60 minutes.", flush=True)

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
                print(f"  [Cam] Stream extract failed for {video_id}: {exc2}", flush=True)
                return None
        print(f"  [Cam] Stream extract failed for {video_id}: {exc}", flush=True)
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

    def _cascade_search(self, location: str) -> tuple[list[dict[str, Any]], list[str]]:
        """Search with cascading geographic fallback.
        Returns: (cameras, list_of_locations_tried)"""
        tried: list[str] = []
        all_cams: list[dict[str, Any]] = []
        seen_urls: set[str] = set()
        current = location.lower().strip()

        while current:
            if current in tried:
                break
            tried.append(current)
            print(f"  [Cam] Searching: {current.title()}", flush=True)
            cams = _search_youtube(current.title(), max_results=8)
            for c in cams:
                if c["url"] not in seen_urls:
                    seen_urls.add(c["url"])
                    all_cams.append(c)
            if len(all_cams) >= 4:
                break
            # Go up one level
            current = _GEO_PARENT.get(current)

        return all_cams, tried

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

        results, tried = self._cascade_search(search_loc)
        info = {
            "requested": location,
            "search_location": search_loc,
            "tried": tried,
            "count": len(results),
            "fallback_from": None,
            "shown": 0,
            "ambiguous": False,
        }
        if tried and tried[0].lower() != search_loc.lower().strip():
            info["fallback_from"] = tried[0] if len(tried) > 1 else None
        elif len(tried) > 1:
            info["fallback_from"] = tried[0]

        info["throttled"] = is_search_throttled()

        self._ensure_thread()
        self._cmd_q.put({"action": "dashboard", "cameras": results})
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
                    for s in slots:
                        s.close()
                    slots = []
                    # Randomly pick up to 4
                    if len(cams) > 4:
                        random.shuffle(cams)
                        cams = cams[:4]
                    for cam in cams:
                        label = _extract_location_from_title(cam.get("name", ""))
                        slots.append(_Slot(cam, _TILE_W, _TILE_H, label))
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

            # Build canvas
            canvas = np.zeros((_WIN_H, _WIN_W, 3), dtype=np.uint8)
            for i, slot in enumerate(slots[:4]):
                frame = slot.display()
                x = (i % 2) * _TILE_W
                y = (i // 2) * _TILE_H
                canvas[y:y+_TILE_H, x:x+_TILE_W] = frame
                # Location label (city/region name)
                cv2.putText(canvas, slot.label, (x + 10, y + 22), font, 0.55, (255, 255, 0), 2)
                # Stream name
                cv2.putText(canvas, slot.name, (x + 10, y + 44), font, 0.45, (0, 255, 170), 1)
                # X close button
                x2 = x + _TILE_W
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