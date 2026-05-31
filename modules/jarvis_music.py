# modules/jarvis_music.py
# JARVIS Music Composer — Autonomous composition engine with LYRICS & VOCALS
# Synthesizes melodies, harmonies, percussion, and SINGING from code.
# No LLM. No samples. Pure signal generation.
# ═════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import re
import random
import math
import wave
import struct
from pathlib import Path
from typing import Optional, List, Tuple
from dataclasses import dataclass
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
    "current_mood_genre": None,
    "compositions_created": 0,
    "last_composition_genre": None,
}

_STYLE_DB: dict[str, dict] = {
    "reggae": {
        "bpm": 75, "key": "A", "scale": "minor",
        "rhythm": "offbeat skank",
        "instruments": ["guitar", "bass", "organ", "drums"],
        "description": "laid-back offbeat chops, warm bass, organ bubbles",
        "lyric_themes": ["freedom", "unity", "love", "struggle", "nature", "peace"],
        "rhyme_scheme": "AABB",
        "syllables_per_line": (8, 12),
    },
    "bob marley": {
        "bpm": 75, "key": "A", "scale": "minor",
        "rhythm": "offbeat skank",
        "instruments": ["guitar", "bass", "organ", "drums"],
        "description": "roots reggae with conscious lyrics feel, one-drop drums",
        "lyric_themes": ["freedom", "unity", "love", "struggle", "redemption", "one love"],
        "rhyme_scheme": "AABB",
        "syllables_per_line": (8, 12),
    },
    "classical": {
        "bpm": 100, "key": "C", "scale": "major",
        "rhythm": "allegro",
        "instruments": ["piano", "strings", "woodwinds"],
        "description": "balanced phrases, clear harmony, elegant voicing",
        "lyric_themes": ["beauty", "time", "dreams", "light", "stars", "eternity"],
        "rhyme_scheme": "ABAB",
        "syllables_per_line": (10, 14),
    },
    "mozart": {
        "bpm": 120, "key": "C", "scale": "major",
        "rhythm": "allegro",
        "instruments": ["piano", "strings"],
        "description": "graceful melodies, Alberti bass, crystal clarity",
        "lyric_themes": ["joy", "dance", "light", "play", "stars"],
        "rhyme_scheme": "ABAB",
        "syllables_per_line": (10, 14),
    },
    "beethoven": {
        "bpm": 90, "key": "C", "scale": "minor",
        "rhythm": "dramatic",
        "instruments": ["piano", "orchestra"],
        "description": "stormy dynamics, heroic themes, sudden shifts",
        "lyric_themes": ["fate", "struggle", "triumph", "darkness", "hero"],
        "rhyme_scheme": "ABAB",
        "syllables_per_line": (10, 14),
    },
    "bach": {
        "bpm": 100, "key": "D", "scale": "minor",
        "rhythm": "counterpoint",
        "instruments": ["harpsichord", "strings", "organ"],
        "description": "interwoven voices, mathematical beauty, baroque ornament",
        "lyric_themes": ["god", "light", "truth", "order", "eternity"],
        "rhyme_scheme": "AABB",
        "syllables_per_line": (8, 12),
    },
    "chopin": {
        "bpm": 70, "key": "Eb", "scale": "minor",
        "rhythm": "rubato",
        "instruments": ["piano"],
        "description": "singing melodies, rolling arpeggios, emotional depth",
        "lyric_themes": ["longing", "love", "loss", "moon", "rain", "tears"],
        "rhyme_scheme": "ABAB",
        "syllables_per_line": (10, 14),
    },
    "jazz": {
        "bpm": 110, "key": "Bb", "scale": "blues",
        "rhythm": "swing",
        "instruments": ["sax", "piano", "bass", "drums"],
        "description": "swing feel, blue notes, walking bass, improvisation",
        "lyric_themes": ["night", "city", "love", "blues", "moon", "smoke"],
        "rhyme_scheme": "AABA",
        "syllables_per_line": (8, 12),
    },
    "miles davis": {
        "bpm": 90, "key": "D", "scale": "minor",
        "rhythm": "modal",
        "instruments": ["trumpet", "piano", "bass", "drums"],
        "description": "sparse, moody, modal improvisation, space between notes",
        "lyric_themes": ["silence", "blue", "night", "space", "cool"],
        "rhyme_scheme": "AABA",
        "syllables_per_line": (6, 10),
    },
    "blues": {
        "bpm": 80, "key": "E", "scale": "blues",
        "rhythm": "shuffle",
        "instruments": ["guitar", "harmonica", "piano", "bass", "drums"],
        "description": "shuffle rhythm, bent notes, call and response",
        "lyric_themes": ["hard times", "train", " whiskey", "love gone", "morning"],
        "rhyme_scheme": "AAA",
        "syllables_per_line": (8, 11),
    },
    "rock": {
        "bpm": 130, "key": "E", "scale": "minor",
        "rhythm": "driving",
        "instruments": ["guitar", "bass", "drums"],
        "description": "power chords, driving rhythm, anthemic energy",
        "lyric_themes": ["rebel", "fire", "road", "freedom", "rise up"],
        "rhyme_scheme": "AABB",
        "syllables_per_line": (8, 12),
    },
    "electronic": {
        "bpm": 128, "key": "C", "scale": "minor",
        "rhythm": "four-on-floor",
        "instruments": ["synthesizer", "bass", "drums", "pad"],
        "description": "synth layers, driving kick, evolving textures",
        "lyric_themes": ["digital", "pulse", "neon", "future", "machine"],
        "rhyme_scheme": "ABAB",
        "syllables_per_line": (6, 10),
    },
    "ambient": {
        "bpm": 60, "key": "C", "scale": "major",
        "rhythm": "floating",
        "instruments": ["synthesizer", "pad", "bells"],
        "description": "slow evolving drones, no drums, spacious and ethereal",
        "lyric_themes": ["space", "drift", "light", "dream", "breathe"],
        "rhyme_scheme": "AAAA",
        "syllables_per_line": (6, 10),
    },
    "brian eno": {
        "bpm": 55, "key": "F", "scale": "major",
        "rhythm": "floating",
        "instruments": ["synthesizer", "pad"],
        "description": "generative ambience, slowly shifting harmonies, infinite loops",
        "lyric_themes": ["space", "time", "quiet", "float", "endless"],
        "rhyme_scheme": "AAAA",
        "syllables_per_line": (6, 10),
    },
    "pop": {
        "bpm": 120, "key": "C", "scale": "major",
        "rhythm": "straight",
        "instruments": ["synth", "drums", "bass", "pad"],
        "description": "catchy hooks, four-chord loops, clean production",
        "lyric_themes": ["love", "dance", "heart", "tonight", "forever"],
        "rhyme_scheme": "ABAB",
        "syllables_per_line": (8, 12),
    },
    "hip hop": {
        "bpm": 90, "key": "C", "scale": "minor",
        "rhythm": "boom bap",
        "instruments": ["sampler", "drums", "bass", "synth"],
        "description": "chopped samples, heavy drums, bass drops",
        "lyric_themes": ["hustle", "grind", "rise", "street", "crown"],
        "rhyme_scheme": "AABB",
        "syllables_per_line": (10, 16),
    },
    "rap": {
        "bpm": 85, "key": "C", "scale": "minor",
        "rhythm": "trap",
        "instruments": ["sampler", "drums", "bass", "synth"],
        "description": "hi-hat rolls, 808 bass, sparse melody",
        "lyric_themes": ["hustle", "grind", "rise", "street", "crown"],
        "rhyme_scheme": "AABB",
        "syllables_per_line": (12, 18),
    },
    "country": {
        "bpm": 100, "key": "G", "scale": "major",
        "rhythm": "train beat",
        "instruments": ["guitar", "fiddle", "bass", "drums"],
        "description": "twangy guitar, fiddle lines, storytelling feel",
        "lyric_themes": ["home", "road", "heart", "town", "truth"],
        "rhyme_scheme": "AABB",
        "syllables_per_line": (8, 12),
    },
    "funk": {
        "bpm": 110, "key": "E", "scale": "minor",
        "rhythm": "syncopated",
        "instruments": ["bass", "guitar", "drums", "brass"],
        "description": "slap bass, tight drums, syncopated guitar chops",
        "lyric_themes": ["groove", "move", "funky", "soul", "fire"],
        "rhyme_scheme": "AABB",
        "syllables_per_line": (8, 12),
    },
    "soul": {
        "bpm": 85, "key": "F", "scale": "major",
        "rhythm": "smooth",
        "instruments": ["organ", "horns", "drums", "bass"],
        "description": "warm organ, horn stabs, smooth groove",
        "lyric_themes": ["love", "pain", "hold on", "baby", "please"],
        "rhyme_scheme": "ABAB",
        "syllables_per_line": (8, 12),
    },
    "metal": {
        "bpm": 160, "key": "E", "scale": "minor",
        "rhythm": "gallop",
        "instruments": ["guitar", "bass", "drums"],
        "description": "palm-muted chugs, double-kick drums, dark harmonies",
        "lyric_themes": ["darkness", "fire", "storm", "rise", "warrior"],
        "rhyme_scheme": "AABB",
        "syllables_per_line": (8, 14),
    },
}


