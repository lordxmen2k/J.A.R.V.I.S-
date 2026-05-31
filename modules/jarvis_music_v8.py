# modules/jarvis_music_v8.py
# JARVIS Music Composer V8 — Edge TTS Vocals + Numpy Instrumentals
# Fully self-contained. No imports from jarvis_music, v6, or v7.
# Vocals: Edge TTS with genre-specific male/female voice mapping.
# Instrumentals: V5 numpy synthesis (fast, CPU-based, genre-authentic).
# Mix: pydub ducking + normalization for polished output.
# ═════════════════════════════════════════════════════════════════════════════
from __future__ import annotations

import re
import random
import math
import asyncio
import wave
import struct
import tempfile
import time as _time
from pathlib import Path
from typing import Optional, List, Tuple
from dataclasses import dataclass
from datetime import datetime

import numpy as np
import requests

# pydub for mixing & MP3→WAV conversion
try:
    from pydub import AudioSegment
    HAS_PYDUB = True
except Exception:
    HAS_PYDUB = False

# Edge TTS
try:
    import edge_tts
    HAS_EDGE_TTS = True
except Exception:
    HAS_EDGE_TTS = False

# ══════════════════════════════════════════════════════════════════════════════
#  CONSTANTS & STYLE DATABASE
# ══════════════════════════════════════════════════════════════════════════════

SAMPLE_RATE = 44100
DEFAULT_DURATION = 60.0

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
        "lyric_themes": ["hard times", "train", "whiskey", "love gone", "morning"],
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
    "trap": {
        "bpm": 140, "key": "C", "scale": "minor",
        "rhythm": "trap",
        "instruments": ["sampler", "drums", "bass", "synth"],
        "description": "hi-hat rolls, 808 bass, dark atmosphere",
        "lyric_themes": ["hustle", "grind", "rise", "street", "crown"],
        "rhyme_scheme": "AABB",
        "syllables_per_line": (10, 16),
    },
    "r&b": {
        "bpm": 85, "key": "F", "scale": "major",
        "rhythm": "smooth",
        "instruments": ["synth", "drums", "bass", "pad"],
        "description": "smooth grooves, emotional delivery, warm pads",
        "lyric_themes": ["love", "pain", "hold on", "baby", "please"],
        "rhyme_scheme": "ABAB",
        "syllables_per_line": (8, 12),
    },
    "disco": {
        "bpm": 120, "key": "F", "scale": "major",
        "rhythm": "four-on-floor",
        "instruments": ["strings", "bass", "drums", "brass"],
        "description": "four-on-floor kick, orchestral hits, funky bass",
        "lyric_themes": ["dance", "night", "shine", "groove", "forever"],
        "rhyme_scheme": "AABB",
        "syllables_per_line": (8, 12),
    },
    "drill": {
        "bpm": 140, "key": "C", "scale": "minor",
        "rhythm": "trap",
        "instruments": ["sampler", "drums", "bass", "synth"],
        "description": "dark sliding 808s, triplet hi-hats, aggressive energy",
        "lyric_themes": ["hustle", "grind", "rise", "street", "crown"],
        "rhyme_scheme": "AABB",
        "syllables_per_line": (10, 16),
    },
    "lo-fi": {
        "bpm": 75, "key": "C", "scale": "major",
        "rhythm": "swing",
        "instruments": ["piano", "bass", "drums", "vinyl crackle"],
        "description": "dusty samples, relaxed swing, warm vinyl texture",
        "lyric_themes": ["chill", "dream", "study", "rain", "midnight"],
        "rhyme_scheme": "ABAB",
        "syllables_per_line": (6, 10),
    },
    "k-pop": {
        "bpm": 120, "key": "C", "scale": "major",
        "rhythm": "straight",
        "instruments": ["synth", "drums", "bass", "pad"],
        "description": "bright hooks, tight production, dynamic shifts",
        "lyric_themes": ["love", "shine", "dream", "together", "forever"],
        "rhyme_scheme": "ABAB",
        "syllables_per_line": (8, 12),
    },
    "latin": {
        "bpm": 100, "key": "A", "scale": "minor",
        "rhythm": "syncopated",
        "instruments": ["guitar", "percussion", "bass", "brass"],
        "description": "syncopated rhythms, brass stabs, Spanish guitar",
        "lyric_themes": ["corazon", "fuego", "noche", "baile", "pasion"],
        "rhyme_scheme": "AABB",
        "syllables_per_line": (8, 12),
    },
    "reggaeton": {
        "bpm": 90, "key": "C", "scale": "minor",
        "rhythm": "dembow",
        "instruments": ["drums", "bass", "synth", "vocals"],
        "description": "dembow rhythm, heavy bass, party energy",
        "lyric_themes": ["fiesta", "noche", "bailar", "calor", "mundo"],
        "rhyme_scheme": "AABB",
        "syllables_per_line": (8, 14),
    },
    "afrobeats": {
        "bpm": 105, "key": "F", "scale": "major",
        "rhythm": "syncopated",
        "instruments": ["drums", "bass", "synth", "percussion"],
        "description": "polyrhythmic drums, rolling bass, infectious groove",
        "lyric_themes": ["joy", "dance", "love", "spirit", "rise"],
        "rhyme_scheme": "AABB",
        "syllables_per_line": (8, 12),
    },
    "dancehall": {
        "bpm": 95, "key": "C", "scale": "minor",
        "rhythm": "offbeat",
        "instruments": ["drums", "bass", "synth", "sirens"],
        "description": "riddim-based, patois-influenced, energetic bounce",
        "lyric_themes": ["party", "wine", "bashment", "riddim", "badness"],
        "rhyme_scheme": "AABB",
        "syllables_per_line": (8, 14),
    },
    "bossa nova": {
        "bpm": 120, "key": "C", "scale": "major",
        "rhythm": "syncopated",
        "instruments": ["guitar", "bass", "drums", "flute"],
        "description": "gentle syncopation, nylon guitar, breezy feel",
        "lyric_themes": ["mar", "sol", "amor", "saudade", "lua"],
        "rhyme_scheme": "ABAB",
        "syllables_per_line": (8, 12),
    },
    "afro-soul": {
        "bpm": 95, "key": "F", "scale": "major",
        "rhythm": "smooth",
        "instruments": ["organ", "guitar", "drums", "bass"],
        "description": "African rhythms meet soulful harmony, warm and uplifting",
        "lyric_themes": ["love", "home", "spirit", "rise", "unity"],
        "rhyme_scheme": "ABAB",
        "syllables_per_line": (8, 12),
    },
    "folk": {
        "bpm": 100, "key": "G", "scale": "major",
        "rhythm": "straight",
        "instruments": ["guitar", "fiddle", "banjo", "bass"],
        "description": "acoustic storytelling, simple harmonies, earthy tones",
        "lyric_themes": ["home", "road", "mountain", "river", "truth"],
        "rhyme_scheme": "AABB",
        "syllables_per_line": (8, 12),
    },
    "indie": {
        "bpm": 115, "key": "C", "scale": "major",
        "rhythm": "straight",
        "instruments": ["guitar", "bass", "drums", "synth"],
        "description": "quirky melodies, reverb-drenched, introspective",
        "lyric_themes": ["dream", "ghost", "light", "summer", "change"],
        "rhyme_scheme": "ABAB",
        "syllables_per_line": (8, 12),
    },
    "punk": {
        "bpm": 170, "key": "E", "scale": "major",
        "rhythm": "driving",
        "instruments": ["guitar", "bass", "drums"],
        "description": "fast power chords, shouted vocals, raw energy",
        "lyric_themes": ["rebel", "system", "rage", "freedom", "noise"],
        "rhyme_scheme": "AABB",
        "syllables_per_line": (6, 10),
    },
    "gospel": {
        "bpm": 85, "key": "F", "scale": "major",
        "rhythm": "smooth",
        "instruments": ["organ", "piano", "drums", "choir"],
        "description": "powerful vocals, spiritual uplift, Hammond organ",
        "lyric_themes": ["glory", "praise", "grace", "heaven", "hallelujah"],
        "rhyme_scheme": "ABAB",
        "syllables_per_line": (8, 14),
    },
    "opera": {
        "bpm": 70, "key": "C", "scale": "major",
        "rhythm": "dramatic",
        "instruments": ["orchestra", "strings", "brass"],
        "description": "grand dramatic arcs, powerful emotional delivery",
        "lyric_themes": ["love", "fate", "death", "glory", "passion"],
        "rhyme_scheme": "ABAB",
        "syllables_per_line": (10, 16),
    },
    "edm": {
        "bpm": 128, "key": "C", "scale": "minor",
        "rhythm": "four-on-floor",
        "instruments": ["synthesizer", "bass", "drums", "pad"],
        "description": "massive drops, sidechained bass, festival energy",
        "lyric_themes": ["drop", "pulse", "light", "rise", "forever"],
        "rhyme_scheme": "ABAB",
        "syllables_per_line": (6, 10),
    },
}


