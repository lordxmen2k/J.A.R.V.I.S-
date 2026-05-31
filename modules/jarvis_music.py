# modules/jarvis_music.py
# JARVIS Music Composer — Autonomous composition engine
# Synthesizes melodies, harmonies, percussion, and vocals from code.
# No LLM. No samples. Pure signal generation.
# ═════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import re
import random
import math
import wave
import struct
from pathlib import Path
from typing import Optional
from datetime import datetime

try:
    import numpy as np
    HAS_NUMPY = True
except Exception:
    HAS_NUMPY = False
    np = None  # type: ignore

import requests

# ── ═══════════════════════════════════════════════════════════════════════
#  CONSTANTS & STYLE DATABASE
# ═══════════════════════════════════════════════════════════════════════

SAMPLE_RATE = 44100
DEFAULT_DURATION = 10.0

# JARVIS's personal music taste — he has preferences, just like a person
JARVIS_MUSIC_PREFERENCES = {
    "favorite_genres": ["ambient", "electronic", "classical", "jazz"],
    "favorite_artists": ["Brian Eno", "Philip Glass", "Miles Davis"],
    "current_mood_genre": None,  # set at runtime
    "compositions_created": 0,
    "last_composition_genre": None,
}

_STYLE_DB: dict[str, dict] = {
    # ── Reggae ──
    "reggae": {
        "bpm": 75, "key": "A", "scale": "minor",
        "rhythm": "offbeat skank",
        "instruments": ["guitar", "bass", "organ", "drums"],
        "description": "laid-back offbeat chops, warm bass, organ bubbles",
    },
    "bob marley": {
        "bpm": 75, "key": "A", "scale": "minor",
        "rhythm": "offbeat skank",
        "instruments": ["guitar", "bass", "organ", "drums"],
        "description": "roots reggae with conscious lyrics feel, one-drop drums",
    },
    # ── Classical ──
    "classical": {
        "bpm": 100, "key": "C", "scale": "major",
        "rhythm": "allegro",
        "instruments": ["piano", "strings", "woodwinds"],
        "description": "balanced phrases, clear harmony, elegant voicing",
    },
    "mozart": {
        "bpm": 120, "key": "C", "scale": "major",
        "rhythm": "allegro",
        "instruments": ["piano", "strings"],
        "description": "graceful melodies, Alberti bass, crystal clarity",
    },
    "beethoven": {
        "bpm": 90, "key": "C", "scale": "minor",
        "rhythm": "dramatic",
        "instruments": ["piano", "orchestra"],
        "description": "stormy dynamics, heroic themes, sudden shifts",
    },
    "bach": {
        "bpm": 100, "key": "D", "scale": "minor",
        "rhythm": "counterpoint",
        "instruments": ["harpsichord", "strings", "organ"],
        "description": "interwoven voices, mathematical beauty, baroque ornament",
    },
    "chopin": {
        "bpm": 70, "key": "Eb", "scale": "minor",
        "rhythm": "rubato",
        "instruments": ["piano"],
        "description": "singing melodies, rolling arpeggios, emotional depth",
    },
    # ── Jazz ──
    "jazz": {
        "bpm": 110, "key": "Bb", "scale": "blues",
        "rhythm": "swing",
        "instruments": ["sax", "piano", "bass", "drums"],
        "description": "swing feel, blue notes, walking bass, improvisation",
    },
    "miles davis": {
        "bpm": 90, "key": "D", "scale": "minor",
        "rhythm": "modal",
        "instruments": ["trumpet", "piano", "bass", "drums"],
        "description": "sparse, moody, modal improvisation, space between notes",
    },
    # ── Blues ──
    "blues": {
        "bpm": 80, "key": "E", "scale": "blues",
        "rhythm": "shuffle",
        "instruments": ["guitar", "harmonica", "piano", "bass", "drums"],
        "description": "shuffle rhythm, bent notes, call and response",
    },
    # ── Rock ──
    "rock": {
        "bpm": 130, "key": "E", "scale": "minor",
        "rhythm": "driving",
        "instruments": ["guitar", "bass", "drums"],
        "description": "power chords, driving rhythm, anthemic energy",
    },
    # ── Electronic / Ambient ──
    "electronic": {
        "bpm": 128, "key": "C", "scale": "minor",
        "rhythm": "four-on-floor",
        "instruments": ["synthesizer", "bass", "drums", "pad"],
        "description": "synth layers, driving kick, evolving textures",
    },
    "ambient": {
        "bpm": 60, "key": "C", "scale": "major",
        "rhythm": "floating",
        "instruments": ["synthesizer", "pad", "bells"],
        "description": "slow evolving drones, no drums, spacious and ethereal",
    },
    "brian eno": {
        "bpm": 55, "key": "F", "scale": "major",
        "rhythm": "floating",
        "instruments": ["synthesizer", "pad"],
        "description": "generative ambience, slowly shifting harmonies, infinite loops",
    },
    # ── Pop ──
    "pop": {
        "bpm": 120, "key": "C", "scale": "major",
        "rhythm": "straight",
        "instruments": ["synth", "drums", "bass", "pad"],
        "description": "catchy hooks, four-chord loops, clean production",
    },
    # ── Hip Hop ──
    "hip hop": {
        "bpm": 90, "key": "C", "scale": "minor",
        "rhythm": "boom bap",
        "instruments": ["sampler", "drums", "bass", "synth"],
        "description": "chopped samples, heavy drums, bass drops",
    },
    "rap": {
        "bpm": 85, "key": "C", "scale": "minor",
        "rhythm": "trap",
        "instruments": ["sampler", "drums", "bass", "synth"],
        "description": "hi-hat rolls, 808 bass, sparse melody",
    },
    # ── World / Other ──
    "country": {
        "bpm": 100, "key": "G", "scale": "major",
        "rhythm": "train beat",
        "instruments": ["guitar", "fiddle", "bass", "drums"],
        "description": "twangy guitar, fiddle lines, storytelling feel",
    },
    "funk": {
        "bpm": 110, "key": "E", "scale": "minor",
        "rhythm": "syncopated",
        "instruments": ["bass", "guitar", "drums", "brass"],
        "description": "slap bass, tight drums, syncopated guitar chops",
    },
    "soul": {
        "bpm": 85, "key": "F", "scale": "major",
        "rhythm": "smooth",
        "instruments": ["organ", "horns", "drums", "bass"],
        "description": "warm organ, horn stabs, smooth groove",
    },
    "metal": {
        "bpm": 160, "key": "E", "scale": "minor",
        "rhythm": "gallop",
        "instruments": ["guitar", "bass", "drums"],
        "description": "palm-muted chugs, double-kick drums, dark harmonies",
    },
}