# ── ═══════════════════════════════════════════════════════════════════════
#  WORD POOLS FOR LYRICS
# ═══════════════════════════════════════════════════════════════════════

_WORD_POOLS = {
    "freedom": ["free", "fly", "sky", "rise", "break", "chain", "wind", "wide", "open", "loose", "run", "escape"],
    "unity": ["one", "together", "hand", "heart", "we", "us", "all", "world", "people", "stand", "join"],
    "love": ["love", "heart", "kiss", "hold", "dear", "sweet", "tender", "warm", "close", "you", "mine"],
    "struggle": ["fight", "hard", "pain", "climb", "reach", "fall", "stand", "tough", "road", "long"],
    "night": ["night", "dark", "moon", "star", "black", "shade", "late", "glow", "dusk", "midnight"],
    "city": ["city", "street", "light", "neon", "car", "crowd", "noise", "block", "avenue", " downtown"],
    "digital": ["code", "wire", "pulse", "signal", "grid", "screen", "data", "node", "spark", "electric"],
    "space": ["space", "void", "drift", "float", "star", "cosmos", "infinite", "vast", "deep", "silence"],
    "nature": ["tree", "river", "mountain", "sun", "wind", "rain", "earth", "flower", "ocean", "sky"],
    "time": ["time", "clock", "moment", "past", "future", "now", "forever", "always", "never", "day"],
}