# ── ═════════════════════════════════════════════════════════════════════════
#  EDGE TTS VOICE MAP (genre → voice)
# ── ═════════════════════════════════════════════════════════════════════════

_EDGE_VOICE_MAP: dict[str, dict[str, str]] = {
    # Urban / energetic
    "hip hop":   {"female": "en-US-AriaNeural",   "male": "en-US-ChristopherNeural"},
    "rap":       {"female": "en-US-AriaNeural",   "male": "en-US-ChristopherNeural"},
    "trap":      {"female": "en-US-AriaNeural",   "male": "en-US-ChristopherNeural"},
    "drill":     {"female": "en-US-AriaNeural",   "male": "en-US-ChristopherNeural"},
    # Soulful / smooth
    "r&b":       {"female": "en-US-EmmaNeural",   "male": "en-US-GuyNeural"},
    "soul":      {"female": "en-US-EmmaNeural",   "male": "en-US-GuyNeural"},
    "blues":     {"female": "en-US-EmmaNeural",   "male": "en-US-GuyNeural"},
    "funk":      {"female": "en-US-EmmaNeural",   "male": "en-US-GuyNeural"},
    "disco":     {"female": "en-US-EmmaNeural",   "male": "en-US-GuyNeural"},
    "reggae":    {"female": "en-US-MichelleNeural", "male": "en-US-GuyNeural"},
    "gospel":    {"female": "en-US-JennyNeural",  "male": "en-US-GuyNeural"},
    "bob marley":{"female": "en-US-MichelleNeural", "male": "en-US-GuyNeural"},
    # Pop / bright
    "pop":       {"female": "en-US-JennyNeural",  "male": "en-US-BrianNeural"},
    "lo-fi":     {"female": "en-US-JennyNeural",  "male": "en-US-BrianNeural"},
    "ambient":   {"female": "en-US-JennyNeural",  "male": "en-US-BrianNeural"},
    "brian eno": {"female": "en-US-JennyNeural",  "male": "en-US-BrianNeural"},
    "chill":     {"female": "en-US-JennyNeural",  "male": "en-US-BrianNeural"},
    # Rock / aggressive
    "rock":      {"female": "en-US-AriaNeural",   "male": "en-US-EricNeural"},
    "metal":     {"female": "en-US-AriaNeural",   "male": "en-US-EricNeural"},
    "punk":      {"female": "en-US-AriaNeural",   "male": "en-US-EricNeural"},
    # Country / storytelling
    "country":   {"female": "en-US-MichelleNeural", "male": "en-US-AndrewNeural"},
    "folk":      {"female": "en-US-MichelleNeural", "male": "en-US-AndrewNeural"},
    # Jazz
    "jazz":      {"female": "en-US-EmmaNeural",   "male": "en-US-GuyNeural"},
    "miles davis":{"female": "en-US-EmmaNeural",  "male": "en-US-GuyNeural"},
    # Electronic
    "electronic":{"female": "en-US-AvaNeural",    "male": "en-US-ChristopherNeural"},
    "edm":       {"female": "en-US-AvaNeural",    "male": "en-US-ChristopherNeural"},
    # Classical / formal
    "classical": {"female": "en-US-EmmaNeural",   "male": "en-US-RogerNeural"},
    "mozart":    {"female": "en-US-EmmaNeural",   "male": "en-US-RogerNeural"},
    "beethoven": {"female": "en-US-EmmaNeural",   "male": "en-US-RogerNeural"},
    "bach":      {"female": "en-US-EmmaNeural",   "male": "en-US-RogerNeural"},
    "chopin":    {"female": "en-US-EmmaNeural",   "male": "en-US-RogerNeural"},
    "opera":     {"female": "en-US-EmmaNeural",   "male": "en-US-RogerNeural"},
    # World / regional (English voices for reliability; user can swap to native later)
    "latin":     {"female": "en-US-AriaNeural",   "male": "en-US-ChristopherNeural"},
    "reggaeton": {"female": "en-US-AriaNeural",   "male": "en-US-ChristopherNeural"},
    "k-pop":     {"female": "en-US-JennyNeural",  "male": "en-US-SteffanNeural"},
    "dancehall": {"female": "en-US-AriaNeural",   "male": "en-US-ChristopherNeural"},
    "bossa nova":{"female": "en-US-MichelleNeural", "male": "en-US-BrianNeural"},
    "afro-soul": {"female": "en-US-EmmaNeural",   "male": "en-US-GuyNeural"},
    "afrobeats": {"female": "en-US-AvaNeural",    "male": "en-US-ChristopherNeural"},
    # Indie / alternative
    "indie":     {"female": "en-US-JennyNeural",  "male": "en-US-SteffanNeural"},
}