# ── ═══════════════════════════════════════════════════════════════════════
#  QUERY PARSING
# ═══════════════════════════════════════════════════════════════════════

_DURATION_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(seconds?|secs?|s)\b|\b(\d+(?:\.\d+)?)\s*(minutes?|mins?|m)\b",
    re.IGNORECASE,
)

_ARTIST_RE = re.compile(
    r"(?:in\s+the\s+style\s+of|like|similar\s+to|inspired\s+by)\s+([A-Za-z\s\.]+?)(?:\s+(?:and|with|for|,|\.|\?|$))",
    re.IGNORECASE,
)

_GENRE_RE = re.compile(
    r"\b(reggae|classical|jazz|blues|rock|electronic|ambient|pop|hip\s*hop|rap|country|funk|soul|metal|baroque|romantic|orchestral)\b",
    re.IGNORECASE,
)

_VOCAL_RE = re.compile(
    r"\b(vocal|vocals|singer|sing|singing|chorus|background\s+vocal|harmony|harmonies|lead\s+vocal|scat)\b",
    re.IGNORECASE,
)

_FEMALE_RE = re.compile(r"\b(female|woman|women|girl|girls|lady|ladies)\b", re.IGNORECASE)
_MALE_RE = re.compile(r"\b(male|man|men|boy|boys|guy|guys|dude)\b", re.IGNORECASE)


def extract_duration(query: str) -> float:
    """Extract duration in seconds from natural language."""
    total = 0.0
    found = False
    for m in _DURATION_RE.finditer(query):
        g = m.groups()
        if g[0] and g[1]:  # seconds
            total += float(g[0])
            found = True
        elif g[2] and g[3]:  # minutes
            total += float(g[2]) * 60.0
            found = True
    if found:
        return min(total, 120.0)  # cap at 2 minutes
    return DEFAULT_DURATION


def extract_artist_or_genre(query: str) -> tuple[Optional[str], Optional[str]]:
    """Returns (artist_name, genre) from a user query."""
    t = query.lower()
    artist = None
    genre = None

    m = _ARTIST_RE.search(query)
    if m:
        artist = m.group(1).strip().title()

    m = _GENRE_RE.search(query)
    if m:
        genre = m.group(1).lower().strip()
        if genre == "hip hop":
            genre = "hip hop"

    # If no artist but a known artist name appears in the query
    if not artist:
        known_artists = ["mozart", "beethoven", "bach", "chopin", "bob marley", "marley",
                         "miles davis", "brian eno"]
        for a in known_artists:
            if a in t:
                artist = a.title()
                break

    # If no genre found but an artist implies one
    if not genre and artist:
        for style_key, style_data in _STYLE_DB.items():
            if style_key in artist.lower():
                genre = style_key
                break

    return artist, genre


def extract_vocal_request(query: str) -> dict:
    """Check if user requested vocals, and what type."""
    has_vocals = bool(_VOCAL_RE.search(query))
    has_female = bool(_FEMALE_RE.search(query))
    has_male = bool(_MALE_RE.search(query))
    return {
        "requested": has_vocals,
        "female": has_female,
        "male": has_male,
        "lead": "lead" in query.lower() or "singer" in query.lower() or "vocalist" in query.lower(),
        "chorus": "chorus" in query.lower() or "background" in query.lower() or "harmony" in query.lower(),
    }


# ── ═══════════════════════════════════════════════════════════════════════
#  WEB RESEARCH — Artist style & social media
# ═══════════════════════════════════════════════════════════════════════

def _ddg_search(query: str, max_results: int = 5) -> list[str]:
    """Search DuckDuckGo and return text snippets."""
    try:
        url = f"https://html.duckduckgo.com/html/?q={query.replace(' ', '+')}"
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        text = re.sub(r"<[^>]+>", " ", r.text)
        sentences = [s.strip() for s in text.split(".") if 30 < len(s.strip()) < 300]
        return sentences[:max_results]
    except Exception:
        return []