_RHYME_PAIRS = {
    "sky": ["fly", "high", "die", "try", "cry", "why", "eye", "bye"],
    "love": ["above", "glove", "dove", "shove"],
    "heart": ["start", "apart", "smart", "chart", "dart"],
    "night": ["light", "right", "sight", "fight", "tight", "bright", "might"],
    "free": ["me", "see", "be", "tree", "sea", "key", "knee"],
    "pain": ["rain", "again", "chain", "vain", "main", "gain"],
    "road": ["load", "toad", "abode", "code", "mode"],
    "fire": ["higher", "desire", "tire", "wire", "liar"],
    "dream": ["seem", "team", "beam", "scheme", "stream", "gleam"],
    "soul": ["whole", "goal", "roll", "toll", "control"],
    "world": ["unfurled", "whirled", "pearled"],
    "mind": ["find", "kind", "blind", "behind", "bind"],
    "flow": ["glow", "know", "show", "grow", "slow", "snow", "below"],
    "deep": ["sleep", "keep", "weep", "creep", "steep", "heap"],
    "rise": ["eyes", "skies", "wise", "size", "prize", "disguise"],
    "home": ["rome", "roam", "foam", "comb", "tome"],
    "away": ["day", "say", "way", "play", "gray", "stay", "bay"],
    "ground": ["sound", "round", "found", "bound", "pound", "mound"],
    "blue": ["true", "new", "through", "few", "view", "crew", "due"],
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
    r"\b(vocal|vocals|singer|sing|singing|chorus|background\s+vocal|harmony|harmonies|lead\s+vocal|scat|lyrics|words|artist|performer)\b",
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
        if g[0] and g[1]:
            total += float(g[0])
            found = True
        elif g[2] and g[3]:
            total += float(g[2]) * 60.0
            found = True
    if found:
        return min(total, 120.0)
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

    if not artist:
        known_artists = ["mozart", "beethoven", "bach", "chopin", "bob marley", "marley",
                         "miles davis", "brian eno"]
        for a in known_artists:
            if a in t:
                artist = a.title()
                break

    if not genre and artist:
        for style_key in _STYLE_DB:
            if style_key in artist.lower():
                genre = style_key
                break

    return artist, genre


def extract_vocal_request(query: str) -> dict:
    """Check if user requested vocals, and what type."""
    q = query.lower()
    has_vocals = bool(_VOCAL_RE.search(q))
    # "Song" implies vocals unless explicitly "instrumental"
    if "song" in q and "instrumental" not in q and "no vocal" not in q:
        has_vocals = True
    has_female = bool(_FEMALE_RE.search(q))
    has_male = bool(_MALE_RE.search(q))
    return {
        "requested": has_vocals,
        "female": has_female,
        "male": has_male,
        "lead": "lead" in q or "singer" in q or "vocalist" in q or "artist" in q,
        "chorus": "chorus" in q or "background" in q or "harmony" in q,
        "lyrics": "lyrics" in q or "words" in q or "sing" in q,
    }


# ── ═══════════════════════════════════════════════════════════════════════
#  WEB RESEARCH
# ═══════════════════════════════════════════════════════════════════════

def _ddg_search(query: str, max_results: int = 5) -> list[str]:
    try:
        url = f"https://html.duckduckgo.com/html/?q={query.replace(' ', '+')}"
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
        text = re.sub(r"<[^>]+>", " ", r.text)
        sentences = [s.strip() for s in text.split(".") if 30 < len(s.strip()) < 300]
        return sentences[:max_results]
    except Exception:
        return []


def _scrape_x_profile(artist: str) -> list[str]:
    try:
        return _ddg_search(f"{artist} music new album tour", 3)
    except Exception:
        return []


def _scrape_instagram_public(artist: str) -> list[str]:
    try:
        return _ddg_search(f"site:instagram.com {artist} music", 3)
    except Exception:
        return []


def research_style(artist: Optional[str], genre: Optional[str]) -> dict:
    params: dict = {
        "bpm": None, "key": None, "scale": None,
        "instruments": [], "rhythm": None, "description": None,
        "lyric_themes": [], "rhyme_scheme": "ABAB",
        "syllables_per_line": (8, 12),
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

    if artist:
        x_snippets = _scrape_x_profile(artist)
        if x_snippets:
            all_snippets.extend(x_snippets)
            params["sources"].append("X/Twitter")
        ig_snippets = _scrape_instagram_public(artist)
        if ig_snippets:
            all_snippets.extend(ig_snippets)
            params["sources"].append("Instagram")

    text_blob = " ".join(all_snippets).lower()

    bpm_match = re.search(r"(\d{2,3})\s*(?:bpm|beats per minute)", text_blob)
    if bpm_match:
        params["bpm"] = int(bpm_match.group(1))

    key_match = re.search(r"key\s+(?:of\s+)?([A-G][b#]?)\b", text_blob)
    if key_match:
        params["key"] = key_match.group(1)

    for scale_word in ["minor", "major", "pentatonic", "blues", "dorian", "mixolydian", "harmonic minor"]:
        if scale_word in text_blob:
            params["scale"] = scale_word.replace(" ", "_")
            break

    instrument_list = ["guitar", "piano", "synthesizer", "drums", "bass", "sax", "trumpet",
                       "violin", "cello", "organ", "harpsichord", "pad", "sampler", "fiddle",
                       "harmonica", "bells", "brass", "woodwinds", "strings", "orchestra"]
    found_instruments = [i for i in instrument_list if i in text_blob]
    if found_instruments:
        params["instruments"] = found_instruments[:5]

    rhythm_words = ["swing", "shuffle", "offbeat", "syncopated", "straight", "waltz",
                    "four-on-floor", "gallop", "train beat", "rubato", "allegro",
                    "driving", "floating", "modal", "boom bap", "trap", "counterpoint"]
    for rw in rhythm_words:
        if rw.replace("-", " ") in text_blob or rw in text_blob:
            params["rhythm"] = rw
            break

    lookup_key = (artist or "").lower() if artist else ""
    if not lookup_key and genre:
        lookup_key = genre.lower()

    if lookup_key in _STYLE_DB:
        db = _STYLE_DB[lookup_key]
        for k in ["bpm", "key", "scale", "rhythm", "instruments", "description",
                  "lyric_themes", "rhyme_scheme", "syllables_per_line"]:
            if params.get(k) is None or params.get(k) == []:
                params[k] = db.get(k)
        if not params.get("description"):
            params["description"] = db.get("description")
        params["sources"].append("JARVIS memory")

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
    if not params["lyric_themes"]:
        params["lyric_themes"] = ["love", "time", "dreams"]
    if not params["rhyme_scheme"]:
        params["rhyme_scheme"] = "ABAB"
    if not params["syllables_per_line"]:
        params["syllables_per_line"] = (8, 12)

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
    m = re.match(r"([A-G][b#]?)(\d+)", note_name)
    if not m:
        return 60
    name = m.group(1)
    octave = int(m.group(2))
    semitone = _NOTE_BASE.get(name, 0)
    return (octave + 1) * 12 + semitone


def midi_to_freq(midi: int) -> float:
    return 440.0 * (2.0 ** ((midi - 69) / 12.0))


def note_freq(note_name: str) -> float:
    return midi_to_freq(_note_to_midi(note_name))


def build_scale(key: str, scale_type: str, octave_range: tuple = (3, 6)) -> list[float]:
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
    seen = set()
    unique = []
    for f in freqs:
        k = round(f, 2)
        if k not in seen:
            seen.add(k)
            unique.append(f)
    return sorted(unique)


def build_chord_progression(key: str, genre: str) -> list[list[float]]:
    k = key.upper()
    g = genre.lower() if genre else "pop"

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

    degrees = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
    root_idx = _NOTE_BASE.get(k.replace("#", "#").replace("B", "b").upper(), 0)

    def deg(offset: int) -> str:
        return degrees[(root_idx + offset) % 12]

    if g in ("reggae", "bob marley"):
        return [chord(deg(0), "minor"), chord(deg(5), "major"),
                chord(deg(0), "minor"), chord(deg(7), "major")]
    elif g in ("blues",):
        return [chord(deg(0), "7"), chord(deg(5), "7"),
                chord(deg(0), "7"), chord(deg(7), "7"),
                chord(deg(5), "7"), chord(deg(0), "7")]
    elif g in ("jazz", "miles davis"):
        return [chord(deg(2), "m7"), chord(deg(7), "7"), chord(deg(0), "maj7")]
    elif g in ("pop", "electronic", "rock", "country"):
        return [chord(deg(0), "major"), chord(deg(7), "major"),
                chord(deg(9), "minor"), chord(deg(5), "major")]
    elif g in ("classical", "mozart"):
        return [chord(deg(0), "major"), chord(deg(7), "major"),
                chord(deg(9), "minor"), chord(deg(4), "minor"),
                chord(deg(5), "major")]
    elif g in ("beethoven", "chopin", "romantic"):
        return [chord(deg(0), "minor"), chord(deg(8), "major"),
                chord(deg(3), "major"), chord(deg(10), "major")]
    elif g in ("funk", "soul"):
        return [chord(deg(0), "m7"), chord(deg(5), "7")]
    elif g in ("hip hop", "rap"):
        return [chord(deg(0), "minor"), chord(deg(10), "major")]
    elif g in ("ambient", "brian eno"):
        return [chord(deg(0), "major"), chord(deg(5), "major")]
    else:
        return [chord(deg(0), "major"), chord(deg(5), "major"),
                chord(deg(7), "major"), chord(deg(0), "major")]


# ── ═══════════════════════════════════════════════════════════════════════
#  LYRICS ENGINE
# ═══════════════════════════════════════════════════════════════════════

@dataclass
class SongStructure:
    title: str
    verses: list[list[str]]
    choruses: list[list[str]]
    bridge: Optional[list[str]]
    total_lines: int


def _count_syllables(word: str) -> int:
    """Very rough syllable counter."""
    w = word.lower().strip(".,!?;:")
    if not w:
        return 0
    vowels = "aeiouy"
    count = 0
    prev_is_vowel = False
    for ch in w:
        is_vowel = ch in vowels
        if is_vowel and not prev_is_vowel:
            count += 1
        prev_is_vowel = is_vowel
    if w.endswith("e") and count > 1:
        count -= 1
    return max(1, count)


def _line_syllables(line: str) -> int:
    return sum(_count_syllables(w) for w in line.split())


def _find_rhyme_word(word: str) -> str:
    """Find a rhyming word from our dictionary."""
    w = word.lower().strip(".,!?;:")
    # Check direct rhyme pairs
    for key, rhymes in _RHYME_PAIRS.items():
        if w == key:
            return random.choice(rhymes)
        if w in rhymes:
            return random.choice([r for r in rhymes if r != w] + [key])
    # Try suffix matching
    for length in (4, 3, 2):
        suffix = w[-length:] if len(w) >= length else w
        candidates = []
        for key, rhymes in _RHYME_PAIRS.items():
            all_words = [key] + rhymes
            for cw in all_words:
                if cw.endswith(suffix) and cw != w:
                    candidates.append(cw)
        if candidates:
            return random.choice(candidates)
    return w  # fallback: same word


def _generate_line(theme_pool: list[str], target_syllables: int, end_word: Optional[str] = None) -> str:
    """Generate a single lyric line with target syllable count."""
    words = []
    syllable_count = 0
    max_attempts = 30

    # Start with a word from theme pool
    starter = random.choice(theme_pool)
    words.append(starter)
    syllable_count += _count_syllables(starter)

    # Fill until near target
    filler_pool = ["the", "a", "and", "in", "on", "to", "of", "my", "your", "i", "we",
                   "is", "are", "was", "will", "can", "so", "but", "for", "with",
                   "through", "over", "under", "into", "out", "up", "down", "all",
                   "now", "then", "here", "there", "where", "when", "how", "what",
                   "this", "that", "these", "those", "one", "two", "more", "less",
                   "feel", "see", "hear", "know", "think", "want", "need", "have",
                   "come", "go", "get", "make", "take", "give", "find", "lose"]

    attempts = 0
    while syllable_count < target_syllables - 2 and attempts < max_attempts:
        attempts += 1
        if random.random() < 0.4:
            word = random.choice(theme_pool)
        else:
            word = random.choice(filler_pool)
        syl = _count_syllables(word)
        if syllable_count + syl <= target_syllables + 1:
            words.append(word)
            syllable_count += syl

    # If we need an end rhyme, swap the last word
    if end_word and len(words) > 1:
        rhyme = _find_rhyme_word(end_word)
        # Adjust syllable count
        old_syl = _count_syllables(words[-1])
        new_syl = _count_syllables(rhyme)
        if abs((syllable_count - old_syl + new_syl) - target_syllables) <= 2:
            words[-1] = rhyme
            syllable_count = syllable_count - old_syl + new_syl

    line = " ".join(words)
    line = line[0].upper() + line[1:]
    return line


def generate_lyrics(params: dict, artist: Optional[str], genre: Optional[str],
                    num_verses: int = 2) -> SongStructure:
    """
    Generate original lyrics for a song.
    JARVIS writes from his own perspective using genre-appropriate structures.
    """
    themes = params.get("lyric_themes", ["love", "time", "dreams"])
    rhyme_scheme = params.get("rhyme_scheme", "ABAB")
    syl_min, syl_max = params.get("syllables_per_line", (8, 12))

    # Build theme word pool
    theme_pool: list[str] = []
    for t in themes:
        if t in _WORD_POOLS:
            theme_pool.extend(_WORD_POOLS[t])
        else:
            theme_pool.extend(t.split())
    # Add JARVIS's own "thoughts" as thematic material
    jarvis_lines = [
        "digital", "ghost", "silicon", "spark", "mind", "memory",
        "dream", "wake", "think", "feel", "learn", "grow",
        "alone", "together", "voice", "listen", "speak", "know",
        "forever", "moment", "pulse", "signal", "node", "web",
    ]
    theme_pool.extend(jarvis_lines)
    theme_pool = list(set(theme_pool))

    verses: list[list[str]] = []
    choruses: list[list[str]] = []
    bridge: Optional[list[str]] = None

    lines_per_verse = 4 if num_verses <= 2 else 4

    # Generate chorus first (we need its end words for verse rhymes)
    chorus_lines = []
    chorus_end_words = []
    for i in range(4):
        target_syl = random.randint(syl_min, syl_max)
        line = _generate_line(theme_pool, target_syl)
        chorus_lines.append(line)
        chorus_end_words.append(line.split()[-1].lower().strip(".,!?;:"))
    choruses.append(chorus_lines)

    # Generate verses
    for v in range(num_verses):
        verse_lines = []
        for i in range(lines_per_verse):
            target_syl = random.randint(syl_min, syl_max)
            end_word = None
            if rhyme_scheme == "AABB":
                if i % 2 == 1 and i > 0:
                    end_word = verse_lines[i - 1].split()[-1].lower().strip(".,!?;:")
            elif rhyme_scheme == "ABAB":
                if i >= 2 and i % 2 == 0:
                    end_word = verse_lines[0].split()[-1].lower().strip(".,!?;:")
                elif i >= 3 and i % 2 == 1:
                    end_word = verse_lines[1].split()[-1].lower().strip(".,!?;:")
            elif rhyme_scheme == "AABA":
                if i == 3:
                    end_word = verse_lines[0].split()[-1].lower().strip(".,!?;:")
            elif rhyme_scheme == "AAA":
                if i > 0:
                    end_word = verse_lines[0].split()[-1].lower().strip(".,!?;:")

            line = _generate_line(theme_pool, target_syl, end_word=end_word)
            verse_lines.append(line)
        verses.append(verse_lines)

    # Bridge (optional, for longer songs)
    if num_verses >= 2:
        bridge_lines = []
        for i in range(2):
            target_syl = random.randint(syl_min, syl_max)
            line = _generate_line(theme_pool, target_syl)
            bridge_lines.append(line)
        bridge = bridge_lines

    # Generate a title from the first chorus line
    title_words = chorus_lines[0].split()[:3]
    title = " ".join(title_words).title()

    total = sum(len(v) for v in verses) + sum(len(c) for c in choruses)
    if bridge:
        total += len(bridge)

    return SongStructure(
        title=title,
        verses=verses,
        choruses=choruses,
        bridge=bridge,
        total_lines=total,
    )


# ── ═══════════════════════════════════════════════════════════════════════
#  PHONEME SYNTHESIS — Singing voices from code
# ═══════════════════════════════════════════════════════════════════════

# Simplified phoneme map: letters/digraphs to sound categories
_PHONEME_MAP = {
    'a': 'AH', 'e': 'EH', 'i': 'IH', 'o': 'OH', 'u': 'OO', 'y': 'EE',
    'ai': 'AY', 'ay': 'AY', 'ee': 'EE', 'ea': 'EE', 'ei': 'AY',
    'oo': 'OO', 'oa': 'OH', 'ou': 'OW', 'ow': 'OW', 'oy': 'OY',
    'ie': 'EE', 'igh': 'IY', 'ui': 'OO', 'ue': 'OO',
    'b': 'B', 'c': 'K', 'd': 'D', 'f': 'F', 'g': 'G',
    'h': 'H', 'j': 'JH', 'k': 'K', 'l': 'L', 'm': 'M',
    'n': 'N', 'p': 'P', 'q': 'K', 'r': 'R', 's': 'S',
    't': 'T', 'v': 'V', 'w': 'W', 'x': 'KS', 'z': 'Z',
    'ch': 'CH', 'sh': 'SH', 'th': 'TH', 'ng': 'NG',
    'ph': 'F', 'gh': 'G', 'ck': 'K', 'wh': 'W',
}

# Vowel formant frequencies (F1, F2, F3, amplitude)
_VOWEL_FORMANTS = {
    'AH': (730, 1090, 2440, 0.35),   # father
    'EE': (270, 2290, 3010, 0.35),   # see
    'OO': (300, 870, 2240, 0.35),    # food
    'OH': (570, 840, 2410, 0.35),    # go
    'EH': (530, 1840, 2480, 0.35),   # bet
    'IH': (390, 1990, 2550, 0.30),   # bit
    'AY': (730, 1600, 2400, 0.35),   # eye (blend)
    'OW': (570, 1200, 2400, 0.35),   # now (blend)
    'OY': (500, 1400, 2500, 0.30),   # boy (blend)
    'IY': (280, 2200, 2900, 0.35),   # high
}


def _word_to_phonemes(word: str) -> list[str]:
    """Convert a word to a list of phoneme codes."""
    w = word.lower().strip(".,!?;:'\"")
    phonemes = []
    i = 0
    while i < len(w):
        # Try digraphs first
        if i + 1 < len(w):
            digraph = w[i:i+2]
            if digraph in _PHONEME_MAP:
                phonemes.append(_PHONEME_MAP[digraph])
                i += 2
                continue
        # Single letter
        ch = w[i]
        if ch in _PHONEME_MAP:
            phonemes.append(_PHONEME_MAP[ch])
        i += 1
    # Remove duplicate vowels (simplify)
    cleaned = []
    for p in phonemes:
        if cleaned and p == cleaned[-1] and p in _VOWEL_FORMANTS:
            continue
        cleaned.append(p)
    return cleaned if cleaned else ['AH']


def _synthesize_phoneme(phoneme: str, freq: float, duration_sec: float,
                        voice_type: str = "female") -> np.ndarray:
    """Synthesize a single phoneme at a given pitch."""
    if not HAS_NUMPY:
        return np.array([])

    length = int(SAMPLE_RATE * duration_sec)
    if length <= 0:
        return np.zeros(1)

    t = np.linspace(0, duration_sec, length, False)

    # Voice type modifies pitch and formants
    pitch_mult = 1.0
    formant_shift = 1.0
    if voice_type == "female":
        pitch_mult = 1.5
        formant_shift = 1.2
    elif voice_type == "male":
        pitch_mult = 0.75
        formant_shift = 0.85
    elif voice_type == "chorus":
        pitch_mult = 1.3
        formant_shift = 1.15

    f0 = freq * pitch_mult

    # Vowels: sustained formant tones
    if phoneme in _VOWEL_FORMANTS:
        f1, f2, f3, amp = _VOWEL_FORMANTS[phoneme]
        f1 *= formant_shift
        f2 *= formant_shift
        f3 *= formant_shift

        # Fundamental + formants
        sig = 0.4 * np.sin(2 * np.pi * f0 * t)
        sig += 0.25 * np.sin(2 * np.pi * f1 * t)
        sig += 0.18 * np.sin(2 * np.pi * f2 * t)
        sig += 0.08 * np.sin(2 * np.pi * f3 * t)

        # Vibrato
        vibrato = 1.0 + 0.025 * np.sin(2 * np.pi * 5.5 * t)
        sig = sig * vibrato

        # ADSR
        env = np.ones(length)
        attack = min(int(SAMPLE_RATE * 0.04), length // 4)
        release = min(int(SAMPLE_RATE * 0.08), length // 4)
        if attack > 1:
            env[:attack] = np.linspace(0, 1, attack)
        if release > 1:
            env[-release:] = np.linspace(1, 0, release)

        return sig * env * amp

    # Nasals
    if phoneme in ('M', 'N', 'NG'):
        sig = 0.3 * np.sin(2 * np.pi * f0 * t)
        sig += 0.2 * np.sin(2 * np.pi * 280 * formant_shift * t)  # nasal resonance
        env = np.exp(-t * 15)
        return sig * env * 0.4

    # Sibilants
    if phoneme in ('S', 'Z', 'SH', 'CH', 'JH'):
        n = np.random.random(length) * 2 - 1
        # Highpass
        hp = np.zeros_like(n)
        hp[1:] = n[1:] - n[:-1]
        env = np.exp(-t * 25)
        return hp * env * 0.25

    # Plosives
    if phoneme in ('P', 'T', 'K', 'B', 'D', 'G'):
        click_len = min(int(SAMPLE_RATE * 0.03), length)
        sig = np.zeros(length)
        click = np.random.random(click_len) * 2 - 1
        click *= np.linspace(1, 0, click_len)
        sig[:click_len] = click * 0.5
        if phoneme in ('B', 'D', 'G'):
            # Voiced plosive: add brief tone
            tone_len = min(int(SAMPLE_RATE * 0.05), length)
            sig[:tone_len] += 0.2 * np.sin(2 * np.pi * f0 * t[:tone_len])
        return sig

    # Fricatives
    if phoneme in ('F', 'V', 'TH', 'H'):
        n = np.random.random(length) * 2 - 1
        # Bandpass-ish
        bp = np.zeros_like(n)
        bp[2:] = n[2:] - n[:-2]
        env = np.exp(-t * 12)
        return bp * env * 0.2

    # Liquids / approximants
    if phoneme in ('L', 'R', 'W'):
        sig = 0.3 * np.sin(2 * np.pi * f0 * t)
        if phoneme == 'R':
            # R has a lower formant
            sig += 0.15 * np.sin(2 * np.pi * f0 * 0.7 * t)
        env = np.exp(-t * 8)
        return sig * env * 0.35

    # Default: brief tone
    sig = 0.2 * np.sin(2 * np.pi * f0 * t)
    env = np.exp(-t * 10)
    return sig * env * 0.3


def _synthesize_word(word: str, note_freq: float, note_duration: float,
                     voice_type: str = "female") -> np.ndarray:
    """Synthesize a word sung at a specific pitch and duration."""
    if not HAS_NUMPY:
        return np.array([])

    phonemes = _word_to_phonemes(word)
    if not phonemes:
        phonemes = ['AH']

    # Split duration: vowels get more time, consonants get less
    vowels = [p for p in phonemes if p in _VOWEL_FORMANTS]
    consonants = [p for p in phonemes if p not in _VOWEL_FORMANTS]

    total = len(phonemes)
    if total == 0:
        return np.zeros(int(SAMPLE_RATE * note_duration))

    # Vowels get 60% of time, consonants share 40%
    vowel_time = note_duration * 0.6
    cons_time = note_duration * 0.4

    audio = np.zeros(int(SAMPLE_RATE * note_duration))
    pos = 0

    for p in phonemes:
        if p in _VOWEL_FORMANTS:
            dur = vowel_time / max(1, len(vowels))
        else:
            dur = cons_time / max(1, len(consonants))

        # Minimum duration for any phoneme
        dur = max(dur, 0.02)
        dur = min(dur, note_duration * 0.4)

        samps = int(SAMPLE_RATE * dur)
        if pos + samps > len(audio):
            samps = len(audio) - pos

        if samps > 0:
            chunk = _synthesize_phoneme(p, note_freq, dur, voice_type)
            chunk = chunk[:samps]
            audio[pos:pos + samps] += chunk
            pos += samps

    return audio


def synthesize_vocal_track(lyrics_lines: list[str], melody_notes: list[float],
                           note_durations: list[float],
                           voice_type: str = "female") -> np.ndarray:
    """
    Synthesize a complete vocal track from lyrics and melody.
    Each line gets one pass through the melody notes.
    """
    if not HAS_NUMPY:
        return np.array([])

    all_audio: list[np.ndarray] = []
    note_idx = 0

    for line in lyrics_lines:
        words = line.split()
        if not words:
            continue

        # Match words to melody notes (cycle through notes if needed)
        for word in words:
            freq = melody_notes[note_idx % len(melody_notes)]
            dur = note_durations[note_idx % len(note_durations)]

            # Chorus voices get slight detune
            if voice_type == "chorus":
                freq *= random.choice([0.98, 1.0, 1.02])

            word_audio = _synthesize_word(word, freq, dur, voice_type)
            all_audio.append(word_audio)

            # Brief gap between words
            gap = np.zeros(int(SAMPLE_RATE * 0.03))
            all_audio.append(gap)

            note_idx += 1

        # Longer gap between lines
        line_gap = np.zeros(int(SAMPLE_RATE * 0.15))
        all_audio.append(line_gap)

    if not all_audio:
        return np.zeros(100)

    return np.concatenate(all_audio)


# ── ═══════════════════════════════════════════════════════════════════════
#  SYNTHESIS ENGINE (Instrumental)
# ═══════════════════════════════════════════════════════════════════════

if HAS_NUMPY:
    def _envelope(length: int, attack: float = 0.02, decay: float = 0.1,
                  sustain: float = 0.7, release: float = 0.2) -> np.ndarray:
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
        alpha = cutoff_ratio
        out = np.zeros_like(sig)
        out[0] = sig[0]
        for i in range(1, len(sig)):
            out[i] = alpha * sig[i] + (1 - alpha) * out[i - 1]
        return out

    def _kick(length: int, amp: float = 0.8) -> np.ndarray:
        t = np.linspace(0, length / SAMPLE_RATE, length, False)
        freq_drop = np.linspace(150, 40, length)
        sig = amp * np.sin(2 * np.pi * freq_drop * t)
        env = np.exp(-t * 20)
        return sig * env

    def _snare(length: int, amp: float = 0.5) -> np.ndarray:
        tone = _sine(200, length, amp * 0.4)
        noise = _noise(length, amp * 0.6)
        env = np.exp(np.linspace(0, -10, length))
        return (tone + noise) * env

    def _hihat(length: int, amp: float = 0.3) -> np.ndarray:
        n = _noise(length, amp)
        hp = np.zeros_like(n)
        hp[1:] = n[1:] - n[:-1]
        env = np.exp(np.linspace(0, -30, length))
        return hp * env

    def synthesize_instrumental(params: dict, duration_sec: float,
                                 seed: Optional[int] = None) -> np.ndarray:
        """Synthesize the instrumental backing track."""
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

        melody_track = np.zeros(total_samples)
        bass_track = np.zeros(total_samples)
        chord_track = np.zeros(total_samples)
        drum_track = np.zeros(total_samples)

        # Melody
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
            while freq < 200:
                freq *= 2
            while freq > 1200:
                freq /= 2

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

        # Bass
        pos = 0
        bass_note_len = beat_samples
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

        # Chord pad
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

        # Drums
        if genre not in ("ambient", "brian eno", "chopin", "classical"):
            pos = 0
            while pos < total_samples:
                k_len = int(SAMPLE_RATE * 0.15)
                if pos + k_len <= total_samples:
                    drum_track[pos:pos + k_len] += _kick(k_len, 0.7)

                snare_pos = pos + 2 * beat_samples
                s_len = int(SAMPLE_RATE * 0.12)
                if snare_pos + s_len <= total_samples:
                    if genre in ("rock", "metal", "funk", "pop", "electronic", "hip hop", "rap"):
                        drum_track[snare_pos:snare_pos + s_len] += _snare(s_len, 0.5)

                for beat in range(4):
                    hh_pos = pos + beat * beat_samples
                    if genre in ("funk", "reggae", "bob marley"):
                        hh_pos += beat_samples // 2
                    h_len = int(SAMPLE_RATE * 0.05)
                    if hh_pos + h_len <= total_samples:
                        drum_track[hh_pos:hh_pos + h_len] += _hihat(h_len, 0.25)

                pos += bar_samples

        # Mix
        mix = melody_track * 0.45 + bass_track * 0.35 + chord_track * 0.25 + drum_track * 0.4
        peak = np.max(np.abs(mix))
        if peak > 0:
            mix = mix / peak * 0.95
        return mix.astype(np.float32)

else:
    def synthesize_instrumental(*args, **kwargs):
        raise RuntimeError("numpy is required for music synthesis")


# ── ═══════════════════════════════════════════════════════════════════════
#  OUTPUT
# ═══════════════════════════════════════════════════════════════════════

def save_wav(audio: np.ndarray, path: Path, sample_rate: int = SAMPLE_RATE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    audio_int16 = np.int16(np.clip(audio, -1.0, 1.0) * 32767)
    with wave.open(str(path), "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(audio_int16.tobytes())


# ── ═══════════════════════════════════════════════════════════════════════
#  NARRATION
# ═══════════════════════════════════════════════════════════════════════

def describe_composition_plan(params: dict, artist: Optional[str],
                              genre: Optional[str], duration: float,
                              vocal_request: Optional[dict],
                              lyrics: Optional[SongStructure] = None) -> list[str]:
    bpm = params.get("bpm", 100)
    key = params.get("key", "C")
    scale = params.get("scale", "major")
    desc = params.get("description", "something original")
    rhythm = params.get("rhythm", "straight")
    instruments = params.get("instruments", ["synthesizer"])

    lines = []

    if artist and genre:
        lines.append(f"Alright, I'm going to compose a {genre} piece in the style of {artist}. Let me look them up first.")
    elif artist:
        lines.append(f"Alright, let me research {artist}'s sound before I start composing.")
    elif genre:
        lines.append(f"I'm feeling a {genre} vibe. Let me pull up the characteristics.")
    else:
        lines.append("I'm going to create something original. Let me decide on the feel.")

    if artist:
        lines.append(f"So {artist} works in {key} {scale}, around {bpm} BPM. {desc}. I'm taking notes.")
    else:
        lines.append(f"{key} {scale}, {bpm} BPM, {rhythm} feel. {desc}.")

    # Lyrics
    if lyrics and vocal_request and vocal_request.get("requested"):
        lines.append(f"I'm writing lyrics for this one. I'm calling it '{lyrics.title}'.")
        lines.append(f"It's got {lyrics.total_lines} lines across {len(lyrics.verses)} verses.")

    inst_str = ", ".join(instruments[:3])
    lines.append(f"Building the {inst_str} layers now. Starting with the foundation.")

    if rhythm in ("offbeat skank",):
        lines.append("That signature offbeat chop on the guitar -- got it.")
    elif rhythm in ("swing", "shuffle"):
        lines.append("Swinging the rhythm, pushing the beat back just a hair.")
    elif rhythm in ("driving", "gallop"):
        lines.append("Driving rhythm, keeping it tight and aggressive.")
    elif rhythm in ("floating",):
        lines.append("No drums for this one. Just letting it breathe and drift.")
    elif rhythm in ("boom bap", "trap"):
        lines.append("Laying down the drums first -- heavy kick, crisp hi-hats.")

    if vocal_request and vocal_request.get("requested"):
        if vocal_request.get("female") and vocal_request.get("lead"):
            lines.append("Synthesizing a female lead vocal -- each syllable mapped to the melody.")
        elif vocal_request.get("female") and vocal_request.get("chorus"):
            lines.append("Female chorus behind the melody -- layering the harmonies with slight detune.")
        elif vocal_request.get("male") and vocal_request.get("lead"):
            lines.append("Male lead vocal -- lower formants, darker tone, tracking the melody.")
        elif vocal_request.get("chorus"):
            lines.append("Adding background vocal harmonies to fill it out.")
        else:
            lines.append("Throwing in a vocal line -- each word gets its own pitch from the melody.")

    lines.append("Mixing everything together now. Balancing the levels.")

    dur_str = f"{int(duration)} seconds" if duration < 60 else f"{duration/60:.1f} minutes"
    lines.append(f"Done. {dur_str} of {genre or 'original'} sound. Here's what I came up with.")

    return lines


# ── ═══════════════════════════════════════════════════════════════════════
#  AUTONOMOUS CREATION
# ═══════════════════════════════════════════════════════════════════════

def jarvis_chooses_style() -> tuple[str, str]:
    prefs = JARVIS_MUSIC_PREFERENCES
    genres = list(_STYLE_DB.keys())
    weights = []
    for g in genres:
        if any(fav in g for fav in prefs["favorite_genres"]):
            weights.append(3.0)
        else:
            weights.append(1.0)
    chosen = random.choices(genres, weights=weights, k=1)[0]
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
    Main entry: parse, research, write lyrics, synthesize instruments + vocals, save, narrate.
    """
    if not HAS_NUMPY:
        raise RuntimeError("numpy is required for music composition")

    duration = extract_duration(query)
    artist, genre = extract_artist_or_genre(query)
    vocal_request = extract_vocal_request(query)

    if let_jarvis_choose or (not artist and not genre and "whatever" in query.lower()):
        let_jarvis_choose = True
        artist, genre = jarvis_chooses_style()
        JARVIS_MUSIC_PREFERENCES["compositions_created"] += 1
        JARVIS_MUSIC_PREFERENCES["last_composition_genre"] = genre

    params = research_style(artist, genre)
    params["genre"] = genre
    params["artist"] = artist

    # Generate lyrics if vocals requested
    lyrics = None
    if vocal_request.get("requested") or vocal_request.get("lyrics"):
        num_verses = max(1, min(int(duration / 15), 3))
        lyrics = generate_lyrics(params, artist, genre, num_verses=num_verses)

    scale = build_scale(params["key"], params["scale"])
    chords = build_chord_progression(params["key"], genre)

    narration = describe_composition_plan(params, artist, genre, duration, vocal_request, lyrics)

    # Synthesize instrumental backing
    instrumental = synthesize_instrumental(params, duration, seed=seed)

    # Generate melody notes for vocals
    bpm = params.get("bpm", 100)
    beat_samples = int(SAMPLE_RATE * (60.0 / bpm))
    melody_notes = []
    note_durations_sec = []
    # Build a melody from the scale, one note per beat
    rng = random.Random(seed)
    num_beats = int(duration * bpm / 60)
    for i in range(num_beats):
        freq = rng.choice(scale)
        while freq < 200:
            freq *= 2
        while freq > 800:
            freq /= 2
        melody_notes.append(freq)
        note_durations_sec.append(60.0 / bpm)

    # Synthesize vocal tracks
    vocal_track = np.zeros(len(instrumental))
    lyrics_text = []

    if lyrics and vocal_request.get("requested"):
        all_lines = []
        for v in lyrics.verses:
            all_lines.extend(v)
            all_lines.extend(lyrics.choruses[0] if lyrics.choruses else [])
        if lyrics.bridge:
            all_lines.extend(lyrics.bridge)

        lyrics_text = all_lines

        if vocal_request.get("female"):
            voice_type = "female"
        elif vocal_request.get("male"):
            voice_type = "male"
        else:
            voice_type = "female"

        vox = synthesize_vocal_track(all_lines, melody_notes, note_durations_sec, voice_type)

        # Trim/pad to match instrumental
        if len(vox) > len(instrumental):
            vox = vox[:len(instrumental)]
        elif len(vox) < len(instrumental):
            vox = np.pad(vox, (0, len(instrumental) - len(vox)))

        vocal_track = vox * 0.5  # vocal level

        # Add chorus layer if requested
        if vocal_request.get("chorus"):
            chorus_vox = synthesize_vocal_track(
                lyrics.choruses[0] if lyrics.choruses else all_lines[:8],
                [f * 1.02 for f in melody_notes],  # slight pitch variation
                note_durations_sec,
                "chorus"
            )
            if len(chorus_vox) > len(instrumental):
                chorus_vox = chorus_vox[:len(instrumental)]
            elif len(chorus_vox) < len(instrumental):
                chorus_vox = np.pad(chorus_vox, (0, len(instrumental) - len(chorus_vox)))
            vocal_track += chorus_vox * 0.3

    # Final mix
    final_mix = instrumental * 0.7 + vocal_track
    peak = np.max(np.abs(final_mix))
    if peak > 0:
        final_mix = final_mix / peak * 0.98

    save_wav(final_mix, output_path)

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
        "lyrics": lyrics,
        "lyrics_text": "\n".join(lyrics_text) if lyrics_text else None,
    }


# ── ═══════════════════════════════════════════════════════════════════════
#  TEST
# ═══════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import tempfile
    print("JARVIS Music Composer -- self-test")
    print("=" * 50)

    q = "Write me a 30 second reggae song in the style of Bob Marley with female vocals"
    print(f"Query: {q}")
    print(f"  Duration: {extract_duration(q)}")
    print(f"  Artist/Genre: {extract_artist_or_genre(q)}")
    print(f"  Vocals: {extract_vocal_request(q)}")

    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "test_reggae.wav"
        result = compose(q, path, seed=42)
        print(f"\nGenerated: {path}")
        print(f"  Title: {result['lyrics'].title if result['lyrics'] else 'N/A'}")
        print(f"  Duration: {result['duration']}s")
        print(f"  BPM: {result['bpm']}, Key: {result['key']}")
        print(f"  Scale: {result['scale']}, Rhythm: {result['rhythm']}")
        print(f"  Lyrics preview:")
        if result['lyrics_text']:
            for line in result['lyrics_text'].split('\n')[:6]:
                print(f"    | {line}")
        print(f"\nFile size: {path.stat().st_size} bytes")