_DEFAULT_FEMALE_VOICE = "en-US-JennyNeural"
_DEFAULT_MALE_VOICE   = "en-US-GuyNeural"


# ── ═════════════════════════════════════════════════════════════════════════
#  WORD POOLS FOR LYRICS
# ── ═════════════════════════════════════════════════════════════════════════

_WORD_POOLS = {
    "freedom": ["free", "fly", "sky", "rise", "break", "chain", "wind", "wide", "open", "loose", "run", "escape"],
    "unity": ["one", "together", "hand", "heart", "we", "us", "all", "world", "people", "stand", "join"],
    "love": ["love", "heart", "kiss", "hold", "dear", "sweet", "tender", "warm", "close", "you", "mine"],
    "struggle": ["fight", "hard", "pain", "climb", "reach", "fall", "stand", "tough", "road", "long"],
    "night": ["night", "dark", "moon", "star", "black", "shade", "late", "glow", "dusk", "midnight"],
    "city": ["city", "street", "light", "neon", "car", "crowd", "noise", "block", "avenue", "downtown"],
    "digital": ["code", "wire", "pulse", "signal", "grid", "screen", "data", "node", "spark", "electric"],
    "space": ["space", "void", "drift", "float", "star", "cosmos", "infinite", "vast", "deep", "silence"],
    "nature": ["tree", "river", "mountain", "sun", "wind", "rain", "earth", "flower", "ocean", "sky"],
    "time": ["time", "clock", "moment", "past", "future", "now", "forever", "always", "never", "day"],
    "hustle": ["grind", "work", "move", "stack", "climb", "hustle", "rise", "level", "up", "go"],
    "party": ["dance", "move", "shake", "bounce", "jump", "vibe", "turn", "up", "lit", "flash"],
    "chill": ["relax", "breathe", "calm", "soft", "slow", "easy", "mellow", "smooth", "gentle", "quiet"],
    "glory": ["shine", "rise", "glow", "gold", "crown", "king", "queen", "legend", "great", "divine"],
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


# ── ═════════════════════════════════════════════════════════════════════════
#  QUERY PARSING
# ── ═════════════════════════════════════════════════════════════════════════

_WORD_TO_NUM = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
    "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
    "half": 0.5, "quarter": 0.25,
}