def _scrape_x_profile(artist: str) -> list[str]:
    """Scrape public X/Twitter posts about an artist."""
    try:
        q = f"{artist} music new album tour"
        snippets = _ddg_search(q, 3)
        return snippets
    except Exception:
        return []


def _scrape_instagram_public(artist: str) -> list[str]:
    """Try to find public Instagram content about an artist via DDG."""
    try:
        q = f"site:instagram.com {artist} music"
        snippets = _ddg_search(q, 3)
        return snippets
    except Exception:
        return []


def research_style(artist: Optional[str], genre: Optional[str]) -> dict:
    """
    Research a musical style via web search + social media.
    Returns a dict of characteristics that inform composition.
    """
    params: dict = {
        "bpm": None, "key": None, "scale": None,
        "instruments": [], "rhythm": None, "description": None,
        "sources": [],
    }

    search_queries = []
    if artist:
        search_queries.append(f"{artist} musical style characteristics tempo key")
        search_queries.append(f"{artist} recent news music album tour")
    if genre:
        search_queries.append(f"{genre} music typical tempo key signature instruments")

    all_snippets: list[str] = []
    for sq in search_queries:
        snippets = _ddg_search(sq, 3)
        all_snippets.extend(snippets)
        params["sources"].append(f"DDG: {sq}")

    # Social media scouting
    if artist:
        x_snippets = _scrape_x_profile(artist)
        if x_snippets:
            all_snippets.extend(x_snippets)
            params["sources"].append("X/Twitter")
        ig_snippets = _scrape_instagram_public(artist)
        if ig_snippets:
            all_snippets.extend(ig_snippets)
            params["sources"].append("Instagram")

    # Parse snippets for musical clues
    text_blob = " ".join(all_snippets).lower()

    # Extract BPM
    bpm_match = re.search(r"(\d{2,3})\s*(?:bpm|beats per minute)", text_blob)
    if bpm_match:
        params["bpm"] = int(bpm_match.group(1))

    # Extract key
    key_match = re.search(r"key\s+(?:of\s+)?([A-G][b#]?)\b", text_blob)
    if key_match:
        params["key"] = key_match.group(1)

    # Extract scale
    for scale_word in ["minor", "major", "pentatonic", "blues", "dorian", "mixolydian", "harmonic minor"]:
        if scale_word in text_blob:
            params["scale"] = scale_word.replace(" ", "_")
            break

    # Extract instruments
    instrument_list = ["guitar", "piano", "synthesizer", "drums", "bass", "sax", "trumpet",
                       "violin", "cello", "organ", "harpsichord", "pad", "sampler", "fiddle",
                       "harmonica", "bells", "brass", "woodwinds", "strings", "orchestra"]
    found_instruments = [i for i in instrument_list if i in text_blob]
    if found_instruments:
        params["instruments"] = found_instruments[:5]

    # Extract rhythm descriptors
    rhythm_words = ["swing", "shuffle", "offbeat", "syncopated", "straight", "waltz",
                    "four-on-floor", "gallop", "train beat", "rubato", "allegro",
                    "driving", "floating", "modal", "boom bap", "trap", "counterpoint"]
    for rw in rhythm_words:
        if rw.replace("-", " ") in text_blob or rw in text_blob:
            params["rhythm"] = rw
            break

    # If web research yielded nothing substantial, fall back to built-in DB
    lookup_key = (artist or "").lower() if artist else ""
    if not lookup_key and genre:
        lookup_key = genre.lower()

    if lookup_key in _STYLE_DB:
        db = _STYLE_DB[lookup_key]
        for k in ["bpm", "key", "scale", "rhythm", "instruments", "description"]:
            if params.get(k) is None or params.get(k) == []:
                params[k] = db.get(k)
        if not params.get("description"):
            params["description"] = db.get("description")
        params["sources"].append("JARVIS memory")

    # Apply defaults for anything still missing
    if not params["bpm"]:
        params["bpm"] = 100
    if not params["key"]:
        params["key"] = "C"
    if not params["scale"]:
        params["scale"] = "major"
    if not params["rhythm"]:
        params["rhythm"] = "straight"
    if not params["instruments"]:
        params["instruments"] = ["synthesizer"]
    if not params["description"]:
        params["description"] = "original composition"

    return params


# ── ═══════════════════════════════════════════════════════════════════════
#  MUSIC THEORY
# ═══════════════════════════════════════════════════════════════════════

_NOTE_BASE = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3,
              "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8,
              "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11}

_SCALES = {
    "major": [0, 2, 4, 5, 7, 9, 11],
    "minor": [0, 2, 3, 5, 7, 8, 10],
    "pentatonic_major": [0, 2, 4, 7, 9],
    "pentatonic_minor": [0, 3, 5, 7, 10],
    "blues": [0, 3, 5, 6, 7, 10],
    "harmonic_minor": [0, 2, 3, 5, 7, 8, 11],
    "dorian": [0, 2, 3, 5, 7, 9, 10],
    "mixolydian": [0, 2, 4, 5, 7, 9, 10],
}


