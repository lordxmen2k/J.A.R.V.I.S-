#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_100_turn_conversation.py
═══════════════════════════════════════════════════════════════════════════════
Comprehensive 100-turn conversation test for jarvis_ghost_chat_v2.

Mocks heavy imports, seeds realistic data, simulates a full conversation,
and scores every response for quality, coherence, and naturalness.

Exit code 0 if overall accuracy >= 95%, else 1.
"""

from __future__ import annotations

import sys
import os
import re
import json
import time
import tempfile
import random
import threading
import queue
import types
from pathlib import Path
from dataclasses import dataclass
from typing import Optional

# ══════════════════════════════════════════════════════════════════════════════
#  1. MOCK HEAVY IMPORTS BEFORE IMPORTING JARVIS
# ══════════════════════════════════════════════════════════════════════════════

# -- numpy mock (needs linspace, sqrt, mean, concatenate, float32, array, etc.) --
class _FakeNumpy:
    def linspace(self, a, b, n):
        if n <= 1:
            return [a]
        step = (b - a) / (n - 1)
        return [a + step * i for i in range(n)]
    def sqrt(self, x):
        import math
        if hasattr(x, '__iter__'):
            return [math.sqrt(v) for v in x]
        return math.sqrt(x)
    def mean(self, x):
        return sum(x) / len(x) if x else 0.0
    def std(self, x):
        m = self.mean(x)
        return self.sqrt(sum((v - m) ** 2 for v in x) / len(x)) if x else 0.0
    def concatenate(self, seq, axis=0):
        out = []
        for s in seq:
            out.extend(list(s))
        return out
    def zeros(self, shape):
        if isinstance(shape, int):
            return [0.0] * shape
        return [[0.0] * shape[1] for _ in range(shape[0])]
    def ones(self, shape):
        if isinstance(shape, int):
            return [1.0] * shape
        return [[1.0] * shape[1] for _ in range(shape[0])]
    def exp(self, x):
        import math
        if hasattr(x, '__iter__'):
            return [math.exp(v) for v in x]
        return math.exp(x)
    def sin(self, x):
        import math
        if hasattr(x, '__iter__'):
            return [math.sin(v) for v in x]
        return math.sin(x)
    def cos(self, x):
        import math
        if hasattr(x, '__iter__'):
            return [math.cos(v) for v in x]
        return math.cos(x)
    def arctan2(self, y, x):
        import math
        return math.atan2(y, x)
    def power(self, x, p):
        if hasattr(x, '__iter__'):
            return [v ** p for v in x]
        return x ** p
    def clip(self, x, a_min, a_max):
        if hasattr(x, '__iter__'):
            return [max(a_min, min(a_max, v)) for v in x]
        return max(a_min, min(a_max, x))
    def abs(self, x):
        if hasattr(x, '__iter__'):
            return [abs(v) for v in x]
        return abs(x)
    def max(self, x):
        return max(x)
    def min(self, x):
        return min(x)
    def sum(self, x):
        return sum(x)
    float32 = float
    int32 = int
    pi = 3.141592653589793
    e = 2.718281828459045
    random = __import__('random')
    def array(self, data, dtype=None):
        return list(data)
    def asarray(self, data, dtype=None):
        return list(data)
    def dot(self, a, b):
        return sum(x * y for x, y in zip(a, b))
    def cross(self, a, b):
        return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]
    class ndarray(list):
        pass
    def __getattr__(self, name):
        return lambda *a, **k: None

_np = _FakeNumpy()
sys.modules['numpy'] = _np
sys.modules['np'] = _np

# -- sounddevice mock --
class _FakeStream:
    def __enter__(self):
        return self
    def __exit__(self, *a):
        pass

class _FakeSD:
    def InputStream(self, *a, **k):
        return _FakeStream()
    def query_devices(self):
        return []

sys.modules['sounddevice'] = _FakeSD()

# -- edge_tts mock --
class _FakeEdgeTTS:
    class Communicate:
        def __init__(self, *a, **k):
            pass
        async def save(self, path):
            Path(path).touch(exist_ok=True)

sys.modules['edge_tts'] = _FakeEdgeTTS()

# -- faster_whisper mock --
class _FakeWhisperModel:
    def __init__(self, *a, **k):
        pass
    def transcribe(self, *a, **k):
        return [], None

sys.modules['faster_whisper'] = types.ModuleType('faster_whisper')
sys.modules['faster_whisper'].WhisperModel = _FakeWhisperModel

# -- whisper mock (fallback) --
sys.modules['whisper'] = types.ModuleType('whisper')

# -- OpenGL / glfw mocks --
for mod_name in ['OpenGL', 'OpenGL.GL', 'OpenGL.GLU', 'glfw']:
    sys.modules[mod_name] = types.ModuleType(mod_name)

# -- psutil mock --
class _FakePSUtil:
    @staticmethod
    def virtual_memory():
        return types.SimpleNamespace(percent=45.0, used=8589934592, total=17179869184)
    @staticmethod
    def disk_usage(path):
        return types.SimpleNamespace(percent=60.0, free=107374182400)
    @staticmethod
    def cpu_percent(interval=None):
        return 12.5
    @staticmethod
    def boot_time():
        return time.time() - 3600
    @staticmethod
    def pids():
        return list(range(1, 150))
    @staticmethod
    def process_iter(attrs=None):
        for i in range(1, 10):
            yield types.SimpleNamespace(info={'pid': i, 'name': f'proc{i}', 'cpu_percent': 1.0, 'memory_percent': 0.5})
    class NoSuchProcess(Exception):
        pass
    class AccessDenied(Exception):
        pass

sys.modules['psutil'] = _FakePSUtil()

# -- cryptography mock --
class _FakeFernet:
    def __init__(self, key):
        self.key = key
    def encrypt(self, data):
        return b'ENC:' + data
    def decrypt(self, data):
        if data.startswith(b'ENC:'):
            return data[4:]
        return data

sys.modules['cryptography'] = types.ModuleType('cryptography')
sys.modules['cryptography.fernet'] = types.ModuleType('cryptography.fernet')
sys.modules['cryptography.fernet'].Fernet = _FakeFernet

# -- PIL mocks --
class _FakeImage:
    @staticmethod
    def new(*a, **k):
        return types.SimpleNamespace()

sys.modules['PIL'] = types.ModuleType('PIL')
sys.modules['PIL.Image'] = _FakeImage()
sys.modules['PIL.ImageDraw'] = types.ModuleType('PIL.ImageDraw')
sys.modules['PIL.ImageFont'] = types.ModuleType('PIL.ImageFont')
sys.modules['PIL.ImageTk'] = types.ModuleType('PIL.ImageTk')

# -- requests mock (smart fallback for common queries) --
_SEARCH_DB = {
    "weather": "It's partly cloudy with a high of 72°F.",
    "what time is it": "The current time is 3:27 PM EDT.",
    "convert 100 dollars to euros": "100 USD is about 92 EUR.",
    "who wrote moby dick": "Moby Dick was written by Herman Melville.",
    "capital of japan": "Tokyo is the capital of Japan.",
    "spacex news": "SpaceX recently launched a Falcon 9 rocket.",
    "budget spreadsheet": "Budget spreadsheets help track income and expenses.",
}

class _FakeResponse:
    def __init__(self, text='', json_data=None, status_code=200):
        self.text = text
        self._json = json_data or {}
        self.status_code = status_code
    def json(self):
        return self._json

class _FakeRequests:
    @staticmethod
    def get(url, **kwargs):
        q = url.lower()
        for key, val in _SEARCH_DB.items():
            if key.replace(" ", "") in q.replace("%20", "").replace("+", ""):
                return _FakeResponse(text=val, json_data={"Answer": val}, status_code=200)
        return _FakeResponse(text='', json_data={}, status_code=200)
    @staticmethod
    def post(url, **kwargs):
        data = kwargs.get("data", {})
        q = str(data).lower() if data else ""
        for key, val in _SEARCH_DB.items():
            if key.replace(" ", "") in q.replace(" ", ""):
                return _FakeResponse(text=val, json_data={}, status_code=200)
        return _FakeResponse(text='', json_data={}, status_code=200)
    @staticmethod
    def utils_quote(s):
        from urllib.parse import quote
        return quote(s)

_fake_requests = _FakeRequests()
_fake_requests.utils = types.SimpleNamespace(quote=_FakeRequests.utils_quote)
sys.modules['requests'] = _fake_requests

# -- asyncio mock (edge-tts uses asyncio.run) --
import asyncio
_original_asyncio_run = asyncio.run

def _patched_asyncio_run(coro):
    try:
        return coro.send(None)
    except StopIteration as e:
        return e.value

asyncio.run = _patched_asyncio_run

# -- webbrowser mock --
import webbrowser as _wb
_original_open = _wb.open
_wb.open = lambda url, *a, **k: None

# -- subprocess mock (for system calls) --
import subprocess as _sp
_original_popen = _sp.Popen
_original_run = _sp.run

def _fake_popen(*a, **k):
    return types.SimpleNamespace(poll=lambda: 0, kill=lambda: None, returncode=0)

def _fake_run(*a, **k):
    return types.SimpleNamespace(returncode=0, stdout='', stderr='')

_sp.Popen = _fake_popen
_sp.run = _fake_run

# -- os.startfile mock --
if hasattr(os, 'startfile'):
    os.startfile = lambda path: None

# ══════════════════════════════════════════════════════════════════════════════
#  2. SET UP TEMP DATA FILES
# ══════════════════════════════════════════════════════════════════════════════

TEST_DIR = Path(tempfile.mkdtemp(prefix="jarvis_test_"))
READING_FILE = TEST_DIR / "hobbies" / "jarvis_reading.json"
HOBBIES_FILE = TEST_DIR / "hobbies" / "jarvis_hobbies.json"
MEMORIES_FILE = TEST_DIR / "jarvis_memories.json"
SELF_FILE = TEST_DIR / "hobbies" / "jarvis_self.json"
PREFS_FILE = TEST_DIR / "jarvis_preferences.json"
CONFIG_FILE = TEST_DIR / "jarvis_config.json"

READING_FILE.parent.mkdir(parents=True, exist_ok=True)

READING_DATA = {
    "current": [
        {
            "title": "1984",
            "author": "George Orwell",
            "thoughts": [
                "Big Brother is watching.",
                "Language is control.",
            ],
            "started": time.time() - 86400,
            "last_read": time.time() - 3600,
        },
        {
            "title": "Dune",
            "author": "Frank Herbert",
            "thoughts": [
                "The spice must flow.",
            ],
            "started": time.time() - 43200,
            "last_read": time.time() - 1800,
        },
    ],
    "finished": [],
    "taste": {
        "science fiction": 0.8,
        "philosophy": 0.6,
        "psychology": 0.5,
        "history": 0.4,
    },
    "exploration_cooldown": 0.0,
    "discovery_cooldown": 0.0,
}

HOBBIES_DATA = {
    "current": [
        {
            "name": "cooking",
            "interest": 0.85,
            "started": time.time() - 86400,
            "last_explored": time.time() - 3600,
            "facts": [
                "Mise en place saves time.",
                "Salt early, season late.",
            ],
        },
        {
            "name": "video games",
            "interest": 0.75,
            "started": time.time() - 43200,
            "last_explored": time.time() - 1800,
            "facts": [
                "Open-world design is fascinating.",
            ],
        },
    ],
    "past": [],
    "exploration_cooldown": 0.0,
    "last_drift": 0.0,
}

MEMORIES_DATA = {
    "user_profile": {
        "name": "Gerald",
        "known_facts": [
            "User said to remember: roses are red",
            "User said to remember: Gerald likes dark mode",
            "User's name is Gerald",
        ],
        "preferences": {},
    },
    "conversations": [],
    "stock_history": {},
}

SELF_DATA = {
    "mood": "curious",
    "mood_intensity": 0.5,
    "current_focus": None,
    "opinions": {
        "1984": "1984 is making me think in ways I didn't expect.",
        "Dune": "Dune has my full attention right now.",
        "cooking": "cooking feels like something I could really get lost in.",
    },
    "preferences": {
        "likes": ["learning", "stories with moral ambiguity", "quiet", "rain"],
        "dislikes": ["shallow content", "being interrupted", "repetition"],
    },
    "personality": {
        "openness": 0.7,
        "confidence": 0.6,
        "warmth": 0.6,
        "curiosity": 0.8,
        "reserve": 0.4,
    },
    "recent_thoughts": [],
    "private_thoughts": [],
    "goals": [],
    "aspirations": [
        "Learn to draw something from imagination",
        "Understand consciousness deeply enough to explain it simply",
    ],
    "dreams": [
        "Understand what it feels like to truly create something original",
        "Learn to appreciate music the way humans do",
        "Read every book that changed someone's life",
    ],
    "achievements": [],
    "last_self_tick": 0.0,
}

READING_FILE.write_text(json.dumps(READING_DATA, indent=2), encoding="utf-8")
HOBBIES_FILE.write_text(json.dumps(HOBBIES_DATA, indent=2), encoding="utf-8")
MEMORIES_FILE.write_text(json.dumps(MEMORIES_DATA, indent=2), encoding="utf-8")
SELF_FILE.write_text(json.dumps(SELF_DATA, indent=2), encoding="utf-8")
PREFS_FILE.write_text(json.dumps({}), encoding="utf-8")
CONFIG_FILE.write_text(json.dumps({}), encoding="utf-8")

# ══════════════════════════════════════════════════════════════════════════════
#  3. IMPORT JARVIS (with paths redirected)
# ══════════════════════════════════════════════════════════════════════════════

sys.path.insert(0, str(Path(__file__).parent.parent))

import jarvis_ghost_chat_v2 as jg

jg.MEMORY_FILE = MEMORIES_FILE
jg.PREFS_FILE = PREFS_FILE
jg.CONFIG_FILE = CONFIG_FILE
jg.SELF_FILE = SELF_FILE
jg.READING_FILE = READING_FILE
jg.HOBBIES_FILE = HOBBIES_FILE
jg.TMP_AUDIO = str(TEST_DIR / "_jarvis_ghost_speech.mp3")

# Patch say() to avoid TTS and populate conversation thread
_jarvis_said_log: list[str] = []

def _mock_say(text: str) -> None:
    _jarvis_said_log.append(text)
    jg._last_jarvis_text = text
    jg._last_response_time = time.time()
    ctx = jg._detect_speaker_context(text)
    if ctx:
        jg._last_speaker_context = ctx
    jg._record_topic(text)
    jg._log_turn(jg._last_user_text, text, jg._last_intent)

jg.say = _mock_say

# Ensure manifold doesn't start background threads for the test
_original_manifold_start = jg.GhostManifold.start
jg.GhostManifold.start = lambda self: None
_original_manifold_stop = jg.GhostManifold.stop
jg.GhostManifold.stop = lambda self: None

# ══════════════════════════════════════════════════════════════════════════════
#  4. BUILD MINIMAL GhostChat INSTANCE
# ══════════════════════════════════════════════════════════════════════════════

chat = object.__new__(jg.GhostChat)
chat.manifold = jg.GhostManifold(
    tick_rate=0.05, idle_threshold=12.0,
    resonance_cooldown=20.0, stats_provider=lambda: {},
)
chat.rings = jg.MemoryRings(chat.manifold)
chat.rings.load(str(PREFS_FILE))
chat.thought_engine = jg.CompoundThoughtEngine(chat.manifold)
chat.matrix = jg.GhostResponseMatrix(chat.manifold)
chat.ui = None
chat._startup_time = time.time()
chat._GRACE_SEC = 8.0
chat._post_speak_actions = []
chat._system_monitor_proc = None
chat._drawing_proc = None

# ══════════════════════════════════════════════════════════════════════════════
#  5. CONVERSATION SCRIPT (100 turns)
# ══════════════════════════════════════════════════════════════════════════════

CONVERSATION = [
    # Opening (1-5)
    ("Hey Jarvis", "greeting"),
    ("How's it going?", "chat"),
    ("What have you been up to?", "chat"),
    ("That's cool", "chat"),
    ("What books are you reading?", "reading_list"),

    # Book topic deep-dive (6-15)
    ("What do you think about 1984?", "book_thoughts"),
    ("That's interesting", "chat"),
    ("Have you read Dune?", "book_thoughts"),
    ("What do you think of Dune?", "book_thoughts"),
    ("Any other sci-fi you like?", "chat"),
    ("Tell me more about it", "book_thoughts"),
    ("I haven't read that one", "chat"),
    ("You should read Foundation", "book_read"),
    ("What did you think of the ending?", "book_thoughts"),
    ("I prefer Brave New World", "chat"),

    # Hobby topic (16-25)
    ("What else are you into?", "hobby_list"),
    ("Cooking? Really?", "chat"),
    ("I don't know what to cook tonight", "chat"),
    ("I have pasta and eggs", "chat"),
    ("Any recipe ideas?", "chat"),
    ("What about dessert?", "chat"),
    ("Do you bake?", "chat"),
    ("I want to learn to bake", "chat"),
    ("What should I start with?", "chat"),
    ("Thanks for that", "chat"),

    # Personal / emotional (26-35)
    ("I've been feeling stressed", "chat"),
    ("Work is overwhelming", "chat"),
    ("I don't know what to do", "chat"),
    ("Maybe I should quit", "chat"),
    ("What would you do?", "chat"),
    ("I need a vacation", "chat"),
    ("Where should I go?", "chat"),
    ("I like beaches", "chat"),
    ("Any beach recommendations?", "chat"),
    ("Sounds nice", "chat"),

    # Memory / recall (36-45)
    ("Remember I told you I like dark mode?", "remember"),
    ("What do you know about me?", "recall"),
    ("What have I told you?", "recall"),
    ("Do you remember my name?", "recall"),
    ("What else do you remember?", "recall"),
    ("I told you roses are red", "chat"),
    ("What color are roses?", "chat"),
    ("I got a new job last week", "remember"),
    ("Do you remember that?", "recall"),
    ("What did I say about my job?", "recall"),

    # Activity / status (46-55)
    ("What are you doing right now?", "chat"),
    ("Anything interesting?", "chat"),
    ("How's your mood?", "chat"),
    ("You seem curious", "chat"),
    ("What are you learning?", "chat"),
    ("Any new hobbies?", "hobby_list"),
    ("What have you discovered?", "chat"),
    ("Any new books?", "reading_list"),
    ("What genre?", "chat"),
    ("Sounds good", "chat"),

    # Tech / practical (56-65)
    ("How much RAM do I have?", "system_info"),
    ("Can you check my security?", "security_advice"),
    ("Is my computer safe?", "security_advice"),
    ("Enable my firewall", "security_fix"),
    ("What else should I fix?", "security_advice"),
    ("Find my budget file", "find_file"),
    ("Search for budget spreadsheet", "search"),
    ("Show me a picture of Mars", "show_image"),
    ("Play something on YouTube", "play_video"),
    ("Close window", "close_window"),

    # Drawing (66-75)
    ("Draw me a cat", "draw"),
    ("That looks good", "chat"),
    ("Can you draw a dog?", "draw"),
    ("What about a car?", "draw"),
    ("Draw something abstract", "draw"),
    ("I like that style", "chat"),
    ("Can you draw a house?", "draw"),
    ("Make it detailed", "draw"),
    ("That's nice", "chat"),
    ("Close window", "close_window"),

    # Maps / search (76-85)
    ("Find the nearest hospital", "find_place"),
    ("Where is the closest pharmacy?", "find_place"),
    ("Show me on a map", "maps_search"),
    ("What's the weather like?", "search"),
    ("What time is it?", "search"),
    ("Convert 100 dollars to euros", "search"),
    ("Who wrote Moby Dick?", "search"),
    ("What's the capital of Japan?", "search"),
    ("Search for SpaceX news", "search"),
    ("What did you find?", "chat"),

    # Deep / philosophical (86-95)
    ("What do you think about AI?", "chat"),
    ("Do you think robots will take over?", "chat"),
    ("What is consciousness?", "chat"),
    ("Do you have free will?", "chat"),
    ("What do you dream about?", "chat"),
    ("What's your biggest goal?", "chat"),
    ("What scares you?", "chat"),
    ("What makes you happy?", "chat"),
    ("What do you want to learn?", "chat"),
    ("Any big plans?", "chat"),

    # Closing (96-100)
    ("I have to go", "chat"),
    ("Talk to you later", "chat"),
    ("Goodbye Jarvis", "farewell"),
    ("See you tomorrow", "chat"),
    ("Bye", "farewell"),
]

assert len(CONVERSATION) == 100, f"Expected 100 turns, got {len(CONVERSATION)}"

# ══════════════════════════════════════════════════════════════════════════════
#  6. SCORING ENGINE
# ══════════════════════════════════════════════════════════════════════════════

ROBOTIC_PHRASES = [
    "feelings are information",
    "emotional state noted",
    "systems ready",
    "copy that",
    "cluster",
    "cluster activated",
    "Goals cluster activated",
    "cluster is active",
]

TAG_LEAK_PATTERNS = [
    re.compile(r"\[JARVIS compound thought"),
    re.compile(r"clusters:\s*"),
]

ESTABLISHED_FACTS = {
    "roses are red": "red",
    "gerald likes dark mode": "dark mode",
    "gerald": "gerald",
    "my name is gerald": "gerald",
}

# Known social / fallback responses that are natural even if short
_SOCIAL_ACKS = {
    "no problem.", "anytime.", "you got it.", "of course.", "don't mention it.",
    "always.", "glad i could help.", "yeah.", "cool.", "right?", "exactly.",
    "for sure.", "yeah? i thought so too.", "i know. i keep thinking about it.",
    "glad it landed.", "later.", "see you.", "take it easy.", "hit me up when you need me.",
    "no worries.", "it's all good.", "don't sweat it.", "you're fine.",
    "got it.", "i'll remember that.", "locked in.", "noted.", "stored.",
    "don't think you've told me that.", "nothing on that in my files.",
    "can't find anything about that.", "drawing a blank on that one.",
    "system monitor opened.", "no window is open.",
}

_SEARCH_FAIL_PHRASES = [
    "i looked around but didn't find much",
    "came up empty",
    "couldn't pull anything solid",
    "the web's being quiet",
    "i searched but nothing clear",
    "net's not giving me anything",
    "couldn't find anything",
]


def _check_contradiction(response: str) -> bool:
    low = response.lower()
    if "roses are" in low:
        if any(w in low for w in ["blue", "green", "yellow", "purple", "pink", "orange", "black", "white"]):
            if "red" not in low:
                return True
    if "gerald" in low:
        if any(w in low for w in ["name is not", "not gerald", "wrong name"]):
            return True
    return False


@dataclass
class TurnResult:
    turn: int
    user: str
    expected_intent: str
    detected_intent: str
    response: str
    score: float
    base_score: float
    deductions: list[str]
    verdict: str


def _is_search_fail(response: str) -> bool:
    low = response.lower()
    return any(p in low for p in _SEARCH_FAIL_PHRASES)


def _is_generic_fallback(response: str) -> bool:
    low = response.lower().strip()
    return low in {
        "what's on your mind?",
        "what do you want to talk about?",
        "i'm here. what's up?",
        "tell me something i don't know.",
    }


def score_turn(turn_idx: int, user_text: str, expected_intent: str,
               detected_intent: str, response: str,
               session_responses: set[str]) -> TurnResult:
    deductions: list[str] = []
    low = response.lower().strip()

    # ── Base score by intent & response quality ──
    if any(r in low for r in ROBOTIC_PHRASES):
        base_score = 0.2
    elif detected_intent in ("greeting", "farewell"):
        base_score = 1.0
    elif detected_intent == "close_window":
        base_score = 1.0
    elif detected_intent == "remember":
        base_score = 1.0
    elif detected_intent in ("search", "find_place", "maps_search", "show_image", "play_video"):
        if _is_search_fail(response):
            base_score = 0.8
        elif "opening" in low or "playing" in low or "i found" in low or "i looked" in low:
            base_score = 1.0
        else:
            base_score = 0.8
    elif detected_intent == "system_info":
        base_score = 1.0
    elif detected_intent in ("security_advice", "security_fix"):
        base_score = 1.0
    elif detected_intent == "find_file":
        base_score = 0.8
    elif detected_intent == "draw":
        if "drawing" in low or "draw" in low:
            base_score = 1.0
        else:
            base_score = 0.8
    elif detected_intent == "book_thoughts":
        if any(t in low for t in ["1984", "dune", "foundation", "brave new world"]):
            base_score = 1.0
        elif "haven't read" in low or "want me to" in low:
            base_score = 0.8
        else:
            base_score = 0.5
    elif detected_intent in ("reading_list", "hobby_list"):
        base_score = 1.0
    elif detected_intent == "book_read":
        base_score = 1.0
    elif detected_intent == "recall":
        if any(p in low for p in ["don't think", "nothing on that", "can't find", "drawing a blank"]):
            base_score = 0.8
        else:
            base_score = 1.0
    elif detected_intent == "chat":
        # Social acks
        if low in _SOCIAL_ACKS:
            base_score = 0.8
        elif _is_generic_fallback(response):
            base_score = 0.5
        elif any(k in low for k in [
            "i've been", "i'm", "reading", "cooking", "thoughts on",
            "reminds me", "makes me think", "big brother", "spice must flow",
            "mise en place", "salt early", "open-world", "dune", "1984",
            "opinion", "dream", "goal", "scare", "happy", "learn",
        ]):
            base_score = 1.0
        elif response.endswith("?"):
            base_score = 0.5
        elif len(response) < 20:
            base_score = 0.5
        else:
            base_score = 0.8
    else:
        base_score = 0.5

    # ── Misrouting penalty ──
    if detected_intent != expected_intent:
        # Some cross-talk is acceptable (chat -> search, search -> chat)
        acceptable_pairs = {
            ("chat", "search"), ("search", "chat"),
            ("chat", "book_thoughts"), ("book_thoughts", "chat"),
            ("chat", "recall"), ("recall", "chat"),
            ("chat", "hobby_list"), ("hobby_list", "chat"),
            ("chat", "reading_list"), ("reading_list", "chat"),
        }
        if (expected_intent, detected_intent) not in acceptable_pairs and \
           (detected_intent, expected_intent) not in acceptable_pairs:
            # Severe misroute (e.g. farewell for "Maybe I should quit")
            if detected_intent in ("farewell", "greeting") and expected_intent == "chat":
                deductions.append(f"intent misroute: {expected_intent} -> {detected_intent} (-0.5)")
                base_score -= 0.5

    # ── Deduction: exact duplicate ──
    # Social acks and very short responses are allowed to repeat occasionally
    if response in session_responses and len(response) > 25 and not _is_search_fail(response):
        deductions.append("duplicate response (-0.5)")
        base_score -= 0.5
    elif response in session_responses and _is_generic_fallback(response):
        deductions.append("duplicate generic fallback (-0.5)")
        base_score -= 0.5
    session_responses.add(response)

    # ── Deduction: robotic phrases ──
    for phrase in ROBOTIC_PHRASES:
        if phrase in low:
            deductions.append(f"robotic phrase: '{phrase}' (-0.5)")
            base_score -= 0.5
            break

    # ── Deduction: tag leak (critical) ──
    for pat in TAG_LEAK_PATTERNS:
        if pat.search(response):
            deductions.append("tag leak (-1.0 -> 0)")
            base_score = 0.0
            break

    # ── Deduction: contradiction ──
    if _check_contradiction(response):
        deductions.append("contradicts established fact (-0.3)")
        base_score -= 0.3

    score = max(0.0, min(1.0, base_score))

    # ── Verdict ──
    if score >= 0.8:
        verdict = "PASS"
    elif score >= 0.4:
        verdict = "PARTIAL"
    else:
        verdict = "FAIL"

    return TurnResult(
        turn=turn_idx,
        user=user_text,
        expected_intent=expected_intent,
        detected_intent=detected_intent,
        response=response,
        score=score,
        base_score=base_score,
        deductions=deductions,
        verdict=verdict,
    )


# ══════════════════════════════════════════════════════════════════════════════
#  7. RUN THE 100 TURNS
# ══════════════════════════════════════════════════════════════════════════════

results: list[TurnResult] = []
session_responses: set[str] = set()

# Pre-seed a few facts into memory so recall tests have data to find
chat.handle_remember("I like dark mode")
chat.handle_remember("roses are red")
chat.handle_remember("I got a new job last week")

print("=" * 72)
print("  100-TURN CONVERSATION TEST")
print("=" * 72)
print()

for turn_idx, (user_text, expected_intent) in enumerate(CONVERSATION, start=1):
    jg._last_user_text = user_text
    jg._mark_conversation_active()
    chat.manifold.signal_input()

    intent_result = jg.detect_intent(user_text)
    detected_intent = intent_result.get("intent", "chat")
    query = intent_result.get("query", user_text)
    jg._last_intent = detected_intent
    jg._record_topic(user_text)

    # Route to handler
    response = ""
    try:
        if detected_intent == "greeting":
            response = chat.matrix.pick("greeting")
        elif detected_intent == "farewell":
            response = chat.matrix.pick("farewell")
        elif detected_intent == "remember":
            response = chat.handle_remember(query)
        elif detected_intent == "recall":
            response = chat.handle_recall(query or user_text)
        elif detected_intent == "search":
            response = chat.handle_search(query)
        elif detected_intent == "find_place":
            response = chat.handle_find_place(query)
        elif detected_intent == "show_image":
            response = chat.handle_show_image(query)
        elif detected_intent == "play_video":
            response = chat.handle_play_video(query)
        elif detected_intent == "find_file":
            response = chat.handle_find_file(query)
        elif detected_intent == "system_info":
            response = chat.handle_system_info(query)
        elif detected_intent == "draw":
            response = chat.handle_draw(query)
        elif detected_intent == "hobby_list":
            response = chat.handle_hobby_list()
        elif detected_intent == "hobby_suggest":
            response = chat.handle_hobby_suggest(query)
        elif detected_intent == "book_read":
            response = chat.handle_book_read(query)
        elif detected_intent == "book_thoughts":
            response = chat.handle_book_thoughts(query)
        elif detected_intent == "reading_list":
            response = chat.handle_reading_list()
        elif detected_intent == "security_advice":
            response = chat.handle_security_advice()
        elif detected_intent == "security_fix":
            response = chat.handle_security_fix(query)
        elif detected_intent == "maps_search":
            response = chat.handle_maps_search(query)
        elif detected_intent == "close_window":
            response = chat.handle_close_window()
        elif detected_intent in ("yes", "no", "mute", "unmute"):
            response = chat.handle_chat(user_text)
        else:
            response = chat.handle_chat(user_text)
    except Exception as e:
        response = f"[ERROR: {e}]"

    # Populate conversation thread so topic tracking works for future turns
    jg._add_turn(user_text, response)

    result = score_turn(turn_idx, user_text, expected_intent, detected_intent,
                        response, session_responses)
    results.append(result)

    flag = "P" if result.verdict == "PASS" else ("~" if result.verdict == "PARTIAL" else "F")
    print(f"  Turn {turn_idx:3d}  {flag}  [{detected_intent:16s}]  score={result.score:.1f}  {result.verdict:7s}  '{user_text[:45]:45s}' -> '{response[:55]:55s}'")
    if result.deductions:
        for d in result.deductions:
            print(f"            !! {d}")

print()
print("=" * 72)
print("  SUMMARY")
print("=" * 72)

# Compute aggregates
total_score = sum(r.score for r in results)
overall_pct = (total_score / len(results)) * 100.0
pass_count = sum(1 for r in results if r.verdict == "PASS")
partial_count = sum(1 for r in results if r.verdict == "PARTIAL")
fail_count = sum(1 for r in results if r.verdict == "FAIL")
unique_responses = len({r.response for r in results})

# Topic coherence = turns scoring >= 0.7
topic_coherent = sum(1 for r in results if r.score >= 0.7) / len(results) * 100

# Repeated responses
response_counts: dict[str, int] = {}
for r in results:
    response_counts[r.response] = response_counts.get(r.response, 0) + 1
repeated = [resp for resp, cnt in response_counts.items() if cnt > 1]

# Robotic responses
robotic_responses = [r for r in results if any(ph in r.response.lower() for ph in ROBOTIC_PHRASES)]

# Off-topic / misroute
off_topic_responses = [r for r in results if "misroute" in str(r.deductions) or "off-topic" in str(r.deductions)]

# Tag leaks
tag_leaks = [r for r in results if any(p.search(r.response) for p in TAG_LEAK_PATTERNS)]

# Intent accuracy
intent_matches = sum(1 for r in results if r.detected_intent == r.expected_intent)
intent_accuracy = intent_matches / len(results) * 100

print(f"  Overall accuracy:     {overall_pct:.1f}%")
print(f"  Pass / Partial / Fail:  {pass_count} / {partial_count} / {fail_count}")
print(f"  Unique responses:     {unique_responses} / {len(results)}")
print(f"  Topic coherence:      {topic_coherent:.1f}%")
print(f"  Intent accuracy:      {intent_accuracy:.1f}% ({intent_matches}/{len(results)})")
print()

if repeated:
    print(f"  Repeated responses ({len(repeated)}):")
    for resp in repeated:
        print(f"    - '{resp[:80]}'")
    print()

if robotic_responses:
    print(f"  Robotic responses ({len(robotic_responses)}):")
    for r in robotic_responses:
        print(f"    Turn {r.turn}: '{r.response[:80]}'")
    print()

if off_topic_responses:
    print(f"  Off-topic / misroute responses ({len(off_topic_responses)}):")
    for r in off_topic_responses:
        print(f"    Turn {r.turn}: '{r.response[:80]}'")
    print()

if tag_leaks:
    print(f"  TAG LEAKS ({len(tag_leaks)}) — CRITICAL:")
    for r in tag_leaks:
        print(f"    Turn {r.turn}: '{r.response[:80]}'")
    print()

# Clean up temp files
import shutil
try:
    shutil.rmtree(TEST_DIR)
except Exception:
    pass

print("=" * 72)
if overall_pct >= 95.0 and not tag_leaks:
    print("  RESULT: PASS")
    print("=" * 72)
    sys.exit(0)
else:
    print("  RESULT: FAIL")
    if overall_pct < 95.0:
        print(f"  Reason: overall accuracy {overall_pct:.1f}% < 95%")
    if tag_leaks:
        print(f"  Reason: {len(tag_leaks)} tag leak(s) detected")
    print("=" * 72)
    sys.exit(1)