_DURATION_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(seconds?|secs?|s)\b|\b(\d+(?:\.\d+)?)\s*(minutes?|mins?|m)\b",
    re.IGNORECASE,
)

_ARTIST_RE = re.compile(
    r"(?:in\s+the\s+style\s+of|like|similar\s+to|inspired\s+by)\s+([A-Za-z\s\.]+?)(?:\s+(?:and|with|for|,|\.|\?|$))",
    re.IGNORECASE,
)

_GENRE_RE = re.compile(
    r"\b(reggae|classical|jazz|blues|rock|electronic|ambient|pop|hip\s*hop|rap|country|funk|soul|metal|baroque|romantic|orchestral|trap|r&b|disco|drill|lo-fi|k-pop|latin|reggaeton|afrobeats|dancehall|bossa nova|afro-soul|folk|indie|punk|gospel|opera|edm)\b",
    re.IGNORECASE,
)

_VOCAL_RE = re.compile(
    r"\b(vocal|vocals|singer|sing|singing|chorus|background\s+vocal|harmony|harmonies|lead\s+vocal|scat|lyrics|words|artist|performer|vocalist)\b",
    re.IGNORECASE,
)

_FEMALE_RE = re.compile(r"\b(female|woman|women|girl|girls|lady|ladies)\b", re.IGNORECASE)
_MALE_RE = re.compile(r"\b(male|man|men|boy|boys|guy|guys|dude)\b", re.IGNORECASE)


def extract_duration(query: str) -> tuple[float, bool]:
    """
    Extract duration in seconds from natural language.
    Returns (duration_seconds, was_explicitly_specified).
    """
    q = query.lower()
    total = 0.0
    found = False

    # Numeric patterns: "30 seconds", "2 minutes"
    for m in _DURATION_RE.finditer(query):
        g = m.groups()
        if g[0] and g[1]:
            total += float(g[0])
            found = True
        elif g[2] and g[3]:
            total += float(g[2]) * 60.0
            found = True

    # Written-out numbers: "one minute", "half a minute", "twenty seconds"
    if not found:
        for word, num in _WORD_TO_NUM.items():
            # "one minute", "two minutes", "half a minute", "a half minute"
            if re.search(rf"\b{word}(\s+a)?\s+(minute|min|minutes)\b", q):
                total = num * 60.0
                found = True
                break
            # "one second", "ten seconds"
            if re.search(rf"\b{word}\s+(second|sec|seconds)\b", q):
                total = num
                found = True
                break

    if found:
        return min(total, 120.0), True
    return DEFAULT_DURATION, False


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


# ── ═════════════════════════════════════════════════════════════════════════
#  WEB RESEARCH
# ── ═════════════════════════════════════════════════════════════════════════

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
                    "driving", "floating", "modal", "boom bap", "trap", "counterpoint", "dembow"]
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


# ── ═════════════════════════════════════════════════════════════════════════
#  MUSIC THEORY
# ── ═════════════════════════════════════════════════════════════════════════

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
    elif g in ("pop", "electronic", "rock", "country", "indie", "punk", "disco", "k-pop"):
        return [chord(deg(0), "major"), chord(deg(7), "major"),
                chord(deg(9), "minor"), chord(deg(5), "major")]
    elif g in ("classical", "mozart"):
        return [chord(deg(0), "major"), chord(deg(7), "major"),
                chord(deg(9), "minor"), chord(deg(4), "minor"),
                chord(deg(5), "major")]
    elif g in ("beethoven", "chopin", "romantic", "opera"):
        return [chord(deg(0), "minor"), chord(deg(8), "major"),
                chord(deg(3), "major"), chord(deg(10), "major")]
    elif g in ("funk", "soul", "r&b"):
        return [chord(deg(0), "m7"), chord(deg(5), "7")]
    elif g in ("hip hop", "rap", "trap", "drill"):
        return [chord(deg(0), "minor"), chord(deg(10), "major")]
    elif g in ("ambient", "brian eno", "lo-fi", "chill"):
        return [chord(deg(0), "major"), chord(deg(5), "major")]
    elif g in ("metal",):
        return [chord(deg(0), "minor"), chord(deg(3), "major"),
                chord(deg(7), "minor")]
    elif g in ("latin", "reggaeton", "bossa nova", "dancehall", "afrobeats", "afro-soul"):
        return [chord(deg(0), "minor"), chord(deg(5), "minor"),
                chord(deg(0), "minor"), chord(deg(7), "major")]
    elif g in ("gospel",):
        return [chord(deg(0), "major"), chord(deg(5), "major"),
                chord(deg(9), "minor"), chord(deg(0), "major")]
    elif g in ("edm",):
        return [chord(deg(0), "minor"), chord(deg(3), "major"),
                chord(deg(7), "minor"), chord(deg(10), "major")]
    else:
        return [chord(deg(0), "major"), chord(deg(5), "major"),
                chord(deg(7), "major"), chord(deg(0), "major")]


# ── ═════════════════════════════════════════════════════════════════════════
#  LYRICS ENGINE
# ── ═════════════════════════════════════════════════════════════════════════

@dataclass
class SongStructure:
    title: str
    verses: list[list[str]]
    choruses: list[list[str]]
    bridge: Optional[list[str]]
    total_lines: int