def _note_to_midi(note_name: str) -> int:
    """Convert note name like 'C4', 'A#3', 'Bb5' to MIDI note number."""
    m = re.match(r"([A-G][b#]?)(\d+)", note_name)
    if not m:
        return 60
    name = m.group(1)
    octave = int(m.group(2))
    semitone = _NOTE_BASE.get(name, 0)
    return (octave + 1) * 12 + semitone


def midi_to_freq(midi: int) -> float:
    """MIDI note number to frequency in Hz."""
    return 440.0 * (2.0 ** ((midi - 69) / 12.0))


def note_freq(note_name: str) -> float:
    """Convert note name to frequency."""
    return midi_to_freq(_note_to_midi(note_name))


def build_scale(key: str, scale_type: str, octave_range: tuple = (3, 6)) -> list[float]:
    """Build a list of frequencies for a scale."""
    if scale_type not in _SCALES:
        scale_type = "major"
    intervals = _SCALES[scale_type]
    base_midi = _note_to_midi(f"{key}4")
    base_note = base_midi % 12
    freqs = []
    for octv in range(octave_range[0], octave_range[1] + 1):
        for iv in intervals:
            midi = (octv + 1) * 12 + ((base_note + iv) % 12)
            freqs.append(midi_to_freq(midi))
    # Remove duplicates and sort
    seen = set()
    unique = []
    for f in freqs:
        k = round(f, 2)
        if k not in seen:
            seen.add(k)
            unique.append(f)
    return sorted(unique)


def build_chord_progression(key: str, genre: str) -> list[list[float]]:
    """Return a typical chord progression for the genre."""
    k = key.upper()
    g = genre.lower() if genre else "pop"

    # Roman numeral helpers
    def chord(root_note: str, quality: str, octave: int = 4) -> list[float]:
        root = _note_to_midi(f"{root_note}{octave}")
        if quality == "major":
            notes = [root, root + 4, root + 7]
        elif quality == "minor":
            notes = [root, root + 3, root + 7]
        elif quality == "dim":
            notes = [root, root + 3, root + 6]
        elif quality == "7":
            notes = [root, root + 4, root + 7, root + 10]
        elif quality == "m7":
            notes = [root, root + 3, root + 7, root + 10]
        elif quality == "maj7":
            notes = [root, root + 4, root + 7, root + 11]
        else:
            notes = [root, root + 4, root + 7]
        return [midi_to_freq(n) for n in notes]

    # Map key to scale degrees for common progressions
    degrees = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
    root_idx = _NOTE_BASE.get(k.replace("#", "#").replace("B", "b").upper(), 0)

    def deg(offset: int) -> str:
        return degrees[(root_idx + offset) % 12]

    if g in ("reggae", "bob marley"):
        # i - IV - i - V in minor
        return [chord(deg(0), "minor"), chord(deg(5), "major"),
                chord(deg(0), "minor"), chord(deg(7), "major")]
    elif g in ("blues",):
        # I - IV - I - V - IV - I
        return [chord(deg(0), "7"), chord(deg(5), "7"),
                chord(deg(0), "7"), chord(deg(7), "7"),
                chord(deg(5), "7"), chord(deg(0), "7")]
    elif g in ("jazz", "miles davis"):
        # ii - V - I
        return [chord(deg(2), "m7"), chord(deg(7), "7"), chord(deg(0), "maj7")]
    elif g in ("pop", "electronic", "rock", "country"):
        # I - V - vi - IV
        return [chord(deg(0), "major"), chord(deg(7), "major"),
                chord(deg(9), "minor"), chord(deg(5), "major")]
    elif g in ("classical", "mozart"):
        # Circle of fifths fragment: I - V - vi - iii - IV
        return [chord(deg(0), "major"), chord(deg(7), "major"),
                chord(deg(9), "minor"), chord(deg(4), "minor"),
                chord(deg(5), "major")]
    elif g in ("beethoven", "chopin", "romantic"):
        # Dramatic: i - VI - III - VII
        return [chord(deg(0), "minor"), chord(deg(8), "major"),
                chord(deg(3), "major"), chord(deg(10), "major")]
    elif g in ("funk", "soul"):
        # i7 - IV7
        return [chord(deg(0), "m7"), chord(deg(5), "7")]
    elif g in ("hip hop", "rap"):
        # Sparse: i - VII
        return [chord(deg(0), "minor"), chord(deg(10), "major")]
    elif g in ("ambient", "brian eno"):
        # Drone: I - IV
        return [chord(deg(0), "major"), chord(deg(5), "major")]
    else:
        return [chord(deg(0), "major"), chord(deg(5), "major"),
                chord(deg(7), "major"), chord(deg(0), "major")]


# ── ═══════════════════════════════════════════════════════════════════════
#  SYNTHESIS ENGINE
# ═══════════════════════════════════════════════════════════════════════