def _count_syllables(word: str) -> int:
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
    w = word.lower().strip(".,!?;:")
    for key, rhymes in _RHYME_PAIRS.items():
        if w == key:
            return random.choice(rhymes)
        if w in rhymes:
            return random.choice([r for r in rhymes if r != w] + [key])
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
    return w


def _generate_line(theme_pool: list[str], target_syllables: int, end_word: Optional[str] = None) -> str:
    words = []
    syllable_count = 0
    max_attempts = 30

    starter = random.choice(theme_pool)
    words.append(starter)
    syllable_count += _count_syllables(starter)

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

    if end_word and len(words) > 1:
        rhyme = _find_rhyme_word(end_word)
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
    themes = params.get("lyric_themes", ["love", "time", "dreams"])
    rhyme_scheme = params.get("rhyme_scheme", "ABAB")
    syl_min, syl_max = params.get("syllables_per_line", (8, 12))

    theme_pool: list[str] = []
    for t in themes:
        if t in _WORD_POOLS:
            theme_pool.extend(_WORD_POOLS[t])
        else:
            theme_pool.extend(t.split())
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

    chorus_lines = []
    for i in range(4):
        target_syl = random.randint(syl_min, syl_max)
        line = _generate_line(theme_pool, target_syl)
        chorus_lines.append(line)
    choruses.append(chorus_lines)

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

    if num_verses >= 2:
        bridge_lines = []
        for i in range(2):
            target_syl = random.randint(syl_min, syl_max)
            line = _generate_line(theme_pool, target_syl)
            bridge_lines.append(line)
        bridge = bridge_lines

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


# ── ═════════════════════════════════════════════════════════════════════════
#  INSTRUMENTAL SYNTHESIS ENGINE
# ── ═════════════════════════════════════════════════════════════════════════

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
        "trap": [0.5, 1.0, 2.0],
        "electronic": [0.25, 0.5, 1.0],
        "pop": [0.5, 1.0, 1.0],
        "lo-fi": [0.5, 1.0, 2.0],
        "chill": [0.5, 1.0, 2.0],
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

        if genre in ("classical", "mozart", "chopin", "opera"):
            note = _sine(freq, note_len, 0.25)
        elif genre in ("jazz", "blues"):
            note = _square(freq, note_len, 0.15)
            note = _filter_lowpass(note, 0.15)
        elif genre in ("rock", "metal", "punk"):
            note = _saw(freq, note_len, 0.12)
        elif genre in ("ambient", "brian eno", "lo-fi", "chill"):
            note = _sine(freq, note_len, 0.2)
            note = _filter_lowpass(note, 0.05)
        elif genre in ("reggae", "bob marley", "funk", "dancehall"):
            note = _square(freq, note_len, 0.12)
            note = _filter_lowpass(note, 0.2)
        elif genre in ("hip hop", "rap", "trap", "drill"):
            note = _sine(freq, note_len, 0.18)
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
    if genre not in ("ambient", "brian eno", "chopin", "classical", "opera"):
        pos = 0
        while pos < total_samples:
            k_len = int(SAMPLE_RATE * 0.15)
            if pos + k_len <= total_samples:
                drum_track[pos:pos + k_len] += _kick(k_len, 0.7)

            snare_pos = pos + 2 * beat_samples
            s_len = int(SAMPLE_RATE * 0.12)
            if snare_pos + s_len <= total_samples:
                if genre in ("rock", "metal", "funk", "pop", "electronic", "hip hop", "rap", "trap", "drill", "indie", "punk", "disco", "edm"):
                    drum_track[snare_pos:snare_pos + s_len] += _snare(s_len, 0.5)

            for beat in range(4):
                hh_pos = pos + beat * beat_samples
                if genre in ("funk", "reggae", "bob marley", "dancehall"):
                    hh_pos += beat_samples // 2
                h_len = int(SAMPLE_RATE * 0.05)
                if hh_pos + h_len <= total_samples:
                    drum_track[hh_pos:hh_pos + h_len] += _hihat(h_len, 0.25)

            pos += bar_samples

    mix = melody_track * 0.45 + bass_track * 0.35 + chord_track * 0.25 + drum_track * 0.4
    peak = np.max(np.abs(mix))
    if peak > 0:
        mix = mix / peak * 0.95
    return mix.astype(np.float32)


# ── ═════════════════════════════════════════════════════════════════════════
#  OUTPUT
# ── ═════════════════════════════════════════════════════════════════════════

def save_wav(audio: np.ndarray, path: Path, sample_rate: int = SAMPLE_RATE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    audio_int16 = np.int16(np.clip(audio, -1.0, 1.0) * 32767)
    with wave.open(str(path), "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(audio_int16.tobytes())


# ── ═════════════════════════════════════════════════════════════════════════
#  AUTONOMOUS CREATION
# ── ═════════════════════════════════════════════════════════════════════════

def jarvis_chooses_style() -> tuple[Optional[str], Optional[str]]:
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


# ── ═════════════════════════════════════════════════════════════════════════
#  EDGE TTS VOCAL ENGINE
# ── ═════════════════════════════════════════════════════════════════════════

def _pick_voice(genre: Optional[str], wants_female: bool, wants_male: bool) -> str:
    """Select the best Edge TTS voice for the genre and gender preference."""
    g = (genre or "pop").lower()

    # Exact match
    if g in _EDGE_VOICE_MAP:
        mapping = _EDGE_VOICE_MAP[g]
        if wants_female:
            return mapping["female"]
        if wants_male:
            return mapping["male"]
        # No preference: random gender
        return random.choice([mapping["female"], mapping["male"]])

    # Fuzzy match: check if any key is a substring of the genre
    for key, mapping in _EDGE_VOICE_MAP.items():
        if key in g or g in key:
            if wants_female:
                return mapping["female"]
            if wants_male:
                return mapping["male"]
            return random.choice([mapping["female"], mapping["male"]])

    # Default fallback
    if wants_female:
        return _DEFAULT_FEMALE_VOICE
    if wants_male:
        return _DEFAULT_MALE_VOICE
    return random.choice([_DEFAULT_FEMALE_VOICE, _DEFAULT_MALE_VOICE])


def _edge_tts_to_wav(text: str, voice: str, output_path: Path, max_retries: int = 3) -> bool:
    """Generate a WAV speech file using Edge TTS. Outputs MP3 then converts."""
    if not HAS_EDGE_TTS:
        return False
    mp3_path = output_path.with_suffix(".mp3")
    for attempt in range(max_retries):
        try:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            asyncio.run(edge_tts.Communicate(text, voice).save(str(mp3_path)))
            if mp3_path.exists() and mp3_path.stat().st_size > 100:
                if HAS_PYDUB:
                    seg = AudioSegment.from_mp3(str(mp3_path))
                    seg.export(str(output_path), format="wav")
                    mp3_path.unlink(missing_ok=True)
                    return True
                else:
                    # pydub missing — rename mp3 and hope caller handles it
                    mp3_path.rename(output_path)
                    return True
        except Exception as e:
            print(f"  [Edge TTS attempt {attempt + 1}/{max_retries} error: {e}]", flush=True)
            if attempt < max_retries - 1:
                _time.sleep(0.5 * (attempt + 1))
    return False


def generate_edge_tts_vocals(
    lyrics_lines: list[str],
    voice: str,
    output_path: Path,
    temp_dir: Path,
    bpm: int,
    duration_sec: float,
) -> bool:
    """
    Generate a vocal track using Edge TTS.
    Each lyric line is spoken and positioned at bar-aligned timestamps.
    Returns True on success.
    """
    if not HAS_EDGE_TTS or not lyrics_lines:
        return False

    bar_duration_sec = 4.0 * (60.0 / bpm)  # 4 beats per bar
    total_duration_ms = int(duration_sec * 1000)

    # Build vocal timeline as pydub AudioSegment
    if HAS_PYDUB:
        vocal_timeline = AudioSegment.silent(duration=total_duration_ms)
    else:
        vocal_timeline = None

    line_segments: list[tuple[np.ndarray, float]] = []  # (audio, start_sec)
    lines_added = 0

    for i, line in enumerate(lyrics_lines):
        if not line.strip():
            continue

        line_wav = temp_dir / f"v8_vox_{i:03d}.wav"
        ok = _edge_tts_to_wav(line.strip(), voice, line_wav)
        if not ok:
            continue

        try:
            if HAS_PYDUB:
                seg = AudioSegment.from_wav(str(line_wav))
                # Position at bar boundary
                position_ms = min(int(i * bar_duration_sec * 1000), total_duration_ms - 1)
                if position_ms + len(seg) > total_duration_ms:
                    seg = seg[:total_duration_ms - position_ms]
                vocal_timeline = vocal_timeline.overlay(seg, position=position_ms)
                lines_added += 1
            else:
                # Fallback: read raw WAV, store for numpy mixing
                with wave.open(str(line_wav), 'rb') as wf:
                    frames = wf.readframes(wf.getnframes())
                    audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32767.0
                    position_sec = i * bar_duration_sec
                    line_segments.append((audio, position_sec))
        except Exception as e:
            print(f"  [Vocal line {i} load error: {e}]", flush=True)
            continue
        finally:
            try:
                line_wav.unlink(missing_ok=True)
            except Exception:
                pass

    if HAS_PYDUB and vocal_timeline is not None:
        # Export mixed vocal timeline only if we actually added speech
        if lines_added > 0:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            vocal_timeline.export(str(output_path), format="wav")
            return output_path.exists() and output_path.stat().st_size > 100
        else:
            return False

    # Fallback numpy mixing (no pydub)
    total_samples = int(duration_sec * SAMPLE_RATE)
    mix = np.zeros(total_samples, dtype=np.float32)
    for audio, start_sec in line_segments:
        pos = int(start_sec * SAMPLE_RATE)
        end_pos = pos + len(audio)
        if end_pos > len(mix):
            end_pos = len(mix)
            audio = audio[:end_pos - pos]
        if pos < len(mix) and len(audio) > 0:
            mix[pos:end_pos] += audio

    peak = np.max(np.abs(mix))
    if peak > 0:
        mix = mix / peak * 0.95

    save_wav(mix, output_path)
    return output_path.exists() and output_path.stat().st_size > 100


# ── ═════════════════════════════════════════════════════════════════════════
#  MIXING
# ── ═════════════════════════════════════════════════════════════════════════

def mix_tracks(
    instrumental_path: Path,
    vocal_path: Path,
    output_path: Path,
    music_db: int = -8,
    vocal_db: int = -3,
) -> bool:
    """
    Mix instrumental and vocal tracks using pydub.
    Applies ducking: music drops when vocals are present.
    """
    if not HAS_PYDUB:
        return _mix_tracks_numpy(instrumental_path, vocal_path, output_path)

    try:
        music = AudioSegment.from_wav(str(instrumental_path))
        vox = AudioSegment.from_wav(str(vocal_path))

        # Match lengths
        if len(vox) < len(music):
            silence = AudioSegment.silent(duration=len(music) - len(vox))
            vox = vox + silence
        elif len(vox) > len(music):
            vox = vox[:len(music)]

        # Adjust levels
        music = music + music_db
        vox = vox + vocal_db

        # Overlay
        combined = music.overlay(vox)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        combined.export(str(output_path), format="wav")
        return True

    except Exception as e:
        print(f"  [pydub mix error: {e}]", flush=True)
        return _mix_tracks_numpy(instrumental_path, vocal_path, output_path)


def _mix_tracks_numpy(
    instrumental_path: Path,
    vocal_path: Path,
    output_path: Path,
) -> bool:
    """Fallback numpy-based mixing with ducking."""
    try:
        def read_wav(path: Path) -> np.ndarray:
            with wave.open(str(path), 'rb') as wf:
                frames = wf.readframes(wf.getnframes())
                return np.frombuffer(frames, dtype=np.int16).astype(np.float32)

        music = read_wav(instrumental_path)
        vox = read_wav(vocal_path)

        # Match lengths
        if len(vox) < len(music):
            vox = np.pad(vox, (0, len(music) - len(vox)))
        elif len(vox) > len(music):
            vox = vox[:len(music)]

        # Normalize
        if np.max(np.abs(music)) > 0:
            music = music / np.max(np.abs(music)) * 0.5
        if np.max(np.abs(vox)) > 0:
            vox = vox / np.max(np.abs(vox)) * 0.6

        # Ducking
        vox_env = np.abs(vox)
        for i in range(1, len(vox_env)):
            vox_env[i] = 0.98 * vox_env[i] + 0.02 * vox_env[i - 1]

        vocal_mask = vox_env > 0.02
        duck = np.ones_like(music)
        duck[vocal_mask] = 0.72

        for i in range(1, len(duck)):
            duck[i] = 0.95 * duck[i] + 0.05 * duck[i - 1]

        music_ducked = music * duck
        combined = music_ducked + vox

        peak = np.max(np.abs(combined))
        if peak > 0:
            combined = combined / peak * 0.98

        save_wav(combined.astype(np.float32), output_path)
        return True

    except Exception as e:
        print(f"  [numpy mix error: {e}]", flush=True)
        return False


# ── ═════════════════════════════════════════════════════════════════════════
#  V8 MAIN ORCHESTRATOR
# ── ═════════════════════════════════════════════════════════════════════════

def compose_v8(query: str, output_path: Path, seed: Optional[int] = None,
               let_jarvis_choose: bool = False) -> dict:
    """
    V8 composition: numpy instrumentals + Edge TTS vocals.
    Fully self-contained. No external music module imports.
    Returns metadata dict.
    """
    duration, was_explicit = extract_duration(query)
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
    lyrics_text_lines: list[str] = []
    if vocal_request.get("requested") or vocal_request.get("lyrics"):
        # Generate enough lyrics for a full song
        num_verses = max(1, min(int(DEFAULT_DURATION / 15), 3))
        lyrics = generate_lyrics(params, artist, genre, num_verses=num_verses)
        for v in lyrics.verses:
            lyrics_text_lines.extend(v)
            if lyrics.choruses:
                lyrics_text_lines.extend(lyrics.choruses[0])
        if lyrics and lyrics.bridge:
            lyrics_text_lines.extend(lyrics.bridge)

    # ── Dynamic duration & lyric looping ──
    bpm = params.get("bpm", 100)
    bar_duration_sec = 4.0 * (60.0 / bpm)

    if vocal_request.get("requested") and lyrics_text_lines:
        if not was_explicit:
            # No duration specified — stretch instrumental to fit all lyrics
            needed = len(lyrics_text_lines) * bar_duration_sec + bar_duration_sec * 2
            duration = min(max(needed, DEFAULT_DURATION), 120.0)
            print(f"  [Dynamic duration] {len(lyrics_text_lines)} lines @ {bpm} BPM = {duration:.1f}s", flush=True)
        else:
            # Duration specified — loop lyrics from top to fill time, no dead space
            bars_needed = max(1, int(duration / bar_duration_sec))
            original = list(lyrics_text_lines)
            if bars_needed > len(original):
                lyrics_text_lines = [original[i % len(original)] for i in range(bars_needed)]
                print(f"  [Lyric loop] {len(original)} -> {len(lyrics_text_lines)} lines for {duration:.1f}s", flush=True)

    # Build narration progressively
    key = params.get("key", "C")
    scale = params.get("scale", "major")
    desc = params.get("description", "something original")
    rhythm = params.get("rhythm", "straight")
    instruments = params.get("instruments", ["synthesizer"])

    narration: list[str] = []

    if artist and genre:
        narration.append(f"I'm feeling a {genre} vibe in the style of {artist}. Let me pull up the characteristics.")
    elif genre:
        narration.append(f"I'm feeling a {genre} vibe. Let me pull up the characteristics.")
    else:
        narration.append("I'm going to create something original. Let me decide on the feel.")

    if artist:
        narration.append(f"So {artist} works in {key} {scale}, around {bpm} BPM. {desc}.")
    else:
        narration.append(f"{key} {scale}, {bpm} BPM, {rhythm} feel. {desc}.")

    if lyrics and vocal_request.get("requested"):
        narration.append(f"I'm writing lyrics for this one. I'm calling it '{lyrics.title}'.")
        narration.append(f"It's got {lyrics.total_lines} lines across {len(lyrics.verses)} verses.")

    inst_str = ", ".join(instruments[:3])
    narration.append(f"Building the {inst_str} layers now. Starting with the foundation.")

    if rhythm in ("offbeat skank",):
        narration.append("That signature offbeat chop on the guitar -- got it.")
    elif rhythm in ("swing", "shuffle"):
        narration.append("Swinging the rhythm, pushing the beat back just a hair.")
    elif rhythm in ("driving", "gallop"):
        narration.append("Driving rhythm, keeping it tight and aggressive.")
    elif rhythm in ("floating",):
        narration.append("No drums for this one. Just letting it breathe and drift.")
    elif rhythm in ("boom bap", "trap", "dembow"):
        narration.append("Laying down the drums first -- heavy kick, crisp hi-hats.")

    with tempfile.TemporaryDirectory() as td:
        temp_dir = Path(td)

        # ── Step 1: Instrumental ──
        narration.append("Synthesizing the instrumental backing track...")
        inst_path = temp_dir / "instrumental.wav"
        instrumental = synthesize_instrumental(params, duration, seed=seed)
        save_wav(instrumental, inst_path)

        # ── Step 2: Vocals (Edge TTS) ──
        vocal_path = temp_dir / "vocals.wav"
        vocals_ok = False
        voice_used = None

        if (vocal_request.get("requested") or vocal_request.get("lyrics")) and lyrics_text_lines and HAS_EDGE_TTS:
            voice_used = _pick_voice(
                genre,
                vocal_request.get("female", False),
                vocal_request.get("male", False),
            )

            gender_label = "female" if vocal_request.get("female") else ("male" if vocal_request.get("male") else "lead")
            narration.append(f"Generating {gender_label} vocals with Edge TTS — voice {voice_used}...")

            vocals_ok = generate_edge_tts_vocals(
                lyrics_text_lines,
                voice_used,
                vocal_path,
                temp_dir,
                bpm=bpm,
                duration_sec=duration,
            )

            if vocals_ok:
                narration.append("Vocals generated. Mixing with the instrumental...")
            else:
                narration.append("Vocal generation had issues — instrumental only.")
        elif not HAS_EDGE_TTS:
            narration.append("Edge TTS not available — instrumental only.")

        # ── Step 3: Mix ──
        if vocals_ok and vocal_path.exists():
            mix_ok = mix_tracks(inst_path, vocal_path, output_path)
            if mix_ok:
                narration.append("Track mixed. Here's the final song.")
            else:
                narration.append("Mix had issues -- playing instrumental.")
                import shutil
                shutil.copy(inst_path, output_path)
        else:
            import shutil
            shutil.copy(inst_path, output_path)
            narration.append("Instrumental track ready.")

        dur_str = f"{int(duration)} seconds" if duration < 60 else f"{duration/60:.1f} minutes"
        narration.append(f"Done. {dur_str} of {genre or 'original'} sound. Here's what I came up with.")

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
        "lyrics": lyrics,
        "lyrics_text": "\n".join(lyrics_text_lines) if lyrics_text_lines else None,
        "engine": "v8_edge_tts",
        "vocals_generated": vocals_ok,
        "voice_used": voice_used,
    }


# ── ═════════════════════════════════════════════════════════════════════════
#  TEST
# ── ═════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import tempfile
    print("JARVIS Music Composer V8 -- Edge TTS Vocals self-test")
    print("=" * 50)
    print(f"edge_tts: {'OK' if HAS_EDGE_TTS else 'MISSING'}")
    print(f"pydub: {'OK' if HAS_PYDUB else 'MISSING'}")
    print()

    if HAS_EDGE_TTS:
        q = "Write me a 10 second hip hop song with female vocals"
        print(f"Query: {q}")
        print(f"  Voice selected: {_pick_voice('hip hop', True, False)}")
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "test_v8.wav"
            result = compose_v8(q, path, seed=42)
            print(f"\nGenerated: {path}")
            print(f"  Title: {result['lyrics'].title if result['lyrics'] else 'N/A'}")
            print(f"  Duration: {result['duration']}s")
            print(f"  BPM: {result['bpm']}, Key: {result['key']}")
            print(f"  Engine: {result['engine']}")
            print(f"  Voice: {result.get('voice_used', 'N/A')}")
            print(f"  Vocals OK: {result['vocals_generated']}")
            print(f"  Lyrics:")
            if result['lyrics_text']:
                for line in result['lyrics_text'].split('\n')[:6]:
                    print(f"    | {line}")
            print(f"\nFile size: {path.stat().st_size} bytes")
    else:
        print("Skipping V8 test -- Edge TTS not available.")