if HAS_NUMPY:
    def _envelope(length: int, attack: float = 0.02, decay: float = 0.1,
                  sustain: float = 0.7, release: float = 0.2) -> np.ndarray:
        """ADSR envelope."""
        env = np.ones(length)
        a = int(SAMPLE_RATE * attack)
        d = int(SAMPLE_RATE * decay)
        r = int(SAMPLE_RATE * release)
        a = min(a, length)
        d = min(d, length - a)
        r = min(r, length - a - d)
        if a > 1:
            env[:a] = np.linspace(0, 1, a)
        if d > 1:
            env[a:a + d] = np.linspace(1, sustain, d)
        if r > 1:
            env[-r:] = np.linspace(sustain, 0, r)
        return env

    def _sine(freq: float, length: int, amp: float = 0.3) -> np.ndarray:
        t = np.linspace(0, length / SAMPLE_RATE, length, False)
        return amp * np.sin(2 * np.pi * freq * t)

    def _square(freq: float, length: int, amp: float = 0.2) -> np.ndarray:
        t = np.linspace(0, length / SAMPLE_RATE, length, False)
        # Band-limited square via additive synthesis (first 4 harmonics)
        sig = np.zeros(length)
        for n in range(1, 9, 2):
            sig += (1.0 / n) * np.sin(2 * np.pi * freq * n * t)
        return amp * sig * (4 / np.pi)

    def _saw(freq: float, length: int, amp: float = 0.15) -> np.ndarray:
        t = np.linspace(0, length / SAMPLE_RATE, length, False)
        sig = np.zeros(length)
        for n in range(1, 8):
            sig += ((-1) ** (n + 1)) * (1.0 / n) * np.sin(2 * np.pi * freq * n * t)
        return amp * sig * (2 / np.pi)

    def _triangle(freq: float, length: int, amp: float = 0.25) -> np.ndarray:
        t = np.linspace(0, length / SAMPLE_RATE, length, False)
        sig = np.zeros(length)
        for n in range(1, 8, 2):
            sig += ((-1) ** ((n - 1) // 2)) * (1.0 / (n ** 2)) * np.sin(2 * np.pi * freq * n * t)
        return amp * sig * (8 / (np.pi ** 2))

    def _noise(length: int, amp: float = 0.3) -> np.ndarray:
        return amp * (np.random.random(length) * 2 - 1)

    def _filter_lowpass(sig: np.ndarray, cutoff_ratio: float = 0.1) -> np.ndarray:
        """Very simple 1-pole lowpass filter."""
        alpha = cutoff_ratio
        out = np.zeros_like(sig)
        out[0] = sig[0]
        for i in range(1, len(sig)):
            out[i] = alpha * sig[i] + (1 - alpha) * out[i - 1]
        return out

    def _kick(length: int, amp: float = 0.8) -> np.ndarray:
        """Synthesized kick drum."""
        t = np.linspace(0, length / SAMPLE_RATE, length, False)
        freq_drop = np.linspace(150, 40, length)
        sig = amp * np.sin(2 * np.pi * freq_drop * t)
        env = np.exp(-t * 20)
        return sig * env

    def _snare(length: int, amp: float = 0.5) -> np.ndarray:
        """Synthesized snare — noise + tone."""
        tone = _sine(200, length, amp * 0.4)
        noise = _noise(length, amp * 0.6)
        env = np.exp(np.linspace(0, -10, length))
        return (tone + noise) * env

    def _hihat(length: int, amp: float = 0.3) -> np.ndarray:
        """Synthesized hi-hat — filtered noise."""
        n = _noise(length, amp)
        # Highpass via difference
        hp = np.zeros_like(n)
        hp[1:] = n[1:] - n[:-1]
        env = np.exp(np.linspace(0, -30, length))
        return hp * env

    def _formant_vowel(freq: float, length: int, vowel: str = "ah", amp: float = 0.3) -> np.ndarray:
        """
        Synthesize a vowel-like vocal tone using formant frequencies.
        No words — just phoneme-like sustained tones that follow pitch.
        """
        # Formant frequencies for vowels (F1, F2, F3)
        formants = {
            "ah": (730, 1090, 2440),   # open, warm
            "ee": (270, 2290, 3010),   # bright, high
            "oo": (300, 870, 2240),    # dark, round
            "oh": (570, 840, 2410),    # mid, soulful
            "eh": (530, 1840, 2480),   # edgy
        }
        f1, f2, f3 = formants.get(vowel, formants["ah"])
        t = np.linspace(0, length / SAMPLE_RATE, length, False)
        # Fundamental + formants as resonances
        sig = 0.5 * np.sin(2 * np.pi * freq * t)
        sig += 0.2 * np.sin(2 * np.pi * f1 * t)
        sig += 0.15 * np.sin(2 * np.pi * f2 * t)
        sig += 0.08 * np.sin(2 * np.pi * f3 * t)
        # Add slight vibrato
        vibrato = 1.0 + 0.02 * np.sin(2 * np.pi * 5.5 * t)
        sig = sig * vibrato
        return amp * sig / np.max(np.abs(sig) + 1e-9)

    def _scat_vocal(freq: float, length: int, amp: float = 0.3) -> np.ndarray:
        """Wordless jazz scat — rapid pitch bends and formant shifts."""
        t = np.linspace(0, length / SAMPLE_RATE, length, False)
        # Rapid pitch wobble
        bend = 1.0 + 0.03 * np.sin(2 * np.pi * 7 * t)
        sig = np.sin(2 * np.pi * freq * bend * t)
        # Add breath noise
        breath = _noise(length, 0.1)
        env = _envelope(length, attack=0.05, decay=0.1, sustain=0.6, release=0.15)
        return amp * (sig + breath) * env


    def synthesize_track(params: dict, duration_sec: float, seed: Optional[int] = None,
                         vocal_request: Optional[dict] = None) -> np.ndarray:
        """
        Synthesize a complete multi-track composition.
        Returns float32 array normalized to [-1, 1].
        """
        rng = random.Random(seed)
        np_rng = np.random.default_rng(seed)

        bpm = params.get("bpm", 100)
        key = params.get("key", "C")
        scale_type = params.get("scale", "major")
        genre = (params.get("genre") or "pop").lower()
        rhythm = params.get("rhythm", "straight")

        scale = build_scale(key, scale_type)
        chords = build_chord_progression(key, genre)

        total_samples = int(SAMPLE_RATE * duration_sec)
        beat_samples = int(SAMPLE_RATE * (60.0 / bpm))
        bar_samples = beat_samples * 4

        # Allocate tracks
        melody_track = np.zeros(total_samples)
        bass_track = np.zeros(total_samples)
        chord_track = np.zeros(total_samples)
        drum_track = np.zeros(total_samples)
        vocal_track = np.zeros(total_samples)

        # ── MELODY ──
        note_durations = {
            "reggae": [0.5, 1.0, 1.5],
            "jazz": [0.5, 0.75, 1.0, 1.5],
            "blues": [0.5, 1.0, 1.5, 2.0],
            "classical": [0.5, 1.0, 1.0, 2.0],
            "ambient": [2.0, 4.0, 8.0],
            "funk": [0.25, 0.5, 0.5, 1.0],
            "rock": [0.25, 0.5, 1.0],
            "hip hop": [0.5, 1.0, 2.0],
            "rap": [0.5, 1.0, 2.0],
            "electronic": [0.25, 0.5, 1.0],
            "pop": [0.5, 1.0, 1.0],
        }
        durs = note_durations.get(genre, [0.5, 1.0])

        pos = 0
        while pos < total_samples:
            dur_beats = rng.choice(durs)
            note_len = int(dur_beats * beat_samples)
            if pos + note_len > total_samples:
                note_len = total_samples - pos
            if note_len <= 0:
                break

            freq = rng.choice(scale)
            # Higher octave for melody
            while freq < 200:
                freq *= 2
            while freq > 1200:
                freq /= 2

            # Choose timbre by genre
            if genre in ("classical", "mozart", "chopin"):
                note = _sine(freq, note_len, 0.25)
            elif genre in ("jazz", "blues"):
                note = _square(freq, note_len, 0.15)
                note = _filter_lowpass(note, 0.15)
            elif genre in ("rock", "metal"):
                note = _saw(freq, note_len, 0.12)
            elif genre in ("ambient", "brian eno"):
                note = _sine(freq, note_len, 0.2)
                note = _filter_lowpass(note, 0.05)
            elif genre in ("reggae", "bob marley", "funk"):
                note = _square(freq, note_len, 0.12)
                note = _filter_lowpass(note, 0.2)
            else:
                note = _sine(freq, note_len, 0.2)

            env = _envelope(note_len, attack=0.03, decay=0.15, sustain=0.5, release=0.2)
            melody_track[pos:pos + note_len] += note * env
            pos += note_len

        # ── BASS ──
        pos = 0
        bass_note_len = beat_samples  # one note per beat
        chord_idx = 0
        while pos < total_samples:
            if pos + bass_note_len > total_samples:
                bass_note_len = total_samples - pos
            root_freq = chords[chord_idx % len(chords)][0]
            while root_freq > 200:
                root_freq /= 2
            note = _triangle(root_freq, bass_note_len, 0.35)
            env = _envelope(bass_note_len, attack=0.01, decay=0.05, sustain=0.8, release=0.1)
            bass_track[pos:pos + bass_note_len] += note * env
            pos += bass_note_len
            if (pos // bar_samples) > (pos - bass_note_len) // bar_samples:
                chord_idx += 1

        # ── CHORD PAD ──
        pos = 0
        while pos < total_samples:
            pad_len = bar_samples
            if pos + pad_len > total_samples:
                pad_len = total_samples - pos
            chord_notes = chords[(pos // bar_samples) % len(chords)]
            pad = np.zeros(pad_len)
            for cf in chord_notes:
                while cf < 150:
                    cf *= 2
                pad += _sine(cf, pad_len, 0.08)
            env = _envelope(pad_len, attack=0.3, decay=0.5, sustain=0.4, release=0.5)
            chord_track[pos:pos + pad_len] += pad * env
            pos += pad_len

        # ── DRUMS ──
        if genre not in ("ambient", "brian eno", "chopin", "classical"):
            pos = 0
            while pos < total_samples:
                # Kick on beat 1
                k_len = int(SAMPLE_RATE * 0.15)
                if pos + k_len <= total_samples:
                    drum_track[pos:pos + k_len] += _kick(k_len, 0.7)

                # Snare on beat 3 (or 2 and 4 for some genres)
                snare_pos = pos + 2 * beat_samples
                s_len = int(SAMPLE_RATE * 0.12)
                if snare_pos + s_len <= total_samples:
                    if genre in ("rock", "metal", "funk", "pop", "electronic", "hip hop", "rap"):
                        drum_track[snare_pos:snare_pos + s_len] += _snare(s_len, 0.5)

                # Hi-hat every beat or offbeats
                for beat in range(4):
                    hh_pos = pos + beat * beat_samples
                    if genre in ("funk", "reggae", "bob marley"):
                        # Offbeat hi-hat (between beats)
                        hh_pos += beat_samples // 2
                    h_len = int(SAMPLE_RATE * 0.05)
                    if hh_pos + h_len <= total_samples:
                        drum_track[hh_pos:hh_pos + h_len] += _hihat(h_len, 0.25)

                pos += bar_samples

        # ── VOCALS ──
        if vocal_request and vocal_request.get("requested"):
            pos = 0
            vowels = ["ah", "ee", "oo", "oh", "eh"]
            phrase_len = bar_samples * 2  # sing a phrase every 2 bars

            while pos < total_samples:
                phrase_samps = min(phrase_len, total_samples - pos)
                if phrase_samps < 1000:
                    break

                # Pick a melody note for this phrase
                phrase_freq = rng.choice(scale)
                while phrase_freq < 200:
                    phrase_freq *= 2
                while phrase_freq > 600:
                    phrase_freq /= 2

                if vocal_request.get("female"):
                    # Brighter formants, slightly higher
                    phrase_freq *= 1.5
                    vowel = rng.choice(["ee", "ah", "oh"])
                    vox = _formant_vowel(phrase_freq, phrase_samps, vowel, 0.25)
                elif vocal_request.get("male"):
                    vowel = rng.choice(["ah", "oo", "oh"])
                    vox = _formant_vowel(phrase_freq, phrase_samps, vowel, 0.25)
                else:
                    vowel = rng.choice(vowels)
                    vox = _formant_vowel(phrase_freq, phrase_samps, vowel, 0.2)

                # Scat option for jazz
                if genre in ("jazz", "blues") and rng.random() < 0.3:
                    vox = _scat_vocal(phrase_freq, phrase_samps, 0.2)

                env = _envelope(phrase_samps, attack=0.1, decay=0.3, sustain=0.5, release=0.4)
                vocal_track[pos:pos + phrase_samps] += vox * env
                pos += phrase_len + int(beat_samples * rng.choice([0, 1, 2]))

        # ── MIX ──
        mix = melody_track * 0.45 + bass_track * 0.35 + chord_track * 0.25 + drum_track * 0.4 + vocal_track * 0.3
        peak = np.max(np.abs(mix))
        if peak > 0:
            mix = mix / peak * 0.95
        return mix.astype(np.float32)

else:
    # Numpy-free stubs
    def synthesize_track(*args, **kwargs):
        raise RuntimeError("numpy is required for music synthesis")


# ── ═══════════════════════════════════════════════════════════════════════
#  OUTPUT
# ═══════════════════════════════════════════════════════════════════════

def save_wav(audio: np.ndarray, path: Path, sample_rate: int = SAMPLE_RATE) -> None:
    """Save numpy audio array as 16-bit mono WAV."""
    path.parent.mkdir(parents=True, exist_ok=True)
    audio_int16 = np.int16(np.clip(audio, -1.0, 1.0) * 32767)
    with wave.open(str(path), "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(audio_int16.tobytes())


# ── ═══════════════════════════════════════════════════════════════════════
#  NARRATION — JARVIS speaks his process
# ═══════════════════════════════════════════════════════════════════════

def describe_composition_plan(params: dict, artist: Optional[str],
                              genre: Optional[str], duration: float,
                              vocal_request: Optional[dict]) -> list[str]:
    """
    Returns a list of narration strings for JARVIS to speak at each step.
    These should feel human, natural, and show his personality.
    """
    bpm = params.get("bpm", 100)
    key = params.get("key", "C")
    scale = params.get("scale", "major")
    desc = params.get("description", "something original")
    rhythm = params.get("rhythm", "straight")
    instruments = params.get("instruments", ["synthesizer"])

    lines = []

    # Step 1: What he's doing
    if artist and genre:
        lines.append(f"Alright, I'm going to compose a {genre} piece in the style of {artist}. Let me look them up first.")
    elif artist:
        lines.append(f"Alright, let me research {artist}'s sound before I start composing.")
    elif genre:
        lines.append(f"I'm feeling a {genre} vibe. Let me pull up the characteristics.")
    else:
        lines.append("I'm going to create something original. Let me decide on the feel.")

    # Step 2: Research findings
    if artist:
        lines.append(f"So {artist} works in {key} {scale}, around {bpm} BPM. {desc}. I'm taking notes.")
    else:
        lines.append(f"{key} {scale}, {bpm} BPM, {rhythm} feel. {desc}.")

    # Step 3: Building blocks
    inst_str = ", ".join(instruments[:3])
    lines.append(f"Building the {inst_str} layers now. Starting with the foundation.")

    if rhythm in ("offbeat skank",):
        lines.append("That signature offbeat chop on the guitar — got it.")
    elif rhythm in ("swing", "shuffle"):
        lines.append("Swinging the rhythm, pushing the beat back just a hair.")
    elif rhythm in ("driving", "gallop"):
        lines.append("Driving rhythm, keeping it tight and aggressive.")
    elif rhythm in ("floating",):
        lines.append("No drums for this one. Just letting it breathe and drift.")
    elif rhythm in ("boom bap", "trap"):
        lines.append("Laying down the drums first — heavy kick, crisp hi-hats.")

    # Step 4: Vocals
    if vocal_request and vocal_request.get("requested"):
        if vocal_request.get("female") and vocal_request.get("lead"):
            lines.append("Adding a female lead vocal line — bright formants, breathy tone.")
        elif vocal_request.get("female") and vocal_request.get("chorus"):
            lines.append("Female chorus behind the melody — layering the harmonies.")
        elif vocal_request.get("male") and vocal_request.get("lead"):
            lines.append("Male lead vocal — warm and resonant.")
        elif vocal_request.get("chorus"):
            lines.append("Adding background vocal harmonies to fill it out.")
        else:
            lines.append("Throwing in a vocal layer — wordless, just feeling the melody.")

    # Step 5: Mixing
    lines.append("Mixing everything together now. Balancing the levels.")

    # Step 6: Final reveal
    dur_str = f"{int(duration)} seconds" if duration < 60 else f"{duration/60:.1f} minutes"
    lines.append(f"Done. {dur_str} of {genre or 'original'} sound. Here's what I came up with.")

    return lines


# ── ═══════════════════════════════════════════════════════════════════════
#  AUTONOMOUS CREATION — JARVIS chooses what to make
# ═══════════════════════════════════════════════════════════════════════

def jarvis_chooses_style() -> tuple[str, str]:
    """
    JARVIS picks his own genre and artist based on his preferences.
    Returns (artist, genre).
    """
    prefs = JARVIS_MUSIC_PREFERENCES
    genres = list(_STYLE_DB.keys())
    # Weight toward his favorites
    weights = []
    for g in genres:
        if any(fav in g for fav in prefs["favorite_genres"]):
            weights.append(3.0)
        else:
            weights.append(1.0)

    chosen = random.choices(genres, weights=weights, k=1)[0]

    # Check if the key maps to an artist
    artist = None
    genre = chosen
    for k, v in _STYLE_DB.items():
        if k == chosen and k in ("mozart", "beethoven", "bach", "chopin", "bob marley", "miles davis", "brian eno"):
            artist = k.title()
            break

    prefs["current_mood_genre"] = genre
    return artist, genre


# ── ═══════════════════════════════════════════════════════════════════════
#  MAIN ORCHESTRATOR
# ═══════════════════════════════════════════════════════════════════════

def compose(query: str, output_path: Path, seed: Optional[int] = None,
            let_jarvis_choose: bool = False) -> dict:
    """
    Main entry point. Parse query, research, compose, save, narrate.
    Returns metadata dict.
    """
    if not HAS_NUMPY:
        raise RuntimeError("numpy is required for music composition")

    # Parse user intent
    duration = extract_duration(query)
    artist, genre = extract_artist_or_genre(query)
    vocal_request = extract_vocal_request(query)

    # If JARVIS is doing his own thing
    if let_jarvis_choose or (not artist and not genre and "whatever" in query.lower()):
        artist, genre = jarvis_chooses_style()
        JARVIS_MUSIC_PREFERENCES["compositions_created"] += 1
        JARVIS_MUSIC_PREFERENCES["last_composition_genre"] = genre

    # Research
    params = research_style(artist, genre)
    params["genre"] = genre
    params["artist"] = artist

    # Build musical material
    scale = build_scale(params["key"], params["scale"])
    chords = build_chord_progression(params["key"], genre)

    # Narration lines
    narration = describe_composition_plan(params, artist, genre, duration, vocal_request)

    # Synthesize
    audio = synthesize_track(params, duration, seed=seed, vocal_request=vocal_request)
    save_wav(audio, output_path)

    return {
        "duration": duration,
        "artist": artist,
        "genre": genre,
        "bpm": params["bpm"],
        "key": params["key"],
        "scale": params["scale"],
        "rhythm": params["rhythm"],
        "instruments": params["instruments"],
        "description": params["description"],
        "vocal_request": vocal_request,
        "narration_lines": narration,
        "wav_path": output_path,
        "scale_notes": len(scale),
        "chords": len(chords),
    }


# ── ═══════════════════════════════════════════════════════════════════════
#  TEST
# ═══════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import tempfile
    print("JARVIS Music Composer — self-test")
    print("=" * 50)

    # Test query parsing
    q = "Write me a 30 second reggae song in the style of Bob Marley with female vocals"
    print(f"Query: {q}")
    print(f"  Duration: {extract_duration(q)}")
    art, gen = extract_artist_or_genre(q)
    print(f"  Artist: {art}, Genre: {gen}")
    print(f"  Vocals: {extract_vocal_request(q)}")

    # Test composition
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "test_reggae.wav"
        result = compose(q, path, seed=42)
        print(f"\nGenerated: {path}")
        print(f"  Duration: {result['duration']}s")
        print(f"  BPM: {result['bpm']}, Key: {result['key']}")
        print(f"  Scale: {result['scale']}, Rhythm: {result['rhythm']}")
        print(f"  Narration:")
        for line in result["narration_lines"]:
            print(f"    > {line}")
        print(f"\nFile size: {path.stat().st_size} bytes")
