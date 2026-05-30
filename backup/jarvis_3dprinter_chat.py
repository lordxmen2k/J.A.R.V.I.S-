import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))


# ── Playwright availability check ────────────────────────────────────────────
_PLAYWRIGHT_AVAILABLE = False
try:
    import playwright
    from playwright.sync_api import sync_playwright
    _PLAYWRIGHT_AVAILABLE = True
except ImportError:
    print("  [WARNING: playwright not installed. Online search will not work.]", flush=True)
    print("  [Install: pip install playwright]", flush=True)
    print("  [Browser: python -m playwright install chromium]", flush=True)

# playwright-stealth is optional — plain playwright works for most sites
_stealth_func = None

# ═══════════════════════════════════════════════════════════════════════════════
#  JARVIS — Bambu Lab P1S Voice Assistant
#  Single-file edition  ·  jarvis_3dprinter_chat.py
# ═══════════════════════════════════════════════════════════════════════════════
#
#  Print flow (new, working):
#    1.  Voice command → intent=print, query="benchy"
#    2.  Fuzzy-search  3MF/<query>.3mf  locally
#    3.  OrcaSlicer CLI slices it  →  __sliced_<name>.gcode.3mf
#    4.  curl uploads sliced file to printer SD root via FTPS (port 990)
#    5.  MQTT  project_file  command fires  →  printer starts
#
#  SD-card fallback:
#    If no local match is found the old behaviour kicks in — FTPS directory
#    listing of the printer is searched and the file is printed directly from
#    the card (no re-slicing).
#
# ═══════════════════════════════════════════════════════════════════════════════

import paho.mqtt.client as mqtt
import ssl
import socket
import ftplib
import json
import time
import sys
import threading
import queue
import requests
import numpy as np
import sounddevice as sd
import asyncio
import edge_tts
import subprocess
import os
import shutil
import difflib
import re
import msvcrt
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from faster_whisper import WhisperModel

# ── Quantum stack modules ─────────────────────────────────────────────────────
from ghost_manifold_quantum import GhostManifold, SEMANTIC_CLUSTERS
from jarvis_memory_rings    import MemoryRings
from jarvis_ui_holographic  import HolographicUI


# ═══════════════════════════════════════════════════════════════════════════════
#  CONFIG  —  all settings live in jarvis_config.json next to this script
# ═══════════════════════════════════════════════════════════════════════════════

CONFIG_FILE = Path(__file__).parent / 'jarvis_config.json'

_DEFAULT_CONFIG = {
    'printer':  {'model': 'Bambu Lab P1S', 'ip': '192.168.68.53',
                 'access_code': '7e655220', 'serial': '01P00C5C0301297',
                 'nozzle_mm': 0.4, 'nozzle_type': 'hardened'},
    'filament': {'brand': 'Sunulu', 'color': 'Black Matte', 'material': 'PLA',
                 'nozzle_temp': 220, 'bed_temp': 65, 'notes': ''},
    'paths':    {'local_3mf_dir': '3MF', 'tmp_audio': '_jarvis_speech.mp3',
                 'memory_file': 'jarvis_memories.json',
                 'ghost_state': 'jarvis_ghost_state.json',
                 'preferences_path': 'jarvis_preferences.json'},
    'ollama':   {'url': 'http://localhost:11434/api/chat', 'model': 'gemma4:e4b',
                 'temperature': 1.0, 'top_p': 0.95, 'top_k': 64},
    'audio':    {'sample_rate': 16000, 'device_index': 1,
                 'energy_threshold': 500, 'listen_timeout': 15.0, 'silence_cutoff': 2.5},
    'tts':      {'voice': 'en-US-GuyNeural'},
    'whisper':  {'model_size': 'base', 'device': 'cpu', 'compute_type': 'int8'},
    'search':   {'makerworld_token': '', 'printables_enabled': True,
                 'thingiverse_key': '', 'max_results': 5},
    'slicer':   {
        # Leave blank to auto-detect from OrcaSlicer resources/. Set to full
        # .json paths to pin specific profiles (printer / process / filament).
        'printer_profile':  '',
        'process_profile':  '',
        'filament_profile': '',
    },
}


def _deep_merge(base: dict, override: dict) -> dict:
    result = base.copy()
    for k, v in override.items():
        if k in result and isinstance(result[k], dict) and isinstance(v, dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = v
    return result


def load_config() -> dict:
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, 'r') as f:
                on_disk = json.load(f)
            cfg = _deep_merge(_DEFAULT_CONFIG, on_disk)
            print(f'  [Config loaded from {CONFIG_FILE}]', flush=True)
            return cfg
        except Exception as e:
            print(f'  [Config load error: {e} — using defaults]', flush=True)
    else:
        print(f'  [No config found — creating {CONFIG_FILE}]', flush=True)
        save_config(_DEFAULT_CONFIG)
    return _deep_merge({}, _DEFAULT_CONFIG)


def save_config(cfg: dict) -> None:
    try:
        with open(CONFIG_FILE, 'w') as f:
            json.dump(cfg, f, indent=2)
        print(f'  [Config saved → {CONFIG_FILE}]', flush=True)
    except Exception as e:
        print(f'  [Config save error: {e}]', flush=True)


CONFIG = load_config()


# ── MakerWorld token helpers ────────────────────────────────────────────────

def _load_makerworld_token() -> str:
    """
    Load MakerWorld/Bambu Cloud JWT token from multiple sources:
      1. jarvis_config.json  → search.makerworld_token
      2. ~/.bambu_token      → file written by bambu-lab-cloud-api CLI
      3. Environment         → BAMBU_CLOUD_TOKEN env var
    Returns empty string if none found.
    """
    # 1. Config file (already loaded into CONFIG)
    token = CONFIG["search"].get("makerworld_token", "").strip()
    if token:
        return token

    # 2. ~/.bambu_token file (from bambu-lab-cloud-api login)
    token_path = os.path.expanduser("~/.bambu_token")
    if os.path.exists(token_path):
        try:
            with open(token_path, "r", encoding="utf-8") as f:
                token = f.read().strip()
            if token:
                # Cache it back to CONFIG for this session
                CONFIG["search"]["makerworld_token"] = token
                return token
        except Exception:
            pass

    # 3. Environment variable
    token = os.environ.get("BAMBU_CLOUD_TOKEN", "").strip()
    if token:
        CONFIG["search"]["makerworld_token"] = token
        return token

    return ""


# Auto-load token at startup if not in config
if not CONFIG["search"].get("makerworld_token", "").strip():
    _loaded = _load_makerworld_token()
    if _loaded:
        print(f"  [MakerWorld token loaded from fallback source]", flush=True)

# ── Convenience aliases (keeps existing code unchanged) ───────────────────────
IP               = CONFIG['printer']['ip']
ACCESS_CODE      = CONFIG['printer']['access_code']
SERIAL           = CONFIG['printer']['serial']
LOCAL_3MF_DIR    = CONFIG['paths']['local_3mf_dir']
OLLAMA_URL       = CONFIG['ollama']['url']
MODEL            = CONFIG['ollama']['model']
TEMPERATURE      = CONFIG['ollama']['temperature']
TOP_P            = CONFIG['ollama']['top_p']
TOP_K            = CONFIG['ollama']['top_k']
SAMPLE_RATE      = CONFIG['audio']['sample_rate']
DEVICE_INDEX     = CONFIG['audio']['device_index']
ENERGY_THRESHOLD = CONFIG['audio']['energy_threshold']
LISTEN_TIMEOUT   = CONFIG['audio']['listen_timeout']
SILENCE_CUTOFF   = CONFIG['audio']['silence_cutoff']
TTS_VOICE        = CONFIG['tts']['voice']
TMP_AUDIO        = CONFIG['paths']['tmp_audio']
WHISPER_MODEL_SIZE = CONFIG['whisper']['model_size']
WHISPER_DEVICE     = CONFIG['whisper']['device']
WHISPER_COMPUTE    = CONFIG['whisper']['compute_type']
# Resolve data files relative to the script directory so they load correctly
# regardless of what the working directory is when the script is launched.
_SCRIPT_DIR      = Path(__file__).parent
MEMORY_FILE      = _SCRIPT_DIR / CONFIG['paths']['memory_file']
GHOST_STATE_FILE = _SCRIPT_DIR / CONFIG['paths']['ghost_state']

WHISPER_PROMPT = (
    # Vocabulary hints bias Whisper toward domain-specific and proper-noun words.
    # Keep this as a comma-separated word list — NOT a sentence.
    # ── Printer / filament tech ─────────────────────────────────────────────
    "PLA, ABS, PETG, TPU, nylon, filament, nozzle, bed, gcode, 3MF, "
    "Bambu Lab, P1S, P1P, X1C, AMS, SD card, OrcaSlicer, Bambu Studio, "
    "printer, print, layer, infill, support, raft, brim, extruder, "
    "temperature, slice, upload, download, calibration, timelapse, "
    "printer stats, printer status, nozzle temperature, bed temperature, "
    # ── Common voice commands ────────────────────────────────────────────────
    "give me the stats, what are the stats, show me the stats, "
    "print this file, slice and print, cancel the print, pause the print, "
    "resume the print, list my files, search for a model, download and print, "
    "search for, find me, look for, search me for, "
    "JARVIS, Gerald, "
    # ── Popular 3D model character/object names ──────────────────────────────
    # Adding these makes Whisper vastly more likely to transcribe them correctly
    # instead of substituting a similar-sounding common English word.
    "Minion, Minions, Gru, Groot, Rocket, Gamora, Thanos, "
    "Yoda, Mandalorian, Baby Yoda, Grogu, R2-D2, BB-8, "
    "Batman, Superman, Iron Man, Thor, Hulk, Spider-Man, "
    "Deadpool, Venom, Wolverine, Captain America, Black Panther, "
    "Darth Vader, Stormtrooper, Death Star, Millennium Falcon, "
    "Pikachu, Charizard, Bulbasaur, Eevee, Gengar, "
    "Dragon, dragon, Skull, skull, Benchy, benchy, "
    "Mandalorian helmet, Iron Man helmet, Vader helmet, "
    "rocket ship, spaceship, airplane, car, truck, tank, "
    "vase, planter, phone stand, cable holder, phone case, "
    "chess piece, dice, keychain, fidget, spinner, "
    "Groot pot, Minion figure, skull vase, dragon egg, "
    "what is the temperature, how is the print going, stop the printer"
)

# ─────────────────────────────────────────
# TRANSCRIPTION CORRECTIONS
# ─────────────────────────────────────────

VOSK_CORRECTIONS = {
    # STT commonly mishears "stats" as "starts" in printer context
    "printer starts":    "printer stats",
    "printer's starts":  "printer stats",
    "printer start":     "printer stats",
    "print her stats":   "printer stats",
    "printers stats":    "printer stats",
    "tell me the starts": "tell me the stats",
    "the starts":        "the stats",
    # New: "give me this test" → "give me the stats"
    "give me this test": "give me the stats",
    "this test on the printer": "the stats on the printer",
    "give me this task": "give me the stats",
    "give me the task": "give me the stats",
    "get me the stats": "give me the stats",
    "get the stats":    "give me the stats",
    "give me test":     "give me the stats",
    # "please, yes" hallucination (Whisper adds stutter)
    "please, yes, i mean,": "please,",
    "please yes":       "please",
    # other common printer command mishearings
    "print this test":  "print the stats",
    "on the printer please": "from the printer",
    "would appear like": "PLA",
    "would appear":      "PLA",
    "appear like":       "PLA",
    "the l a":           "PLA",
    "p l a":             "PLA",
    "pray":              "PLA",
    "prey":              "PLA",
    "a b s":             "ABS",
    "ab s":              "ABS",
    "pet g":             "PETG",
    "pete gee":          "PETG",
    "pete g":            "PETG",
    "p e t g":           "PETG",
    "t p u":             "TPU",
    "n y l o n":         "nylon",
    "benchy":            "Benchy",
    "g code":            "gcode",
    "g-code":            "gcode",
    "s d card":          "SD card",
    "nozle":             "nozzle",
    "bed levelling":     "bed leveling",
    "a m s":             "AMS",
    "p one s":           "P1S",
    "p one p":           "P1P",
    "x one c":           "X1C",
    "bamboo lab":        "Bambu Lab",
    "mister stark":      "Gerald",
    "mr stark":          "Gerald",
    "jarvis.":           "JARVIS",
    "three d":           "3D",
    "3 d":               "3D",

    # ── Popular 3D model name mishearings ─────────────────────────────────────
    # base → small Whisper commonly confuses these proper nouns
    "mediums":           "Minions",
    "medium":            "Minion",
    "videos":            "Minions",
    "video":             "Minion",
    "minims":            "Minions",
    "minim":             "Minion",
    "minis":             "Minions",
    "minims model":      "Minions model",
    "opinions":          "Minions",
    "unions":            "Minions",
    "onions":            "Minions",
    "goo":               "Groot",
    "grout":             "Groot",
    "the mandalorian":   "Mandalorian",
    "dead pool":         "Deadpool",
    "spider man":        "Spider-Man",
    "iron men":          "Iron Man",
    "iron band":         "Iron Man",
    "eye roman":         "Iron Man",
    "baby yoda":         "Baby Yoda",
    "baby yoga":         "Baby Yoda",
    "darth later":       "Darth Vader",
    "darth beta":        "Darth Vader",
    "death vader":       "Darth Vader",
    "bench":             "Benchy",
    "ben chi":           "Benchy",
    "benchie":           "Benchy",
    "rachel":            "Rocket",
    "rocket ship model": "rocket ship",

    # ── Spoken number mishearings (Whisper base/small) ────────────────────────
    # "two" is almost always transcribed as "to" or "too" in isolation
    # "three" is almost always transcribed as "tree"
    # These corrections only apply in isolation (full-word match handled in
    # handle_pick_result; these catch them earlier in intent/query routing).
    "option tree":       "option three",
    "option to":         "option two",
    "number tree":       "number three",
    "number to":         "number two",
    "pick tree":         "pick three",
    "pick to":           "pick two",
    "choose tree":       "choose three",
    "choose to":         "choose two",
    "t-w-o":             "two",
    "t w o":             "two",
    "t-h-r-e-e":         "three",
    "t h r e e":         "three",
}


def correct_vosk_text(text: str) -> str:
    if not text:
        return text
    corrected = text.lower()
    for wrong, right in sorted(VOSK_CORRECTIONS.items(), key=lambda x: -len(x[0])):
        corrected = corrected.replace(wrong.lower(), right)
    if text and text[0].isupper():
        corrected = corrected[0].upper() + corrected[1:]
    return corrected


# ═══════════════════════════════════════════════════════════════════════════════
#  QUANTUM STACK — GhostManifold + MemoryRings + HolographicUI
# ═══════════════════════════════════════════════════════════════════════════════
#  GhostManifold, MemoryRings, and HolographicUI are imported from their own
#  modules above.  build_jarvis_quantum_stack() wires them together and is
#  called once from BambuChat.__init__().
#
#  NOTE: ui.run() is NOT called here.  The main-thread entry point calls it
#  after starting the voice loop in a background thread, because GLFW requires
#  its OpenGL context to be driven from the OS main thread (Windows/macOS).
# ═══════════════════════════════════════════════════════════════════════════════

# Mutable reference so the autonomous callbacks can check live printer status
# without a circular import.  Set to [chat_instance] after BambuChat.__init__().
_chat_ref = [None]

import contextlib

@contextlib.contextmanager
def _noop_ctx():
    yield


def build_jarvis_quantum_stack(config: dict):
    """
    Construct and wire the three-module quantum stack.
    Returns (manifold, rings, ui) — manifold is already started.
    ui.run() must be called from the main thread by the caller.
    """

    # ── GhostManifold ────────────────────────────────────────────────────────
    manifold = GhostManifold(
        tick_rate          = 0.05,
        idle_threshold     = config.get("idle_threshold",     12.0),
        resonance_cooldown = config.get("resonance_cooldown", 20.0),
        stats_provider     = lambda: (
            _chat_ref[0].status.copy() if _chat_ref[0] else {}
        ),
    )

    # ── Three-ring memory ────────────────────────────────────────────────────
    rings = MemoryRings(manifold)
    rings.load(str(Path(__file__).parent / config.get("paths", {}).get("preferences_path", "jarvis_preferences.json")))

    # Reset all node bounce counts to zero after loading preferences.
    # Use inspect to find the actual list/dict attribute that holds nodes,
    # since the attribute name varies by GhostManifold version.
    import inspect as _inspect
    _node_list = []
    for _attr_name, _attr_val in _inspect.getmembers(manifold):
        if _attr_name.startswith('__'):
            continue
        if isinstance(_attr_val, (list, tuple)) and len(_attr_val) > 0:
            # Check if the items look like nodes (have a 'bounce' attribute)
            if hasattr(_attr_val[0], 'bounce'):
                _node_list = _attr_val
                print(f"  [Bounce reset: found nodes at manifold.{_attr_name}, "
                      f"count={len(_node_list)}]", flush=True)
                break
    if not _node_list:
        # Fallback: try resetting via the manifold's own reset method if present
        if hasattr(manifold, 'reset_bounces'):
            manifold.reset_bounces()
            print("  [Bounce reset: called manifold.reset_bounces()]", flush=True)
        else:
            print("  [Bounce reset: WARNING — could not find node list, "
                  "startup thoughts may fire]", flush=True)
    for _node in _node_list:
        _node.bounce = 0

    # ── Overflow guard: cap bounce before exponentiation ──────────────────
    # ghost_manifold_quantum computes ALPHA**n where n=bounce; if bounce
    # grows unboundedly the exponentiation overflows a Python float.
    # Monkey-patch amplitude_at_bounce on the node class to clamp n <= 60.
    if _node_list:
        _NodeClass = type(_node_list[0])
        if hasattr(_NodeClass, 'amplitude_at_bounce'):
            _orig_amp = _NodeClass.amplitude_at_bounce
            def _safe_amp(self, n):
                return _orig_amp(self, min(n, 60))
            _NodeClass.amplitude_at_bounce = _safe_amp
            print(f"  [Overflow guard: amplitude_at_bounce capped on "
                  f"{_NodeClass.__name__}]", flush=True)

    # ── Holographic UI ───────────────────────────────────────────────────────
    ui = HolographicUI(manifold, on_close=lambda: manifold.stop())

    # ── Push static printer identity to HUD at startup ───────────────────────
    _p  = CONFIG["printer"]
    _f  = CONFIG["filament"]
    _pf = CONFIG.get("preferences", {})
    ui.update_printer_info(
        printer_model     = f"{_p.get('model', 'BAMBU P1S')}",
        nozzle_mm         = float(_p.get("nozzle_mm", 0.4)),
        nozzle_type       = "HRD" if "hardened" in str(_p.get("nozzle_type","")).lower() else "STD",
        filament_material = _f.get("material", "PLA"),
        filament_color    = _f.get("color", "BLK MATTE"),
        filament_brand    = _f.get("brand", "SUNULU"),
        layer_height      = float(_pf.get("preferred_layer_height", 0.20)),
        infill_pct        = int(_pf.get("preferred_infill_pct", 15)),
    )

    # ── Autonomous speech callbacks ───────────────────────────────────────────
    #
    # WHY THE GRACE PERIOD:
    # rings.load() syncs stored cluster weights to manifold node bounce counts
    # before the manifold starts.  On the very first tick the background thread
    # sees all restored nodes and fires on_phase_change for every one that is
    # already at or above its phase threshold — producing the full-cascade
    # startup spam.  The 5-second grace window lets the manifold settle into its
    # true resting state before any callback is acted upon.
    #
    _startup_time      = time.time()
    _STARTUP_GRACE_SEC = 8.0

    def _on_resonance(thought: str, pairs: list) -> None:
        """
        Called from the GhostManifold background thread when two nodes cross
        resonance threshold.  Queues the thought for delivery between user
        turns — never interrupts active listening OR pending confirmation states.
        """
        if time.time() - _startup_time < _STARTUP_GRACE_SEC:
            return

        # ── Don't interrupt when JARVIS is awaiting user input ──────────────
        chat = _chat_ref[0]
        if chat:
            if chat._pending_file is not None:
                return
            if chat._awaiting_pick:
                return
            if _is_speaking:
                return

        # Thoughts are fine during conversation AND during active prints.
        # Only hard-block: printer-topic thoughts when printer is stone cold.
        with _chat_ref[0].status_lock if _chat_ref[0] else _noop_ctx():
            s = _chat_ref[0].status.copy() if _chat_ref[0] else {}
        printer_keywords = ("nozzle", "temp", "petg", "layer", "filament",
                            "adhesion", "failure", "lidar", "speed", "print")
        if (s.get("nozzle_temper", 0) == 0 and s.get("bed_temper", 0) == 0
                and any(kw in thought.lower() for kw in printer_keywords)):
            return

        # Cooldown: same thought can't fire more than once per 5 minutes
        _now = time.time()
        if _now - _thought_last_spoken.get(thought, 0) < _THOUGHT_COOLDOWN_SEC:
            return

        # Drop duplicates already waiting in the queue
        pending = list(_autonomous_thought_queue.queue)
        if any(thought in p for p in pending):
            return

        _autonomous_thought_queue.put(thought)
    def _on_phase_change(node_idx: int, old: str, new: str) -> None:
        if time.time() - _startup_time < _STARTUP_GRACE_SEC:
            return                          # suppress startup-flush phase events
        cluster = SEMANTIC_CLUSTERS[node_idx]
        if new == "act":
            pred = manifold.predict_next_action(cluster)
            if pred:
                print(f"[JARVIS AUTONOMOUS] {pred}", flush=True)

    manifold.on_resonance    = _on_resonance

    # ── Memory flashback background thread ──────────────────────────────────
    # Every 90-120 seconds, picks a random older conversation memory and queues
    # it for delivery between turns — mirroring the printer thought system but
    # for personal/episodic memories.
    def _memory_flashback_worker() -> None:
        import random
        time.sleep(60)                      # initial grace — don't fire on startup
        while True:
            try:
                interval = random.uniform(90, 150)
                time.sleep(interval)

                if time.time() - _startup_time < _STARTUP_GRACE_SEC + 30:
                    continue

                _md   = _load_memories()
                _convs = _md.get("conversations", [])
                _facts = _md.get("user_profile", {}).get("known_facts", [])
                _name  = _md.get("user_profile", {}).get("name", "Gerald")

                # Only pick from conversations older than the last 6 turns
                _older = _convs[:-6] if len(_convs) > 6 else _convs
                if not _older and not _facts:
                    continue

                # Pick a random older conversation turn
                _pick = random.choice(_older) if _older else None
                if _pick:
                    _label = _pick.get("dt", str(_pick.get("ts", "")))
                    # Skip if recently surfaced
                    if time.time() - _flashback_last_spoken.get(_label, 0) < _FLASHBACK_COOLDOWN_SEC:
                        continue
                    # Skip if already queued
                    pending = list(_memory_flashback_queue.queue)
                    if any(_label in str(p) for p in pending):
                        continue
                    _u  = _pick.get("user", "")
                    _j  = _pick.get("jarvis", "")
                    _dt = _pick.get("dt", "earlier")
                    _flashback = (
                        f"On {_dt}, {_name} said: '{_u}'. "
                        f"I responded: '{_j}'."
                    )
                    _memory_flashback_queue.put((_label, _flashback))

            except Exception:
                time.sleep(30)

    threading.Thread(
        target=_memory_flashback_worker,
        name="JARVIS-MemoryFlashback",
        daemon=True,
    ).start()
    manifold.on_phase_change = _on_phase_change

    # ── Proactive print monitor thread ────────────────────────────────────────
    # Announces milestones/state-changes/time-remaining while printer is RUNNING.
    # Only speaks when user has been silent for CONVERSE_WINDOW_SEC seconds.
    def _print_monitor_worker() -> None:
        _milestones_hit:   set = set()
        _last_gcode_state: str = ""
        _last_remaining:   int = -1
        _POLL_SEC              = 8.0
        _REM_ANNOUNCE_DELTA    = 30

        time.sleep(15)   # let MQTT settle

        while True:
            try:
                time.sleep(_POLL_SEC)
                chat = _chat_ref[0]
                if not chat:
                    continue

                with chat.status_lock:
                    s = chat.status.copy()

                gcode_state = s.get("gcode_state", "")
                _update_attention_state(gcode_state)

                if gcode_state not in _ACTIVE_STATES and _last_gcode_state in _ACTIVE_STATES:
                    _milestones_hit.clear()
                    _last_remaining = -1
                _last_gcode_state = gcode_state

                if _attention_state != "monitoring":
                    continue
                if _is_speaking:
                    continue

                mc_pct    = int(s.get("mc_percent", 0))
                remaining = int(s.get("mc_remaining_time", 0))
                nozzle_t  = float(s.get("nozzle_temper", 0))
                bed_t     = float(s.get("bed_temper", 0))
                subtask   = s.get("subtask_name", "") or "the print"
                name      = chat._name()
                ann       = ""

                if gcode_state == "FINISH" and "FINISH" not in _milestones_hit:
                    _milestones_hit.add("FINISH")
                    ann = f"Print complete, {name}. '{subtask}' is done."
                    _milestones_hit.clear()
                elif gcode_state == "PAUSE" and "PAUSE" not in _milestones_hit:
                    _milestones_hit.add("PAUSE")
                    ann = f"Printer paused, {name}."
                elif gcode_state == "FAILED" and "FAILED" not in _milestones_hit:
                    _milestones_hit.add("FAILED")
                    ann = f"Print failed, {name}. Check the printer."
                    _milestones_hit.clear()

                if not ann and gcode_state == "RUNNING":
                    for ms in (25, 50, 75, 90):
                        if mc_pct >= ms and ms not in _milestones_hit:
                            _milestones_hit.add(ms)
                            rem_str = f" About {remaining} minutes remaining." if remaining > 0 else ""
                            ann = f"'{subtask}' is {ms}% complete.{rem_str}"
                            break

                if not ann and gcode_state == "RUNNING" and remaining > 0:
                    if _last_remaining < 0:
                        _last_remaining = remaining
                    elif abs(_last_remaining - remaining) >= _REM_ANNOUNCE_DELTA:
                        ann = f"Still printing '{subtask}' — {mc_pct}% done, about {remaining} minutes left."
                        _last_remaining = remaining

                if not ann and gcode_state == "RUNNING":
                    cfg_n = CONFIG.get("filament", {}).get("nozzle_temp", 220)
                    cfg_b = CONFIG.get("filament", {}).get("bed_temp", 60)
                    if nozzle_t > 0 and abs(nozzle_t - cfg_n) > 15:
                        ann = f"Nozzle is at {nozzle_t:.0f}°C, expected {cfg_n}."
                    elif bed_t > 0 and abs(bed_t - cfg_b) > 10:
                        ann = f"Bed is at {bed_t:.0f}°C, expected {cfg_b}."

                if ann:
                    print(f"[MONITOR] {ann}", flush=True)
                    say(ann)

            except Exception as _me:
                print(f"[MONITOR error: {_me}]", flush=True)
                time.sleep(15)

    threading.Thread(
        target=_print_monitor_worker,
        name="JARVIS-PrintMonitor",
        daemon=True,
    ).start()

    # ── Start manifold background thread ─────────────────────────────────────
    manifold.start()

    print("[JARVIS] Quantum GhostManifold online.", flush=True)
    print("[JARVIS] Three-ring memory loaded.", flush=True)
    print("[JARVIS] Holographic UI ready (waiting for main thread).", flush=True)

    return manifold, rings, ui


# The old inline GhostManifold class has been replaced by ghost_manifold_quantum.GhostManifold.
# Placeholder so nothing below this references an undefined name during early edits.


# ═══════════════════════════════════════════════════════════════════════════════
#  INTENT DETECTION
# ═══════════════════════════════════════════════════════════════════════════════

INTENT_SYSTEM = (
    "You are JARVIS, an AI assistant for a 3D printer. "
    "Your ONLY job right now is to classify the user's message and extract a clean search term.\n"
    "Reply with EXACTLY one JSON object — no markdown, no explanation, nothing else.\n\n"

    "Schema: {\"intent\": \"<intent>\", \"query\": \"<object name>\"}\n\n"

    "INTENT VALUES:\n"
    "  print       - user wants to 3D print something (includes searching for, finding, or requesting a model)\n"
    "  pause       - pause the current print\n"
    "  resume      - resume a paused print\n"
    "  stop        - cancel/stop the current print\n"
    "  list_files  - user wants to see available files\n"
    "  remember    - user wants JARVIS to STORE a fact (e.g. 'remember I hate ABS')\n"
    "  recall      - user wants JARVIS to RETRIEVE something from memory\n"
    "  yes         - user is confirming/agreeing\n"
    "  no          - user is cancelling/disagreeing\n"
    "  chat        - anything else\n\n"

    "QUERY RULES — read carefully:\n"
    "  - For 'print' intent: query = ONLY the object name. A short noun phrase. NEVER a pronoun.\n"
    "  - Strip ALL of: 'can you', 'could you', 'please', 'search for', 'search me for', 'look for',\n"
    "    'find me', 'find a', 'print me', 'print a', 'and print it', 'model', 'figure', 'toy'.\n"
    "  - If the user says 'it', 'one', 'this', 'that' — look back in the sentence for the real noun.\n"
    "  - For all other intents: query = \"\".\n\n"

    "EXAMPLES (study these carefully):\n"
    "  'print me a benchy'                              -> {\"intent\":\"print\",\"query\":\"benchy\"}\n"
    "  'print a skull'                                  -> {\"intent\":\"print\",\"query\":\"skull\"}\n"
    "  'search for a minions model and print it'        -> {\"intent\":\"print\",\"query\":\"minions\"}\n"
    "  'can you search me for a minion sprinter model'  -> {\"intent\":\"print\",\"query\":\"minion\"}\n"
    "  'find me a batman model'                         -> {\"intent\":\"print\",\"query\":\"batman\"}\n"
    "  'can you find a dragon figure and print it'      -> {\"intent\":\"print\",\"query\":\"dragon\"}\n"
    "  'look for a rocket ship model'                   -> {\"intent\":\"print\",\"query\":\"rocket ship\"}\n"
    "  'I want to print a groot'                        -> {\"intent\":\"print\",\"query\":\"groot\"}\n"
    "  'search me for a yoda figure'                    -> {\"intent\":\"print\",\"query\":\"yoda\"}\n"
    "  'can you look for an iron man helmet?'           -> {\"intent\":\"print\",\"query\":\"iron man helmet\"}\n"
    "  'hey jarvis, search for a minion and print it'   -> {\"intent\":\"print\",\"query\":\"minion\"}\n"
    "  'I have a job for you, find me a minion model'   -> {\"intent\":\"print\",\"query\":\"minion\"}\n"
    "  'pause the print'                                -> {\"intent\":\"pause\",\"query\":\"\"}\n"
    "  'yes go ahead'                                   -> {\"intent\":\"yes\",\"query\":\"\"}\n"
    "  'never mind cancel it'                           -> {\"intent\":\"no\",\"query\":\"\"}\n"
    "  'what files do I have'                           -> {\"intent\":\"list_files\",\"query\":\"\"}\n"
    "  'remember I hate ABS'                            -> {\"intent\":\"remember\",\"query\":\"I hate ABS\"}\n"
    "  'do you remember the dragon?'                    -> {\"intent\":\"recall\",\"query\":\"do you remember the dragon?\"}\n"
    "  'how hot is the nozzle'                          -> {\"intent\":\"chat\",\"query\":\"\"}\n"
)


def _extract_print_subject(t: str) -> str:
    """
    Extract just the object name from any print/search utterance.
    Works by repeatedly stripping preamble words from the left and noise
    words from the right — no hardcoded sentence patterns needed.

    "can you search me for a minion sprinter model" -> "minion sprinter"
    "well, i have a job for you, find me a minion"  -> "minion"
    "print me a benchy"                             -> "benchy"
    "jarvis print me a minions model"               -> "minions"
    """
    import re as _re

    s = t.strip().rstrip("?!.,")

    # ── Pre-clean: strip filler phrases that appear before the real command ───
    _FILLER = [
        r"^well[,]?\s+",
        r"^ok[,]?\s+",
        r"^okay[,]?\s+",
        r"^so[,]?\s+",
        r"^hey[,]?\s+",
        r"^listen[,]?\s+",
        r"^actually[,]?\s+",
        r"^alright[,]?\s+",
        r"^jarvis[,]?\s+",
        r"^hey jarvis[,]?\s+",
        r"^a jarvis\s+",  # NEW: handles "a jarvis print me..."
        r"^i have a job for you[,]?\s+",
        r"^i\'ve got a job for you[,]?\s+",
        r"^i got a job for you[,]?\s+",
        r"^i need you to\s+",
        r"^i want you to\s+",
    ]
    changed = True
    while changed:
        changed = False
        for pat in _FILLER:
            ns = _re.sub(pat, "", s, flags=_re.IGNORECASE)
            if ns != s:
                s = ns.strip()
                changed = True
                break

    # ── Left-strip: loop until no more preamble can be removed ───────────────
    _LEFT_STRIPS = [
        # search variants — longest first so "search me for" beats "search"
        "can you search me for", "could you search me for", "please search me for",
        "search me for",
        "can you search for",   "could you search for",   "please search for",
        "search for",           "search",
        # find variants
        "can you find me",  "could you find me",  "please find me",
        "can you find",     "could you find",
        "find me",          "find",
        # look variants
        "can you look up",  "could you look up",
        "can you look for", "could you look for",
        "look for",         "look up",
        # get / grab / download
        "can you get me",   "could you get me",
        "can you get",      "get me",   "grab me",   "get",
        "download",
        # print variants — IMPORTANT: "print me a" must come before "print me" and "print"
        "can you print me a", "could you print me a", "please print me a",
        "start printing",   "begin printing",
        "print me a",       "print a",  # NEW: added "print a"
        "print me",         "print",
        # want / need phrases
        "i\'d like a",      "i\'d like an",  "i\'d like",
        "i would like a",   "i would like",
        "i need a",         "i need an",     "i need",
        "i want a",         "i want an",     "i want",
        "show me a",        "show me an",    "show me",
        # polite prefixes
        "can you",  "could you",  "please",
    ]

    changed = True
    while changed:
        changed = False
        for strip in _LEFT_STRIPS:
            if s.lower().startswith(strip):
                s = s[len(strip):].lstrip(" ,")
                changed = True
                break   # restart from the top of the list

    # ── Strip leading articles that survived ─────────────────────────────────
    for article in ["a ", "an ", "the ", "me a ", "me an ", "me the ", "me "]:
        if s.lower().startswith(article):
            s = s[len(article):]

    # ── Possessive cleanup: minion's -> minion ───────────────────────────────
    s = _re.sub(r"\'s\b", "", s, flags=_re.IGNORECASE)

    # ── Right-strip: remove trailing noise after the noun ────────────────────
    _RIGHT_STRIPS = [
        r"\s+and\s+(then\s+)?print\s+(it|one|that|this)\s*$",
        r"\s+and\s+send\s+it\s+to\s+(the\s+)?printer\s*$",
        r"\s+and\s+print\s*$",
        r"\s+(3d\s+)?print(ed)?\s+it\s*$",
        r"\s+(?:3d\s+)?models?\s+to\s*$",
        r"\s+(?:3d\s+)?models?\s+for\s+me\s*$",
        r"\s+(?:3d\s+)?models?\s*$",
        r"\s+figures?\s*$",
        r"\s+toys?\s*$",
        r"\s+files?\s*$",
        r"\s+objects?\s*$",
        r"\s+things?\s*$",
        r"\s+prints?\s*$",
        r"\s+please\s*$",
        r"\s+to\s+print\s*$",
        r"\s+to\s+slice\s*$",
        r"\s+to\s+the\s+printer\s*$",
    ]
    changed = True
    while changed:
        changed = False
        for pat in _RIGHT_STRIPS:
            ns = _re.sub(pat, "", s, flags=_re.IGNORECASE).strip()
            if ns != s:
                s = ns
                changed = True

    s = s.strip().strip(".,!\"'")

    # ── If what remains is a bare pronoun -> return "" so caller goes online ──
    _PRONOUNS = {"it", "one", "this", "that", "them", "those",
                 "these", "something", "anything", "", "model"}
    if s.lower() in _PRONOUNS:
        return ""

    return s

def detect_intent(text: str) -> dict:
    """Two-stage intent detection: fast keyword match, then Ollama fallback."""
    t     = text.lower().strip()

    # ── Light commands ────────────────────────────────────────────────────────
    if any(w in t for w in ["light", "lights"]):
        if any(w in t for w in ["on", "activate", "enable"]):
            return {"intent": "light_on",  "query": "all"}
        if any(w in t for w in ["off", "deactivate", "disable", "out"]):
            return {"intent": "light_off", "query": "all"}

    # ── Print / Search-to-print ──────────────────────────────────────────────
    # Detect intent: any mention of printing OR searching for something to print.
    # "_has_print_verb"   catches "print X", "start printing", etc.
    # "_has_search_verb"  catches "search for", "find me", "look for", "get me",
    #                     "download", "can you get" — even WITHOUT the word "print".
    _t_words        = set(t.split())
    _has_print_verb = (
        "print" in _t_words
        or any(w in t for w in ["start printing", "begin printing"])
    )
    _SEARCH_VERBS = [
        "search for", "search me for", "look for", "look up",
        "find me", "find a", "find an", "can you find", "can you search",
        "could you find", "could you search", "get me", "get a", "get an",
        "can you get", "download", "grab me", "grab a",
        "i need a", "i want a", "i'd like a", "show me a",
    ]
    _has_search_verb = any(sv in t for sv in _SEARCH_VERBS)

    if _has_print_verb or _has_search_verb:
        query = _extract_print_subject(t)
        return {"intent": "print", "query": query}
    # ── Pause / Resume / Stop ────────────────────────────────────────────────
    if "pause" in t and "resume" not in t:
        return {"intent": "pause",  "query": ""}
    if "resume" in t or "unpause" in t:
        return {"intent": "resume", "query": ""}
    if any(w in t for w in ["stop", "cancel", "abort"]) and "print" in t:
        return {"intent": "stop",   "query": ""}

    # ── Printer stats / status ───────────────────────────────────────────────
    if any(p in t for p in ["printer stats", "printer status", "print stats",
                             "how's the printer", "how is the printer",
                             "what are the stats", "tell me the stats",
                             "nozzle temp", "bed temp", "what's the temp",
                             "print progress", "how long", "time remaining",
                             "what state", "printer state"]):
        return {"intent": "printer_stats", "query": ""}

    # ── List files ───────────────────────────────────────────────────────────
    if any(p in t for p in ["what files", "list files", "show files",
                             "what do i have", "what's on", "sd card files"]):
        return {"intent": "list_files", "query": ""}

    # ── Recall (must come BEFORE remember to catch "do you remember X") ───────
    # These are *questions* asking JARVIS to retrieve, not store.
    # Recall question phrases — matched at word boundaries to avoid false positives
    # e.g. "I love how you remember things" should NOT trigger recall
    _recall_start_phrases = [
        "do you remember", "can you remember",
        "do you recall", "can you recall",
        "what do you remember", "what do you recall",
        "show memories", "my memories",
        "access your memories", "check your memories",
    ]
    # These are only recall when they START the sentence (or follow a wake word)
    _recall_start_only = [
        "remember when ", "remember that time",
        "you remember ", "recall ",
    ]
    if any(p in t for p in _recall_start_phrases):
        return {"intent": "recall", "query": text}
    if any(t.startswith(p) for p in _recall_start_only):
        return {"intent": "recall", "query": text}

    # Bare "recall" keyword (not prefixed by a recall phrase above)
    if t.strip() in ["recall", "show memories", "my memories"]:
        return {"intent": "recall", "query": ""}

    # ── Remember (store intent) ─────────────────────────────────────────────────
    # Only treat as a store request when "remember" is at the START of the sentence
    # or follows a wake word, not when it appears mid-sentence (e.g. "cool you remember that").
    _remember_store = (
        t.startswith("remember ")
        or t.startswith("remember that ")
        or t.startswith("don't forget")
        or t.startswith("dont forget")
        or t.startswith("note that")
        or t.startswith("make a note")
        or any(t.startswith(p) for p in ['jarvis, remember ', 'hey jarvis, remember ', 'jarvis remember '])
        or any(t.startswith(p) for p in ['jarvis, don\'t forget', 'hey jarvis, don\'t forget'])
    )
    if _remember_store:
        query = text
        for prefix in ["remember that ", "remember ", "don't forget that ",
                        "don't forget ", "note that ", "make a note that ", "make a note "]:
            if t.startswith(prefix):
                query = text[len(prefix):].strip()
                break
        # Strip leading wake-word if present (e.g. "Jarvis, remember X" → "X")
        for wake_prefix in ["jarvis, remember that ", "jarvis, remember ",
                            "hey jarvis, remember that ", "hey jarvis, remember "]:
            if t.startswith(wake_prefix):
                query = text[len(wake_prefix):].strip()
                break
        return {"intent": "remember", "query": query}

    # ── Filament update ───────────────────────────────────────────────────────
    filament_triggers = ["switched to", "loaded", "changed to", "using",
                         "new spool", "changed filament", "put in", "swapped to",
                         "popped in", "installed"]
    filament_materials = ["pla", "petg", "abs", "tpu", "nylon", "asa", "pc",
                          "pla+", "silk", "carbon", "wood fill"]
    if (any(trig in t for trig in filament_triggers) and
            any(mat in t for mat in filament_materials)):
        return {"intent": "update_filament", "query": text}
 
    # ── Pick search result ────────────────────────────────────────────────────
    pick_triggers = ["option", "number", "pick", "choose", "select", "download",
                     "first one", "second one", "third one",
                     "the first", "the second", "the third"]
    ordinals = ["first", "second", "third", "fourth", "fifth"]
    if (any(trig in t for trig in pick_triggers) or
            any(ord_ in t for ord_ in ordinals) or
            re.search(r'\b[1-5]\b', t)):
        return {"intent": "pick_result", "query": text}
 
    # ── Search more results ───────────────────────────────────────────────────
    if any(p in t for p in ["show more", "more options", "other options",
                             "keep looking", "search more", "what else"]):
        return {"intent": "search_more", "query": ""}
 
    # ── Yes / No ─────────────────────────────────────────────────────────────
    t_clean = t.strip('.!?,"').strip()
    if t_clean in ["yes", "yeah", "yep", "sure", "go ahead", "do it",
                   "confirm", "absolutely", "definitely"]:
        return {"intent": "yes", "query": ""}
    if t_clean in ["no", "nope", "nah", "cancel", "abort",
                   "never mind", "forget it", "dont", "don't"]:
        return {"intent": "no", "query": ""}

    # ── Ollama fallback ───────────────────────────────────────────────────────
    try:
        r = requests.post(
            OLLAMA_URL,
            json={
                "model":    MODEL,
                "messages": [
                    {"role": "system", "content": INTENT_SYSTEM},
                    {"role": "user",   "content": text},
                ],
                "stream":  False,
                "options": {"temperature": 0.0},
            },
            timeout=15,
        )
        raw = r.json().get("message", {}).get("content", "").strip()
        raw = re.sub(r"^```[a-z]*\n?", "", raw)
        raw = re.sub(r"\n?```$", "", raw)
        return json.loads(raw)
    except Exception as e:
        print(f"  [intent error: {e}]", flush=True)
        return {"intent": "chat", "query": ""}


# ═══════════════════════════════════════════════════════════════════════════════
#  LOCAL 3MF FILE SEARCH
# ═══════════════════════════════════════════════════════════════════════════════

def find_local_3mf_files() -> list[str]:
    """Return all .3mf files found under LOCAL_3MF_DIR (non-recursive)."""
    folder = Path(LOCAL_3MF_DIR)
    if not folder.exists():
        return []
    return [str(p) for p in folder.glob("*.3mf")]


def fuzzy_match_file(query: str, files: list[str]) -> str | None:
    """Return the best-matching file path for the given query string."""
    if not files or not query:
        return None

    query_lc    = query.lower().strip('.!?,"').strip()
    query_words = query_lc.split()

    def score(path):
        name = os.path.basename(path).lower()
        if query_lc in name:
            return 2.0
        for word in query_words:
            if len(word) > 2 and word in name:
                return 1.5
        return difflib.SequenceMatcher(None, query_lc, name).ratio()

    ranked     = sorted(files, key=score, reverse=True)
    best       = ranked[0]
    best_score = score(best)

    # Bare pronouns / very short stop-words should NEVER match a file.
    _STOP = {"it", "one", "this", "that", "them", "those", "these",
             "something", "anything", "file", "print", "model", "a", ""}
    if query.lower().strip() in _STOP:
        print(f"  [Fuzzy match: '{query}' is a stop-word — skipping local/SD search]",
              flush=True)
        return None

    # Require meaningful overlap — higher floor than before.
    # Short queries (≤4 chars) are nearly impossible to match reliably; reject.
    if len(query) <= 4:
        print(f"  [Fuzzy match: '{query}' too short to match reliably — skipping]",
              flush=True)
        return None

    threshold = 0.30 if len(query) <= 8 else 0.35

    print(f"  [Fuzzy match: '{query}' -> '{os.path.basename(best)}' "
          f"score={best_score:.3f} threshold={threshold}]", flush=True)

    return best if best_score > threshold else None


# ═══════════════════════════════════════════════════════════════════════════════
#  SLICER — OrcaSlicer / Bambu Studio CLI
# ═══════════════════════════════════════════════════════════════════════════════

def find_slicer() -> str | None:
    """Locate OrcaSlicer or Bambu Studio executable."""
    possible = [
        r"C:\Program Files\OrcaSlicer\orca-slicer.exe",
        r"C:\Program Files (x86)\OrcaSlicer\orca-slicer.exe",
        r"C:\Program Files\Bambu Studio\bambu-studio.exe",
        r"C:\Program Files (x86)\Bambu Studio\bambu-studio.exe",
        os.path.expanduser(r"~\AppData\Local\OrcaSlicer\orca-slicer.exe"),
        os.path.expanduser(r"~\AppData\Local\Programs\OrcaSlicer\orca-slicer.exe"),
        os.path.expanduser(r"~\AppData\Local\Bambu Studio\bambu-studio.exe"),
    ]
    for cmd in ["orca-slicer.exe", "bambu-studio.exe"]:
        path = shutil.which(cmd)
        if path:
            return path
    for path in possible:
        if os.path.exists(path):
            return path
    return None


def _3mf_has_embedded_settings(path: str) -> bool:
    """
    Return True if the 3MF zip contains OrcaSlicer / Bambu Studio print settings
    (i.e. Metadata/model_settings.config or Metadata/slice_info.config).
    Files downloaded from MakerWorld / Printables are bare geometry-only 3MFs
    and will NOT have these files — they must be sliced with explicit profiles.
    """
    import zipfile
    try:
        with zipfile.ZipFile(path, 'r') as z:
            names = z.namelist()
            for n in names:
                nl = n.lower()
                if "model_settings.config" in nl or "slice_info.config" in nl:
                    return True
        return False
    except Exception as e:
        print(f"  [3MF inspection error: {e}]", flush=True)
        return False


def _find_orca_profile(slicer_exe: str,
                       required: list[str],
                       preferred_folder: str = "BBL") -> str | None:
    """
    Find the best-matching profile JSON under the slicer's resources/ tree.
    ALL strings in `required` must appear in the filename (AND logic) so that
    e.g. '0.4' cannot accidentally match a '0.2' file.
    Files under `preferred_folder` score higher, so BBL beats third-party ones.
    """
    import zipfile as _zf
    resources = Path(slicer_exe).parent / "resources" / "profiles"
    if not resources.exists():
        resources = Path(slicer_exe).parent / "resources"
    if not resources.exists():
        return None
    matches: list[tuple[int, str]] = []
    for p in resources.rglob("*.json"):
        name_lower = p.name.lower()
        if all(r.lower() in name_lower for r in required):
            score = 1 if preferred_folder.lower() in str(p).lower() else 0
            matches.append((score, str(p)))
    if not matches:
        return None
    matches.sort(key=lambda x: x[0], reverse=True)
    return matches[0][1]


# Params that newer Bambu Studio / OrcaSlicer stores as -1 ("not configured")
# but OrcaSlicer 2.3.x validates strictly (must be >= 0).
_BAD_PARAM_DEFAULTS: dict[str, float] = {
    "raft_first_layer_expansion":    0.0,
    "tree_support_wall_count":       0,
    "support_top_interface_spacing": 0.2,
    "support_base_interface_spacing": 0.5,
}


def _patch_3mf_params(src_path: str) -> str:
    """
    Scan every *.config file inside the 3MF zip for known-bad sentinel values
    (-1 where the validator requires >= 0).  Patch them in-memory and write a
    sibling file with a '_fixed' suffix.  Returns the fixed path, or the
    original path unchanged if nothing needed patching.
    """
    import zipfile, io, json as _json
    patched_path = Path(src_path).with_stem(Path(src_path).stem + "_fixed")
    any_patched  = False
    try:
        with zipfile.ZipFile(src_path, "r") as zin:
            out_buf = io.BytesIO()
            with zipfile.ZipFile(out_buf, "w", zipfile.ZIP_DEFLATED) as zout:
                for item in zin.infolist():
                    raw = zin.read(item.filename)
                    if item.filename.lower().endswith(".config"):
                        try:
                            data = _json.loads(raw.decode("utf-8"))
                            file_patched = False
                            for param, default in _BAD_PARAM_DEFAULTS.items():
                                val = data.get(param)
                                if val is not None and str(val).strip() in ("-1", "-1.0"):
                                    print(f"  [Patch {item.filename}] "
                                          f"{param}: {val!r} → {default}", flush=True)
                                    data[param] = default
                                    file_patched = True
                                    any_patched  = True
                            if file_patched:
                                raw = _json.dumps(data, indent=2).encode("utf-8")
                        except (ValueError, UnicodeDecodeError):
                            pass  # not JSON — copy verbatim
                    zout.writestr(item, raw)
            if any_patched:
                patched_path.write_bytes(out_buf.getvalue())
                print(f"  [Patched 3MF: {patched_path}]", flush=True)
                return str(patched_path)
    except Exception as e:
        print(f"  [_patch_3mf_params error: {e} — using original]", flush=True)
    return src_path


def _build_explicit_slice_cmd(slicer: str, input_path: str, output_path: str) -> list[str]:
    """
    Build an OrcaSlicer CLI command with explicit printer/process/filament
    profiles for bare geometry-only 3MFs or STLs (no embedded settings).
    Profile resolution: jarvis_config.json overrides → auto-detect from
    resources/ with AND-logic + BBL preference → warn if not found.
    """
    cfg_slicer = CONFIG.get("slicer", {})
    nozzle_str = f"{float(CONFIG['printer'].get('nozzle_mm', 0.4)):.1f}"
    material   = CONFIG["filament"].get("material", "PLA").lower()
    printer    = CONFIG["printer"].get("model", "P1S").upper()
    # Normalise to the short key used in profile filenames ("P1S", "X1C", "A1")
    printer_key = printer.split()[-1].lower()   # "bambu lab p1s" → "p1s"

    # ── Config overrides (power-user escape hatch) ────────────────────────────
    printer_profile  = cfg_slicer.get("printer_profile",  "")
    process_profile  = cfg_slicer.get("process_profile",  "")
    filament_profile = cfg_slicer.get("filament_profile", "")

    # ── Auto-detect with AND-logic so nozzle size is never confused ───────────
    if not printer_profile:
        printer_profile = (
            _find_orca_profile(slicer, required=[printer_key, nozzle_str], preferred_folder="BBL")
            or _find_orca_profile(slicer, required=[printer_key], preferred_folder="BBL")
        )
        if printer_profile:
            print(f"  [Printer profile : {os.path.basename(printer_profile)}]", flush=True)
        else:
            print("  [⚠ No printer profile found]", flush=True)

    if not process_profile:
        # Must match the printer key so A1 process isn't used with P1S machine
        process_profile = (
            _find_orca_profile(slicer, required=["0.20mm", "standard", printer_key], preferred_folder="BBL")
            or _find_orca_profile(slicer, required=["0.20mm", "standard"], preferred_folder="BBL")
            or _find_orca_profile(slicer, required=["0.20mm"], preferred_folder="BBL")
        )
        if process_profile:
            print(f"  [Process profile : {os.path.basename(process_profile)}]", flush=True)
        else:
            print("  [⚠ No process profile found]", flush=True)

    if not filament_profile:
        # Prefer generic/basic/matte over specialty variants (Aero, Silk, Metal…)
        filament_profile = (
            _find_orca_profile(slicer, required=[material, "basic"], preferred_folder="BBL")
            or _find_orca_profile(slicer, required=[material, "matte"], preferred_folder="BBL")
            or _find_orca_profile(slicer, required=["generic", material], preferred_folder="BBL")
            or _find_orca_profile(slicer, required=[material], preferred_folder="BBL")
        )
        if filament_profile:
            print(f"  [Filament profile: {os.path.basename(filament_profile)}]", flush=True)
        else:
            print("  [⚠ No filament profile found]", flush=True)

    cmd = [slicer, "--slice", "0", "--allow-newer-file"]

    settings = [p for p in [printer_profile, process_profile] if p and os.path.exists(p)]
    if settings:
        cmd += ["--load-settings", ";".join(settings)]
    if filament_profile and os.path.exists(filament_profile):
        cmd += ["--load-filaments", filament_profile]

    cmd += ["--export-3mf", output_path, input_path]
    return cmd
    cmd += ["--export-3mf", output_path, input_path]
    return cmd


def _resolve_printable_file(path: str) -> str:
    """
    MakerWorld and Printables sometimes deliver a .3mf that is actually a zip
    archive containing multiple files (STLs, nested 3MFs, etc.) rather than a
    single sliceable 3MF.  This function:
      1. Logs every file inside the zip so the console shows exactly what arrived.
      2. If the zip contains exactly one .3mf  → extracts and returns its path.
      3. If the zip contains one or more .stl  → returns the largest one.
      4. Otherwise returns the original path unchanged (let the slicer try it).
    """
    import zipfile
    try:
        with zipfile.ZipFile(path, 'r') as z:
            names = z.namelist()
            print(f"  [ZIP contents of {os.path.basename(path)}:]", flush=True)
            for n in names:
                print(f"      {n}", flush=True)

            inner_3mf = [n for n in names if n.lower().endswith('.3mf')
                         and not n.startswith('__MACOSX')]
            inner_stl = [n for n in names if n.lower().endswith('.stl')
                         and not n.startswith('__MACOSX')]

            extract_dir = Path(path).parent / (Path(path).stem + "_extracted")

            # ── Single inner 3MF → extract and use it ────────────────────────
            if len(inner_3mf) == 1:
                extract_dir.mkdir(exist_ok=True)
                extracted = extract_dir / Path(inner_3mf[0]).name
                with z.open(inner_3mf[0]) as src, open(extracted, 'wb') as dst:
                    dst.write(src.read())
                print(f"  [Extracted inner 3MF: {extracted}]", flush=True)
                return str(extracted)

            # ── Multiple inner 3MFs → extract all, return first ───────────────
            if len(inner_3mf) > 1:
                extract_dir.mkdir(exist_ok=True)
                paths = []
                for name in inner_3mf:
                    out = extract_dir / Path(name).name
                    with z.open(name) as src, open(out, 'wb') as dst:
                        dst.write(src.read())
                    paths.append(str(out))
                print(f"  [Extracted {len(paths)} inner 3MFs — using first: {paths[0]}]", flush=True)
                return paths[0]

            # ── No inner 3MF but has STLs → use the largest one ──────────────
            if inner_stl:
                extract_dir.mkdir(exist_ok=True)
                best = max(inner_stl, key=lambda n: z.getinfo(n).file_size)
                out = extract_dir / Path(best).name
                with z.open(best) as src, open(out, 'wb') as dst:
                    dst.write(src.read())
                print(f"  [Extracted STL from zip: {out}]", flush=True)
                return str(out)

    except zipfile.BadZipFile:
        # Not a zip at all — could be a raw binary/ASCII STL saved with a .3mf
        # extension, or a truly corrupt download.
        size = os.path.getsize(path)
        print(f"  [Not a valid zip/3MF — size={size:,} bytes. May be corrupt or raw STL.]",
              flush=True)

        # If the path has a .3mf extension, try treating it as a raw STL.
        # Rename (copy) to .stl so slice_with_orca skips the zip-inspection
        # step and goes straight to explicit-profile slicing.
        if Path(path).suffix.lower() == ".3mf":
            stl_path = Path(path).with_suffix(".stl")
            try:
                shutil.copy2(path, stl_path)
                print(f"  [Treating as raw STL: {stl_path}]", flush=True)
                return str(stl_path)
            except Exception as _cp_err:
                print(f"  [Could not copy to .stl: {_cp_err}]", flush=True)
    except Exception as e:
        print(f"  [_resolve_printable_file error: {e}]", flush=True)

    return path  # fall through: let the slicer attempt it as-is


def slice_with_orca(input_3mf: str, output_3mf: str) -> bool:
    """
    Slice a .3mf (or .stl) file using OrcaSlicer / Bambu Studio CLI.

    Strategy:
      • If the file has embedded OrcaSlicer print settings  → --slice 0  (use them)
      • If it's a bare geometry-only 3MF or STL (e.g. downloaded from MakerWorld
        or Printables)                                       → --slice 1  with
        explicit printer / process / filament profiles auto-resolved from the
        slicer's own resources directory and jarvis_config.json.
    Returns True on success.
    """
    # Resolve to absolute paths so OrcaSlicer can find files regardless of
    # whatever working directory it inherits from the subprocess launch.
    input_3mf  = str(Path(input_3mf).resolve())
    output_3mf = str(Path(output_3mf).resolve())

    # MakerWorld/Printables sometimes deliver a zip-of-files instead of a
    # single sliceable 3MF. Inspect and extract the real file if needed.
    input_3mf = _resolve_printable_file(input_3mf)

    slicer = find_slicer()
    if not slicer:
        print("❌ No slicer found (OrcaSlicer / Bambu Studio).", flush=True)
        return False

    print(f"\n🔪 Slicing: {input_3mf}", flush=True)
    print(f"   Slicer : {os.path.basename(slicer)}", flush=True)

    if os.path.exists(output_3mf):
        os.remove(output_3mf)

    # ── Choose slice mode based on whether the file has embedded settings ─────
    ext = Path(input_3mf).suffix.lower()
    if ext == ".stl":
        has_settings = False
        print(f"  [STL file — will use explicit profiles]", flush=True)
    else:
        has_settings = _3mf_has_embedded_settings(input_3mf)
        print(f"  [3MF embedded settings: {'yes — using them' if has_settings else 'no — falling back to explicit profiles'}]",
              flush=True)

    if has_settings:
        # Patch bad sentinel params (-1) before handing to slicer, so --slice 0
        # works as-is without needing external profile flags.
        input_3mf = _patch_3mf_params(input_3mf)
        cmd = [slicer, "--slice", "0", "--export-3mf", output_3mf, input_3mf]
    else:
        cmd = _build_explicit_slice_cmd(slicer, input_3mf, output_3mf)

    print(f"   Command: {' '.join(cmd)}", flush=True)

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        print("❌ Slicer timed out.", flush=True)
        return False

    print(f"   Return code: {result.returncode}", flush=True)
    if result.stdout:
        print(f"   stdout: {result.stdout[:500]}", flush=True)
    if result.stderr:
        print(f"   stderr: {result.stderr[:500]}", flush=True)

    if result.returncode != 0 or not os.path.exists(output_3mf):
        print("❌ Slicing failed.", flush=True)
        return False

    print(f"   ✅ Sliced: {output_3mf} ({os.path.getsize(output_3mf):,} bytes)", flush=True)
    return True


# ═══════════════════════════════════════════════════════════════════════════════
#  FTPS UPLOAD — curl (handles vsftpd TLS session reuse correctly)
# ═══════════════════════════════════════════════════════════════════════════════

def _find_curl() -> str | None:
    for cmd in ["curl.exe", "curl"]:
        if shutil.which(cmd):
            return cmd
    return None


def upload_with_curl(ip: str, access_code: str,
                     local_path: str, remote_name: str) -> bool:
    """
    Upload a local file to the printer's SD card root via FTPS (port 990).

    Uses subprocess.Popen so curl's native -# progress bar streams to the
    terminal in real time.  Timeout is calculated dynamically from file size:
      max(180, file_bytes // 250_000 + 90)  seconds
    (250 KB/s conservative for Bambu's vsftpd, plus a 90 s buffer).
    """
    curl_cmd = _find_curl()
    if not curl_cmd:
        print("❌ curl not found.  Install from https://curl.se/windows/", flush=True)
        return False

    if not os.path.exists(local_path):
        print(f"❌ File not found: {local_path}", flush=True)
        return False

    file_size   = os.path.getsize(local_path)
    timeout_sec = max(180, file_size // 250_000 + 90)
    dst_url     = f"ftps://{ip}:990/{remote_name}"

    print(f"\n⬆️  Uploading  : {local_path} → {dst_url}", flush=True)
    print(f"   File size  : {file_size:,} bytes ({file_size/1_048_576:.1f} MB)", flush=True)
    print(f"   Timeout    : {timeout_sec} s  (dynamic ~250 KB/s assumed)", flush=True)
    print("   Progress   :", flush=True)

    try:
        proc = subprocess.Popen(
            [
                curl_cmd,
                "--ftp-pasv",
                "--insecure",
                "--ssl-reqd",
                "--ftp-create-dirs",
                "-#",                      # native ##### progress bar → stderr
                "-u", f"bblp:{access_code}",
                "-T", local_path,
                dst_url,
            ],
            stdout=subprocess.DEVNULL,
            stderr=None,                   # let curl draw directly to terminal
        )
        proc.wait(timeout=timeout_sec)
    except subprocess.TimeoutExpired:
        proc.kill()
        print(f"\n❌ Upload timed out after {timeout_sec} s.", flush=True)
        return False
    except Exception as e:
        print(f"\n❌ Upload error: {e}", flush=True)
        return False

    if proc.returncode != 0:
        print(f"\n❌ Upload failed (curl exit {proc.returncode}).", flush=True)
        return False

    print("\n✅ Upload complete", flush=True)
    return True


# ═══════════════════════════════════════════════════════════════════════════════
#  FTPS — REMOTE FILE EXISTENCE CHECK
# ═══════════════════════════════════════════════════════════════════════════════

def check_remote_file_exists(filename: str) -> bool:
    """
    Return True if `filename` exists in the SD card root on the printer.
    Uses the FTPS SIZE command — one round-trip, no directory listing needed.
    """
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode    = ssl.CERT_NONE
    try:
        ftp = _ImplicitTLS(context=ctx)
        ftp.set_pasv(True)
        ftp.connect(host=IP, port=990, timeout=10)
        ftp.login(user="bblp", passwd=ACCESS_CODE)
        ftp.prot_p()
        ftp.size(filename)   # raises error_perm when file is absent
        ftp.quit()
        print(f"  [Remote file exists: {filename}]", flush=True)
        return True
    except ftplib.error_perm:
        print(f"  [Remote file not found: {filename}]", flush=True)
        return False
    except Exception as e:
        print(f"  [check_remote_file_exists error: {e}]", flush=True)
        return False


# ═══════════════════════════════════════════════════════════════════════════════
#  ONLINE MODEL SEARCH  —  Printables + MakerWorld via Playwright (free, no API keys)
# ═══════════════════════════════════════════════════════════════════════════════
#
#  Both platforms use Playwright browser automation (headless Chromium).
#    - No API keys required. Completely free.
#    - Falls back to the direct Printables GraphQL API if no key is set.
#
#  MakerWorld: uses the public /api/v1/search/design endpoint.
#    - No token required; works offline from Bambu's cloud.
#    - If a makerworld_token IS set it is sent as Bearer for higher rate limits.
#
#  Both functions add "image_url" to every result so the preview window can
#  show thumbnails.
# ═══════════════════════════════════════════════════════════════════════════════

PRINTABLES_GQL = "https://api.printables.com/graphql/"
# NOTE: The old public MakerWorld endpoint (makerworld.com/api/v1/search/design) is deprecated.
# No API keys or external services required.
# Playwright uses local Chromium browser to scrape search results.


# ─────────────────────────────────────────────────────────────────────────────
# Printables via Playwright browser automation
# ─────────────────────────────────────────────────────────────────────────────

def _search_printables_playwright(query: str, max_res: int = 5) -> list[dict]:
    """
    Scrape Printables search results using Playwright browser automation.
    Bypasses Cloudflare protection by using a real headless browser.

    Requires: playwright (pip install playwright)
    Browser install: python -m playwright install chromium
    """
    material = CONFIG["filament"]["material"]
    search_url = (
        f"https://www.printables.com/search/models"
        f"?q={requests.utils.quote(query)}"
        f"&material%5B%5D={requests.utils.quote(material)}"
        f"&sort=likes"
    )

    print(f"  [Printables Playwright] {search_url}", flush=True)

    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                viewport={"width": 1920, "height": 1080},
                locale="en-US",
            )
            page = context.new_page()

            # Navigate with longer timeout
            page.goto(search_url, wait_until="domcontentloaded", timeout=30000)

            # Wait for content to load — Printables uses React
            # Try multiple selectors with longer timeout
            selectors = [
                "[data-testid='model-card']",
                ".model-card",
                "[class*='model-card']",
                "a[href^='/model/']",
            ]

            found = False
            for sel in selectors:
                try:
                    page.wait_for_selector(sel, timeout=15000)
                    found = True
                    print(f"  [Printables: found cards with selector: {sel}]", flush=True)
                    break
                except Exception:
                    continue

            if not found:
                # Try waiting for network idle with longer timeout
                try:
                    page.wait_for_load_state("networkidle", timeout=20000)
                    print(f"  [Printables: waiting for networkidle]", flush=True)
                except Exception:
                    print(f"  [Printables: timeout waiting for content]", flush=True)
                    browser.close()
                    return []

            # Scroll to load more results
            for _ in range(3):
                page.evaluate("window.scrollBy(0, 800)")
                page.wait_for_timeout(500)

            # Extract data from the page
            results = page.evaluate("""
                () => {
                    const cards = document.querySelectorAll(
                        '[data-testid="model-card"], .model-card, [class*="model-card"], a[href^="/model/"]'
                    );

                    return Array.from(cards).slice(0, 5).map(card => {
                        // Find the closest card container if we matched an <a> tag
                        const container = card.closest('[class*="card"]') || card;

                        // Title
                        const titleEl = container.querySelector('h3, [class*="title"], [class*="name"]');
                        const title = titleEl ? titleEl.textContent.trim() : "Unknown";

                        // Author
                        const authorEl = container.querySelector('[class*="author"], [class*="creator"], [class*="user"]');
                        const author = authorEl ? authorEl.textContent.trim() : "unknown";

                        // Likes — Printables uses specific class names
                        let likes = 0;
                        const likesEl = container.querySelector('[class*="like"], [class*="heart"], [data-testid*="like"]');
                        if (likesEl) {
                            const text = likesEl.textContent || likesEl.getAttribute('aria-label') || '';
                            const match = text.match(/(\\d+)/);
                            likes = match ? parseInt(match[1]) : 0;
                        }

                        // Image
                        const imgEl = container.querySelector('img');
                        const image_url = imgEl ? imgEl.src : "";

                        // Link
                        const linkEl = container.querySelector('a[href^="/model/"]') || 
                                      (card.tagName === 'A' && card.href.includes('/model/') ? card : null);
                        const href = linkEl ? linkEl.getAttribute('href') : "";
                        const model_id = href ? href.split('/')[2] : "";

                        return {
                            name: title,
                            author: author,
                            likes: likes,
                            image_url: image_url,
                            model_id: model_id,
                            page_url: href ? "https://www.printables.com" + href : ""
                        };
                    }).filter(r => r.name !== "Unknown" && r.model_id);
                }
            """)

            browser.close()

            # Format results
            formatted = []
            for r in results:
                formatted.append({
                    "name": r["name"],
                    "author": r["author"],
                    "likes": r["likes"],
                    "source": "MakerWorld",
                    "url": r["page_url"],        # Page URL for browsing
                    "page_url": r["page_url"],
                    "file_type": "3mf",
                    "file_size": 0,
                    "model_id": r["model_id"],   # Keep this for future API use
                    "image_url": r["image_url"],
                })

            print(f"  [Printables Playwright: {len(formatted)} results]", flush=True)
            return formatted

    except ImportError as ie:
        print(f"  [Printables: playwright not installed — {ie}]", flush=True)
        print(f"  [Fix: pip install playwright && python -m playwright install chromium]", flush=True)
        return []
    except Exception as e:
        print(f"  [Printables Playwright error: {type(e).__name__}: {e}]", flush=True)
        return []

def search_printables(query: str) -> list[dict]:
    """Search Printables using Playwright browser automation."""
    return _search_printables_playwright(query, CONFIG["search"].get("max_results", 5))


# ─────────────────────────────────────────────────────────────────────────────
# MakerWorld — public search endpoint (no token required)
# ─────────────────────────────────────────────────────────────────────────────

def search_makerworld(query: str) -> list[dict]:
    """
    Search MakerWorld using Playwright browser automation.
    No API keys required — completely free, uses local headless browser.

    Requires: playwright (pip install playwright)
    Browser install: python -m playwright install chromium
    """
    max_res = CONFIG["search"].get("max_results", 5)

    search_url = (
        f"https://makerworld.com/en/search/models"
        f"?keyword={requests.utils.quote(query)}"
        f"&sort=likes"
    )

    print(f"  [MakerWorld Playwright] {search_url}", flush=True)

    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                viewport={"width": 1920, "height": 1080},
                locale="en-US",
            )
            page = context.new_page()

            # Navigate with longer timeout
            page.goto(search_url, wait_until="domcontentloaded", timeout=30000)

            # Wait for content — MakerWorld uses React
            selectors = [
                "[data-testid='model-card']",
                ".model-card",
                "[class*='model-card']",
                "a[href^='/en/models/']",
            ]

            found = False
            for sel in selectors:
                try:
                    page.wait_for_selector(sel, timeout=15000)
                    found = True
                    print(f"  [MakerWorld: found cards with selector: {sel}]", flush=True)
                    break
                except Exception:
                    continue

            if not found:
                try:
                    page.wait_for_load_state("networkidle", timeout=20000)
                    print(f"  [MakerWorld: waiting for networkidle]", flush=True)
                except Exception:
                    print(f"  [MakerWorld: timeout waiting for content]", flush=True)
                    browser.close()
                    return []

            # Scroll to load more results
            for _ in range(3):
                page.evaluate("window.scrollBy(0, 800)")
                page.wait_for_timeout(500)

            # Extract data with better likes handling
            results = page.evaluate("""
                () => {
                    const cards = document.querySelectorAll(
                        '[data-testid="model-card"], .model-card, [class*="model-card"], a[href^="/en/models/"]'
                    );

                    return Array.from(cards).slice(0, 5).map(card => {
                        const container = card.closest('[class*="card"]') || card;

                        // Title
                        const titleEl = container.querySelector('h3, [class*="title"], [class*="name"]');
                        const title = titleEl ? titleEl.textContent.trim() : "Unknown";

                        // Author
                        const authorEl = container.querySelector('[class*="author"], [class*="creator"], [class*="designer"]');
                        const author = authorEl ? authorEl.textContent.trim() : "unknown";

                        // Likes — try multiple selectors and extract numbers
                        let likes = 0;
                        const likesSelectors = ['[class*="like"]', '[class*="heart"]', '[class*="collect"]', '[data-testid*="like"]'];
                        for (const sel of likesSelectors) {
                            const el = container.querySelector(sel);
                            if (el) {
                                const text = el.textContent || el.getAttribute('aria-label') || '';
                                const match = text.match(/(\\d+)/);
                                if (match) {
                                    likes = parseInt(match[1]);
                                    break;
                                }
                            }
                        }

                        // Image
                        const imgEl = container.querySelector('img');
                        const image_url = imgEl ? imgEl.src : "";

                        // Link
                        const linkEl = container.querySelector('a[href^="/en/models/"]') || 
                                      (card.tagName === 'A' && card.href.includes('/models/') ? card : null);
                        const href = linkEl ? linkEl.getAttribute('href') : "";
                        const model_id = href ? href.split('/').pop() : "";

                        return {
                            name: title,
                            author: author,
                            likes: likes,
                            image_url: image_url,
                            model_id: model_id,
                            page_url: href ? "https://makerworld.com" + href : ""
                        };
                    }).filter(r => r.name !== "Unknown" && r.model_id);
                }
            """)

            browser.close()

            formatted = []
            for r in results:
                formatted.append({
                    "name": r["name"],
                    "author": r["author"],
                    "likes": r["likes"],
                    "source": "MakerWorld",
                    "url": r["page_url"],
                    "page_url": r["page_url"],
                    "file_type": "3mf",
                    "file_size": 0,
                    "model_id": r["model_id"],
                    "image_url": r["image_url"],
                })

            print(f"  [MakerWorld Playwright: {len(formatted)} results]", flush=True)
            return formatted

    except ImportError:
        print(f"  [MakerWorld: playwright not installed]", flush=True)
        print(f"  [Fix: pip install playwright && python -m playwright install chromium]", flush=True)
        return []
    except Exception as e:
        print(f"  [MakerWorld Playwright error: {e}]", flush=True)
        return []

def search_online(query: str) -> list[dict]:
    """
    Search both Printables and MakerWorld using Playwright browser automation.
    No API keys required — completely free, uses local headless browser.

    Requires: playwright, playwright-stealth
    Install: pip install playwright playwright-stealth
    Browser: python -m playwright install chromium
    """
    max_res = CONFIG["search"].get("max_results", 5)
    results: list[dict] = []

    print(f"  [search_online: Searching Printables + MakerWorld via Playwright]", flush=True)

    with ThreadPoolExecutor(max_workers=2) as ex:
        futures = {
            ex.submit(_search_printables_playwright, query, max_res): "printables",
            ex.submit(search_makerworld, query): "makerworld",
        }

        for fut in as_completed(futures):
            source_name = futures[fut]
            try:
                src_results = fut.result()
                if src_results:
                    print(f"  [search_online: {source_name} returned {len(src_results)} results]", flush=True)
                    results.extend(src_results)
                else:
                    print(f"  [search_online: {source_name} returned 0 results]", flush=True)
            except Exception as e:
                print(f"  [search_online error from {source_name}: {e}]", flush=True)

    # Deduplicate by (name + author)
    seen = set()
    deduped = []
    for r in results:
        key = (r.get("name", "").lower().strip(), r.get("author", "").lower().strip())
        if key not in seen:
            seen.add(key)
            deduped.append(r)

    deduped.sort(key=lambda x: x.get("likes", 0), reverse=True)
    final = deduped[:max_res]

    print(f"  [search_online: {len(final)} unique results after deduplication]", flush=True)
    return final

def _fetch_image_tk(url: str):
    """Download an image URL and return a tkinter PhotoImage, or None on error."""
    try:
        import urllib.request, io
        with urllib.request.urlopen(url, timeout=8) as resp:
            data = resp.read()
        # tkinter PhotoImage supports PNG and GIF natively; for JPEG we need Pillow
        try:
            from PIL import Image, ImageTk   # type: ignore
            img = Image.open(io.BytesIO(data)).convert("RGBA")
            img.thumbnail((220, 220))
            return ImageTk.PhotoImage(img)
        except ImportError:
            # Pillow not installed — try raw tkinter (PNG only)
            import tkinter as tk
            photo = tk.PhotoImage(data=data)
            return photo
    except Exception as e:
        print(f"  [Preview image fetch error: {e}]", flush=True)
        return None


_preview_window_ref: list = [None]   # [Tk root] — allows force-close from pick handler
def show_search_results_preview(results: list[dict]) -> None:
    """
    Spawn a non-blocking tkinter window showing thumbnails for the first 3
    results.  Closes itself after 30 s or when close_search_preview() is
    called.  Safe to call from any thread.
    """
    def _run():
        try:
            import tkinter as tk
            from tkinter import font as tkfont

            close_search_preview()   # kill any previous preview window

            root = tk.Tk()
            root.title("JARVIS · Search Results")
            root.configure(bg="#040d12")
            root.resizable(False, False)
            # Position top-right so it doesn't overlap the holographic UI
            root.geometry("+1300+40")
            root.attributes("-topmost", True)

            _preview_window_ref[0] = root

            # ── Title bar ─────────────────────────────────────────────────────
            hdr = tk.Label(
                root,
                text="◈  SEARCH RESULTS  ◈",
                fg="#00e5ff", bg="#040d12",
                font=("Consolas", 11, "bold"),
                pady=6,
            )
            hdr.pack(fill="x")

            top3   = results[:3]
            frames = []

            for i, res in enumerate(top3):
                frm = tk.Frame(root, bg="#071820", bd=1, relief="solid",
                               highlightbackground="#006070", highlightthickness=1)
                frm.pack(padx=10, pady=6, fill="x")

                # ── Option number badge ────────────────────────────────────────
                badge = tk.Label(
                    frm,
                    text=f"  OPTION {i+1}  ",
                    fg="#040d12", bg="#00e5ff",
                    font=("Consolas", 9, "bold"),
                    anchor="w",
                )
                badge.pack(fill="x")

                inner = tk.Frame(frm, bg="#071820")
                inner.pack(fill="x", padx=8, pady=6)

                # ── Thumbnail ──────────────────────────────────────────────────
                img_lbl = tk.Label(inner, bg="#071820",
                                   width=220, height=220,
                                   text="Loading…", fg="#006070",
                                   font=("Consolas", 8))
                img_lbl.pack(side="left", padx=(0, 10))

                # ── Text info ──────────────────────────────────────────────────
                info_frm = tk.Frame(inner, bg="#071820")
                info_frm.pack(side="left", fill="both", expand=True)

                name_lbl = tk.Label(
                    info_frm,
                    text=res["name"][:48],
                    fg="#00e5ff", bg="#071820",
                    font=("Consolas", 10, "bold"),
                    wraplength=260, justify="left", anchor="w",
                )
                name_lbl.pack(anchor="w")

                author_lbl = tk.Label(
                    info_frm,
                    text=f"by {res['author']}",
                    fg="#006070", bg="#071820",
                    font=("Consolas", 9),
                    anchor="w",
                )
                author_lbl.pack(anchor="w", pady=(2, 0))

                source_col = "#00ff80" if res["source"] == "Printables" else "#8844ff"
                source_lbl = tk.Label(
                    info_frm,
                    text=f"◉  {res['source'].upper()}",
                    fg=source_col, bg="#071820",
                    font=("Consolas", 9, "bold"),
                    anchor="w",
                )
                source_lbl.pack(anchor="w", pady=(2, 0))

                likes_lbl = tk.Label(
                    info_frm,
                    text=f"♥  {res['likes']:,} likes   [{res['file_type'].upper()}]",
                    fg="#ff8800", bg="#071820",
                    font=("Consolas", 9),
                    anchor="w",
                )
                likes_lbl.pack(anchor="w", pady=(2, 0))

                frames.append((img_lbl, res.get("image_url", "")))

            # ── Hint bar ──────────────────────────────────────────────────────
            hint = tk.Label(
                root,
                text='Say "option 1", "option 2", etc. to pick',
                fg="#006070", bg="#040d12",
                font=("Consolas", 8),
                pady=4,
            )
            hint.pack(fill="x")

            # ── Load thumbnails async inside tkinter ──────────────────────────
            _photo_refs: list = []   # keep strong refs so GC doesn't collect them

            def _load_thumbnails():
                for lbl, url in frames:
                    if not url:
                        lbl.config(text="No preview", fg="#003040")
                        continue
                    photo = _fetch_image_tk(url)
                    if photo:
                        _photo_refs.append(photo)
                        lbl.config(image=photo, text="", width=220, height=220)
                    else:
                        lbl.config(text="No preview", fg="#003040")

            root.after(100, lambda: threading.Thread(
                target=_load_thumbnails, daemon=True).start())

            # ── Auto-close after 30 s ─────────────────────────────────────────
            def _auto_close():
                try:
                    root.destroy()
                except Exception:
                    pass
                _preview_window_ref[0] = None

            root.after(30_000, _auto_close)

            root.mainloop()

        except Exception as e:
            print(f"  [Preview window error: {e}]", flush=True)
            _preview_window_ref[0] = None

    threading.Thread(target=_run, name="JARVIS-Preview", daemon=True).start()


def close_search_preview() -> None:
    """Destroy the current search preview window if it exists."""
    prev = _preview_window_ref[0]
    if prev is not None:
        try:
            prev.destroy()
        except Exception:
            pass
        _preview_window_ref[0] = None
 
 
def download_model_file(page_url: str, filename: str, source: str = "") -> str | None:
    """
    Download a 3MF/STL model file from an online source (MakerWorld or Printables).

    Args:
        page_url: The model page URL to download from.
        filename: The desired local filename.
        source: The source platform ("MakerWorld" or "Printables").

    Returns:
        Absolute path to the downloaded file, or None on failure.
    """
    # Ensure the local 3MF directory exists (always resolve to absolute so
    # OrcaSlicer can find the file regardless of the process working directory)
    dest_dir = (_SCRIPT_DIR / LOCAL_3MF_DIR).resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)

    dest_path = dest_dir / filename

    # Determine source if not explicitly provided
    src = source.lower()
    if not src:
        if "makerworld" in page_url.lower():
            src = "makerworld"
        elif "printables" in page_url.lower():
            src = "printables"
        else:
            src = "unknown"

    print(f"  [download_model_file] source={src}, url={page_url[:80]}...", flush=True)

    if "makerworld" in src:
        result = _download_makerworld(page_url, dest_path)
        if result and Path(result).exists():
            return str(result)
        return None

    elif "printables" in src:
        return _download_printables(page_url, dest_path)

    else:
        print(f"  [download_model_file] Unknown source '{source}', trying generic fetch...", flush=True)
        # Generic fallback: try to fetch the URL directly
        try:
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept": "application/octet-stream, */*",
            }
            r = requests.get(page_url, headers=headers, stream=True, timeout=60, allow_redirects=True)
            if r.status_code == 200:
                with open(dest_path, "wb") as f:
                    for chunk in r.iter_content(chunk_size=8192):
                        f.write(chunk)
                print(f"  [download_model_file] Generic download succeeded: {dest_path}", flush=True)
                return str(dest_path)
            else:
                print(f"  [download_model_file] Generic download failed: HTTP {r.status_code}", flush=True)
        except Exception as e:
            print(f"  [download_model_file] Generic download error: {e}", flush=True)
        return None


def _download_printables(page_url: str, dest_path: Path) -> str | None:
    """
    Download a 3MF from Printables using Playwright browser automation.
    Similar to _download_makerworld but adapted for Printables.com layout.
    """
    if not _PLAYWRIGHT_AVAILABLE:
        print("  [Printables: Playwright not installed, cannot download]", flush=True)
        return None

    try:
        from playwright.sync_api import sync_playwright

        print(f"  [Printables: navigating to {page_url}]", flush=True)

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                viewport={"width": 1920, "height": 1080},
                locale="en-US",
            )
            page = context.new_page()

            # Track download events
            download_event_fired: list = [False]
            def handle_download(download):
                print(f"  [PRINTABLES DOWNLOAD EVENT] {download.suggested_filename}", flush=True)
                download_event_fired[0] = True
                try:
                    download.save_as(str(dest_path))
                    print(f"  [PRINTABLES DOWNLOAD SAVED] {dest_path}", flush=True)
                except Exception as e:
                    print(f"  [PRINTABLES DOWNLOAD SAVE ERROR] {e}", flush=True)

            page.on("download", handle_download)

            # Navigate to model page
            page.goto(page_url, wait_until="domcontentloaded", timeout=30000)
            print(f"  [Printables: loaded {page.url}]", flush=True)

            try:
                page.wait_for_load_state("networkidle", timeout=15000)
            except Exception:
                pass

            # Printables download strategy: look for download buttons
            # Common selectors for Printables download area
            download_selectors = [
                "button:has-text('Download')",
                "a:has-text('Download')",
                "[data-testid*='download']",
                "[class*='download']",
                "button:has-text('3MF')",
                "a:has-text('3MF')",
            ]

            clicked = False
            for sel in download_selectors:
                try:
                    loc = page.locator(sel).first
                    if loc.is_visible(timeout=3000):
                        loc.click(timeout=5000)
                        clicked = True
                        print(f"  [Printables: clicked download via {sel}]", flush=True)
                        break
                except Exception:
                    continue

            if not clicked:
                # JS fallback: find any element with "download" and "3mf" text
                result = page.evaluate("""
                    () => {
                        const allElements = document.querySelectorAll('*');
                        for (const el of allElements) {
                            const text = (el.textContent || '').trim().toLowerCase();
                            if (text.includes('download') && (text.includes('3mf') || text.includes('stl'))) {
                                el.click();
                                return {clicked: true, text: text, tag: el.tagName};
                            }
                        }
                        return {clicked: false};
                    }
                """)
                if result.get('clicked'):
                    clicked = True
                    print(f"  [Printables: clicked via JS fallback]", flush=True)

            time.sleep(3.0)  # Wait for download to process

            # Check if download event saved the file
            if dest_path.exists():
                print(f"  [Printables: file saved via download event]", flush=True)
                browser.close()
                return str(dest_path)

            # Try to extract direct file URL from page
            if not download_event_fired[0]:
                print("  [Printables: no download event, trying URL extraction...]", flush=True)
                file_urls = page.evaluate("""
                    () => {
                        const urls = [];
                        document.querySelectorAll('a[href*=".3mf"], a[href*=".stl"], a[href*="download"]').forEach(a => {
                            urls.push({type: 'link', url: a.href, text: a.textContent});
                        });
                        document.querySelectorAll('[data-url*=".3mf"], [data-url*=".stl"]').forEach(el => {
                            urls.push({type: 'data-url', url: el.getAttribute('data-url')});
                        });
                        return urls;
                    }
                """)

                for url_info in file_urls:
                    url = url_info.get('url', '')
                    if url and url.startswith('http'):
                        try:
                            print(f"  [Printables: trying direct fetch: {url[:80]}...]", flush=True)
                            headers = {
                                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                                "Accept": "application/octet-stream, */*",
                                "Referer": page.url,
                            }
                            r = requests.get(url, headers=headers, stream=True, timeout=60, allow_redirects=True)
                            if r.status_code == 200:
                                with open(dest_path, "wb") as f:
                                    for chunk in r.iter_content(chunk_size=8192):
                                        f.write(chunk)
                                print(f"  [Printables: direct fetch succeeded: {dest_path}]", flush=True)
                                browser.close()
                                return str(dest_path)
                        except Exception as e:
                            print(f"  [Printables: direct fetch failed: {e}]", flush=True)

            browser.close()
            print("  [Printables: all download strategies failed]", flush=True)
            return None

    except ImportError:
        print("  [Printables: playwright not installed]", flush=True)
        return None
    except Exception as e:
        print(f"  [Printables download error: {type(e).__name__}: {e}]", flush=True)
        return None


def _mw_parse_page_data(page_url: str) -> dict:
    """
    Fetch the MakerWorld model page and extract design/profile IDs from the
    embedded __NEXT_DATA__ JSON blob.  No browser required.

    Returns a dict with keys: design_id, model_uid, profile_id (first/best),
    all_profile_ids, design_title.  All values may be None on failure.
    """
    import json as _json, re as _re

    result = {
        "design_id": None,
        "model_uid": None,
        "profile_id": None,
        "all_profile_ids": [],
        "design_title": "",
    }

    try:
        hdrs = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        }
        resp = requests.get(page_url, headers=hdrs, timeout=20)
        if resp.status_code != 200:
            print(f"  [MakerWorld page fetch HTTP {resp.status_code}]", flush=True)
            return result

        html = resp.text

        # Extract __NEXT_DATA__ JSON
        m = _re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, _re.DOTALL)
        if not m:
            print("  [MakerWorld: __NEXT_DATA__ not found in page]", flush=True)
            return result

        data = _json.loads(m.group(1))
        design = data["props"]["pageProps"]["design"]

        result["design_id"]    = design.get("id")
        result["design_title"] = design.get("title", "")

        # model_uid lives in the coverUrl path: .../model/<UID>/...
        cover = design.get("coverUrl", "")
        uid_m = _re.search(r"/model/([^/]+)/", cover)
        if uid_m:
            result["model_uid"] = uid_m.group(1)

        # Gather all print-profile IDs from instances list
        instances = design.get("instances", [])
        profile_ids = [inst["profileId"] for inst in instances if inst.get("profileId")]
        result["all_profile_ids"] = profile_ids

        # Prefer the defaultInstanceId's profileId, otherwise take the first
        default_id = design.get("defaultInstanceId")
        if default_id:
            for inst in instances:
                if inst.get("id") == default_id and inst.get("profileId"):
                    result["profile_id"] = inst["profileId"]
                    break
        if not result["profile_id"] and profile_ids:
            result["profile_id"] = profile_ids[0]

        print(
            f"  [MakerWorld page parsed] design_id={result['design_id']} "
            f"profile_id={result['profile_id']} "
            f"model_uid={result['model_uid']}",
            flush=True,
        )

    except Exception as e:
        print(f"  [MakerWorld page parse error: {e}]", flush=True)

    return result


def _mw_api_download(design_id: int, profile_id: int, dest_path: Path,
                     token: str = "") -> str | None:
    """
    Ask MakerWorld's API for a signed download URL and stream the file.

    Endpoint (no auth needed for free public models):
      GET /api/v1/model-service/design/{designId}/profile/{profileId}/download
    Response JSON:
      {"url": "https://makerworld.bblmw.com/...signed..."}
    """
    api_url = (
        f"https://makerworld.com/api/v1/model-service/design/"
        f"{design_id}/profile/{profile_id}/download"
    )
    hdrs = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Referer": f"https://makerworld.com/en/models/{design_id}",
        "Accept": "application/json, */*",
    }
    if token:
        hdrs["Authorization"] = f"Bearer {token}"

    print(f"  [MakerWorld API] GET {api_url}", flush=True)
    try:
        r = requests.get(api_url, headers=hdrs, timeout=20, allow_redirects=True)
        print(f"  [MakerWorld API] status={r.status_code}", flush=True)

        # The API may redirect straight to the file (302) or return JSON
        # with a "url" field.
        file_url = None

        if r.status_code == 200:
            ct = r.headers.get("content-type", "")
            if "json" in ct:
                payload = r.json()
                # Various field names seen in the wild
                file_url = (
                    payload.get("url")
                    or payload.get("downloadUrl")
                    or payload.get("fileUrl")
                    or payload.get("data", {}).get("url")
                )
            elif "octet-stream" in ct or "zip" in ct or "3mf" in ct:
                # The API returned the file body directly
                dest_path.write_bytes(r.content)
                print(f"  [MakerWorld API] file written directly: {dest_path}", flush=True)
                return str(dest_path)

        elif r.status_code in (301, 302, 303, 307, 308):
            file_url = r.headers.get("Location")

        if file_url:
            print(f"  [MakerWorld API] downloading from: {file_url[:100]}...", flush=True)
            dl = requests.get(file_url, headers=hdrs, stream=True, timeout=120, allow_redirects=True)
            if dl.status_code == 200:
                # Reject BOM/Excel — MakerWorld API sometimes resolves to xlsx
                dl_ct  = dl.headers.get("content-type", "").lower()
                dl_url = dl.url.lower()
                if ("spreadsheet" in dl_ct or "excel" in dl_ct
                        or dl_url.endswith(".xlsx") or dl_url.endswith(".xls")):
                    print(f"  [MakerWorld API] ❌ got Excel/BOM (ct={dl_ct}) — skipping", flush=True)
                    return None
                with open(dest_path, "wb") as f:
                    for chunk in dl.iter_content(chunk_size=65536):
                        f.write(chunk)
                # Post-save check: real 3MF has 3D model XML; BOM has xl/ tree
                import zipfile as _zf
                try:
                    with _zf.ZipFile(dest_path, "r") as z:
                        nl = [n.lower() for n in z.namelist()]
                        has_3d = any("3d" in n or ".model" in n or "model.xml" in n for n in nl)
                        has_xl = any(n.startswith("xl/") for n in nl)
                        if has_xl and not has_3d:
                            print(f"  [MakerWorld API] ❌ file is Excel BOM — discarding", flush=True)
                            dest_path.unlink(missing_ok=True)
                            return None
                except _zf.BadZipFile:
                    # The API returned something that is not a zip at all (e.g. an
                    # HTML error page or a raw binary STL).  Discard it so the
                    # caller falls through to Strategy 2 (Playwright).
                    print(
                        f"  [MakerWorld API] ❌ downloaded file is not a valid zip/3MF "
                        f"({dest_path.stat().st_size:,} bytes) — discarding",
                        flush=True,
                    )
                    dest_path.unlink(missing_ok=True)
                    return None
                except Exception:
                    pass  # unexpected; let the slicer decide
                print(f"  [MakerWorld API] saved to {dest_path}", flush=True)
                return str(dest_path)
            else:
                print(f"  [MakerWorld API] signed-URL fetch HTTP {dl.status_code}", flush=True)

    except Exception as e:
        print(f"  [MakerWorld API error: {e}]", flush=True)

    return None


def _download_makerworld(page_url: str, dest_path: Path) -> str | None:
    """
    Download a 3MF from MakerWorld.

    Strategy 1 (fast, no browser):
      • Parse the embedded __NEXT_DATA__ JSON to extract design/profile IDs.
      • Call the MakerWorld signed-URL API directly and stream the file.

    Strategy 2 (Playwright fallback):
      • Navigate to the model page in a headless browser.
      • Intercept HTTP *responses* (not requests) to capture the binary body
        when the download API call is made — this works even for XHR/blob
        downloads that never fire a browser download event.
      • Additionally listen for the Playwright download event as a bonus.
    """
    token = _load_makerworld_token()

    # ── Strategy 1: API without a browser ────────────────────────────────────
    print("  [MakerWorld] Strategy 1: parse page + direct API", flush=True)
    page_data = _mw_parse_page_data(page_url)
    design_id  = page_data["design_id"]
    profile_id = page_data["profile_id"]

    if design_id and profile_id:
        result = _mw_api_download(design_id, profile_id, dest_path, token)
        if result and Path(result).exists() and Path(result).stat().st_size > 1000:
            return result

        # Try remaining profile IDs (other print profiles on the same model)
        for alt_pid in page_data.get("all_profile_ids", []):
            if alt_pid == profile_id:
                continue
            print(f"  [MakerWorld] Trying alt profile_id={alt_pid}", flush=True)
            result = _mw_api_download(design_id, alt_pid, dest_path, token)
            if result and Path(result).exists() and Path(result).stat().st_size > 1000:
                return result
    else:
        print("  [MakerWorld] Could not parse design/profile IDs from page", flush=True)

    # ── Strategy 2: Playwright with response-body interception ───────────────
    if not _PLAYWRIGHT_AVAILABLE:
        print("  [MakerWorld: Playwright not installed, cannot use Strategy 2]", flush=True)
        return None

    print("  [MakerWorld] Strategy 2: Playwright + response interception", flush=True)
    try:
        from playwright.sync_api import sync_playwright

        # ── Persistent browser profile ────────────────────────────────────────
        # MakerWorld serves a stripped/preview file to unauthenticated requests.
        # We keep a persistent Chromium profile so the user only needs to log in
        # once; every subsequent download reuses the saved session (cookies, etc.)
        # Profile dir: ~\.jarvis\mw_profile  (created on first run)
        _mw_profile = Path.home() / ".jarvis" / "mw_profile"
        _mw_profile.mkdir(parents=True, exist_ok=True)
        _cookies_db = _mw_profile / "Default" / "Cookies"
        _first_run  = not _cookies_db.exists()

        if _first_run:
            print(
                "  [MakerWorld] First run — opening browser so you can log in.\n"
                "  Log into MakerWorld, then close the browser window to continue.",
                flush=True,
            )

        with sync_playwright() as p:
            # launch_persistent_context keeps cookies/localStorage between runs
            context = p.chromium.launch_persistent_context(
                user_data_dir=str(_mw_profile),
                headless=not _first_run,   # visible on first run for login
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
                viewport={"width": 1920, "height": 1080},
                locale="en-US",
                accept_downloads=True,
            )

            # Inject Bearer token as extra header when available (belt + braces)
            if token:
                context.set_extra_http_headers({"Authorization": f"Bearer {token}"})

            # On first run: send user to login page and wait for them to close
            if _first_run:
                login_page = context.new_page()
                login_page.goto("https://makerworld.com/en/login", timeout=30000)
                print("  [MakerWorld] Waiting for you to log in and close the browser…",
                      flush=True)
                # Block until all pages are closed (user closes the window)
                while context.pages:
                    try:
                        context.pages[0].wait_for_event("close", timeout=300_000)
                    except Exception:
                        break
                context.close()
                print("  [MakerWorld] Login saved. Re-running download with saved session.",
                      flush=True)
                # Re-open headless now that profile has credentials
                context = p.chromium.launch_persistent_context(
                    user_data_dir=str(_mw_profile),
                    headless=True,
                    user_agent=(
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/124.0.0.0 Safari/537.36"
                    ),
                    viewport={"width": 1920, "height": 1080},
                    locale="en-US",
                    accept_downloads=True,
                )
                if token:
                    context.set_extra_http_headers({"Authorization": f"Bearer {token}"})

            page = context.new_page()

            # ── Intercept RESPONSES to capture file bytes ─────────────────
            captured_file: list[bytes] = []

            def handle_response(response):
                """Save binary body of any response that looks like a 3MF/ZIP."""
                if captured_file:
                    return  # already got it
                try:
                    ct   = response.headers.get("content-type", "").lower()
                    url  = response.url.lower()
                    size = int(response.headers.get("content-length", "0") or "0")

                    is_binary = any(k in ct for k in [
                        "octet-stream", "zip", "3mf", "x-zip", "application/zip",
                    ])
                    looks_like_3mf = any(k in url for k in [
                        ".3mf", ".zip", "download", "profile", "model-service",
                    ])
                    # Hard reject: never capture Excel/BOM responses
                    is_bom = ("spreadsheet" in ct or "excel" in ct
                              or url.endswith(".xlsx") or url.endswith(".xls")
                              or "bom" in url)

                    if not is_bom and (is_binary or looks_like_3mf) and response.status == 200:
                        # Only capture if it is plausibly a real file (>10 KB)
                        if size == 0 or size > 10_000:
                            body = response.body()
                            if len(body) > 10_000:
                                captured_file.append(body)
                                print(
                                    f"  [MakerWorld S2] Captured response "
                                    f"{len(body):,} bytes from {response.url[:80]}",
                                    flush=True,
                                )
                except Exception as _re:
                    pass  # response body not yet available; ignore

            page.on("response", handle_response)

            # Navigate to page
            page.goto(page_url, wait_until="domcontentloaded", timeout=30000)
            try:
                page.wait_for_load_state("networkidle", timeout=15000)
            except Exception:
                pass

            # ── Click "Download 3MF" directly and wait for the download ────────
            # Programmatically clicking the "Download 3MF" element delivers the
            # correct file without needing to open the dropdown chevron first.
            # We use page.expect_download() so Playwright keeps the browser alive
            # until save_as() completes — without this the browser closes mid-save
            # and raises "Target page, context or browser has been closed".
            _3mf_selectors = [
                "text=Download 3MF",
                "li:has-text('Download 3MF')",
                "span:has-text('Download 3MF')",
                "[role='menuitem']:has-text('3MF')",
                "[role='option']:has-text('3MF')",
                "a:has-text('Download 3MF')",
                "button:has-text('Download 3MF')",
            ]

            download_saved = False
            for sel in _3mf_selectors:
                try:
                    loc = page.locator(sel).first
                    if not loc.is_visible(timeout=3000):
                        continue
                    text = (loc.text_content() or "").lower()
                    if "bom" in text or "source" in text:
                        continue
                    print(f"  [MakerWorld S2] clicking {sel!r} …", flush=True)
                    # expect_download keeps the browser open until save_as finishes
                    with page.expect_download(timeout=60000) as dl_info:
                        loc.click(timeout=5000)
                    dl = dl_info.value
                    print(f"  [MakerWorld S2] download event: {dl.suggested_filename}", flush=True)
                    dl.save_as(str(dest_path))
                    print(f"  [MakerWorld S2] saved → {dest_path}", flush=True)
                    download_saved = True
                    break
                except Exception as _de:
                    print(f"  [MakerWorld S2] {sel!r} failed: {_de}", flush=True)
                    continue

            # Fallback: if the click triggered a response interception instead
            if not download_saved and captured_file and not dest_path.exists():
                dest_path.write_bytes(captured_file[0])
                print(f"  [MakerWorld S2] saved intercepted bytes → {dest_path}", flush=True)

            context.close()

            if dest_path.exists():
                sz = dest_path.stat().st_size
                if sz < 50_000:
                    print(
                        f"  [MakerWorld S2] ⚠ file looks too small ({sz:,} bytes). "
                        f"Delete ~/.jarvis/mw_profile to force a fresh MakerWorld login.",
                        flush=True,
                    )
                if sz > 1000:
                    print(f"  [MakerWorld S2] success: {dest_path}", flush=True)
                    return str(dest_path)

            print("  [MakerWorld: all strategies failed]", flush=True)
            return None

    except ImportError:
        print("  [MakerWorld: playwright not installed]", flush=True)
        return None
    except Exception as e:
        print(f"  [MakerWorld download error: {type(e).__name__}: {e}]", flush=True)
        return None
         
# ═══════════════════════════════════════════════════════════════════════════════
#  FTPS FILE BROWSER  (SD-card fallback — implicit TLS on port 990)
# ═══════════════════════════════════════════════════════════════════════════════

class _ImplicitTLS(ftplib.FTP_TLS):
    """
    FTP_TLS subclass for implicit TLS (port 990).

    Bambu Lab P1S uses implicit TLS: the server expects TLS from byte 0,
    with no plain-text FTP greeting first.  The sock setter intercepts
    every socket assignment and wraps it in TLS immediately, so when
    ftplib.FTP.connect() sets self.sock = plain_socket the handshake
    happens before getresp() tries to read the welcome banner.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._sock = None

    @property
    def sock(self):
        return self._sock

    @sock.setter
    def sock(self, value):
        """Wrap every incoming socket in TLS immediately (implicit TLS)."""
        if value is not None and not isinstance(value, ssl.SSLSocket):
            value = self.context.wrap_socket(
                value,
                server_hostname=self.host,   # enables SNI
            )
        self._sock = value

    def ntransfercmd(self, cmd, rest=None):
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p:
            session = None
            if isinstance(self.sock, ssl.SSLSocket):
                session = self.sock.session
            conn = self.context.wrap_socket(
                conn,
                server_hostname=self.host,
                session=session,
            )
        return conn, size


def list_printer_files(directory: str = "/") -> list[str]:
    """Return printable file paths from the printer's SD card via FTPS."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode    = ssl.CERT_NONE

    results: list[str] = []
    try:
        ftp = _ImplicitTLS(context=ctx)
        ftp.set_pasv(True)

        print(f"  [Connecting to {IP}:990...]", flush=True)
        ftp.connect(host=IP, port=990, timeout=10)
        ftp.login(user="bblp", passwd=ACCESS_CODE)
        ftp.prot_p()

        entries = []
        ftp.retrlines("LIST", entries.append)

        for line in entries:
            parts = line.split(None, 8)
            if len(parts) < 9:
                continue
            name   = parts[8].strip()
            is_dir = line.startswith("d")
            full   = f"/{name}"

            if is_dir:
                try:
                    ftp.cwd(name)
                    sub_entries = []
                    ftp.retrlines("LIST", sub_entries.append)
                    for sub_line in sub_entries:
                        sp = sub_line.split(None, 8)
                        if len(sp) < 9:
                            continue
                        sub_name = sp[8].strip()
                        sub_full = f"{full.rstrip('/')}/{sub_name}"
                        if sub_name.lower().endswith((".gcode", ".3mf", ".gcode.gz")):
                            results.append(sub_full)
                    ftp.cwd("/")
                except ftplib.error_perm as e:
                    print(f"  [CWD {full} error: {e}]", flush=True)
            elif name.lower().endswith((".gcode", ".3mf", ".gcode.gz")):
                results.append(full)

        for folder in ["cache", "timelapse", "ipcam"]:
            try:
                ftp.cwd(folder)
                folder_entries = []
                ftp.retrlines("LIST", folder_entries.append)
                for line in folder_entries:
                    parts = line.split(None, 8)
                    if len(parts) < 9:
                        continue
                    name = parts[8].strip()
                    full = f"/{folder}/{name}"
                    if name.lower().endswith((".gcode", ".3mf", ".gcode.gz")):
                        results.append(full)
                ftp.cwd("/")
            except Exception as e:
                print(f"  [/{folder}/ error: {e}]", flush=True)

        ftp.quit()
        print(f"  [FTPS done — {len(results)} printable files]", flush=True)

    except Exception as e:
        import traceback
        print(f"  [FTPS error: {e}]", flush=True)
        traceback.print_exc()

    return results


# ═══════════════════════════════════════════════════════════════════════════════
#  MQTT PRINTER COMMANDS
# ═══════════════════════════════════════════════════════════════════════════════

_seq = 1000

def _next_seq() -> str:
    global _seq
    _seq += 1
    return str(_seq)


def _mqtt_publish(client, payload: dict):
    topic = f"device/{SERIAL}/request"
    print(f"\n📤 MQTT → {topic}", flush=True)
    print(json.dumps(payload, indent=2), flush=True)
    client.publish(topic, json.dumps(payload))


def cmd_start_print_sdcard(client, file_path: str,
                            bed_leveling: bool = True,
                            use_ams: bool = False,
                            timelapse: bool = False):
    """
    Send a print command for a file already on the printer's SD card.
    Used only for the SD-card fallback path.
    """
    filename = os.path.basename(file_path)
    if not file_path.startswith("/"):
        file_path = "/" + file_path

    if filename.lower().endswith((".gcode", ".gcode.gz")):
        sdcard_path = "/sdcard/" + filename.lstrip("/")
        payload = {
            "print": {
                "sequence_id": _next_seq(),
                "command":     "gcode_file",
                "param":       sdcard_path,
            }
        }
    else:
        encoded = file_path.replace(" ", "%20")
        url     = f"file:///sdcard{encoded}"
        payload = {
            "print": {
                "sequence_id":    _next_seq(),
                "command":        "project_file",
                "param":          "Metadata/plate_1.gcode",
                "url":            url,
                "project_id":     "0",
                "profile_id":     "0",
                "task_id":        "0",
                "subtask_id":     "0",
                "subtask_name":   "",
                "file":           "",
                "md5":            "",
                "timelapse":      timelapse,
                "bed_type":       "auto",
                "bed_leveling":   bed_leveling,
                "flow_cali":      False,
                "vibration_cali": True,
                "layer_inspect":  False,
                "use_ams":        use_ams,
            }
        }

    _mqtt_publish(client, payload)


def cmd_start_print_uploaded(client, remote_name: str,
                              bed_leveling: bool = True,
                              use_ams: bool = False,
                              timelapse: bool = False):
    """
    Print a file that was freshly uploaded to the SD card root via curl.
    Uses the  ftp:///filename  URL format confirmed working by test_print.py.
    """
    payload = {
        "print": {
            "sequence_id":    _next_seq(),
            "command":        "project_file",
            "param":          "Metadata/plate_1.gcode",
            "subtask_name":   remote_name,
            "file":           remote_name,
            "url":            f"ftp:///{remote_name}",   # ← the format that works
            "md5":            "",
            "project_id":     "0",
            "profile_id":     "0",
            "task_id":        "0",
            "subtask_id":     "0",
            "timelapse":      timelapse,
            "bed_type":       "auto",
            "bed_leveling":   bed_leveling,
            "bed_levelling":  bed_leveling,   # belt-and-suspenders
            "flow_cali":      True,
            "vibration_cali": True,
            "layer_inspect":  True,
            "use_ams":        use_ams,
        }
    }
    _mqtt_publish(client, payload)


def cmd_pause(client):
    print("⏸️ Pausing", flush=True)
    _mqtt_publish(client, {"print": {"sequence_id": _next_seq(), "command": "pause"}})

def cmd_resume(client):
    print("▶️ Resuming", flush=True)
    _mqtt_publish(client, {"print": {"sequence_id": _next_seq(), "command": "resume"}})

def cmd_stop(client):
    print("🛑 Stopping", flush=True)
    _mqtt_publish(client, {"print": {"sequence_id": _next_seq(), "command": "stop"}})

def cmd_light_on(client, led_node: str = "chamber_light"):
    _mqtt_publish(client, {
        "system": {
            "sequence_id": _next_seq(), "command": "ledctrl",
            "led_node": led_node, "led_mode": "on",
            "led_on_time": 500, "led_off_time": 500,
            "loop_times": 1, "interval_time": 1000,
        }
    })

def cmd_light_off(client, led_node: str = "chamber_light"):
    _mqtt_publish(client, {
        "system": {
            "sequence_id": _next_seq(), "command": "ledctrl",
            "led_node": led_node, "led_mode": "off",
            "led_on_time": 500, "led_off_time": 500,
            "loop_times": 1, "interval_time": 1000,
        }
    })


# ═══════════════════════════════════════════════════════════════════════════════
#  TTS
# ═══════════════════════════════════════════════════════════════════════════════

# Global TTS lock — ensures only one voice plays at a time.
_tts_lock = threading.Lock()

# Global speaking flag — set True while ffplay is active.
# record_turn() waits on this BEFORE opening the mic, but does NOT
# abort mid-listen when it fires — that was causing autonomous thoughts
# to immediately skip every user turn.
_is_speaking = False

# Tracks the last thing JARVIS said — used to detect if he asked a question.
_last_jarvis_text: str = ""

# Queue for autonomous thoughts that arrive while the user is being listened
# to.  They are drained and spoken after the turn is processed, not mid-listen.
_autonomous_thought_queue: queue.Queue = queue.Queue()

# Cooldown: prevent the same thought from repeating within 5 minutes.
_thought_last_spoken: dict = {}      # thought_text -> timestamp
_THOUGHT_COOLDOWN_SEC = 300          # 5 minutes

# Separate queue for episodic memory flashbacks — personal memories JARVIS
# surfaces proactively, mirroring the printer-thought system.
_memory_flashback_queue: queue.Queue = queue.Queue()
_flashback_last_spoken: dict  = {}   # memory label -> timestamp
_FLASHBACK_COOLDOWN_SEC = 600        # 10 minutes — personal memories surface less often

# ── JARVIS attention state machine ────────────────────────────────────────────
# States: "conversing" | "monitoring" | "idle"
_attention_state:     str   = "idle"
_last_user_speech_ts: float = 0.0
_CONVERSE_WINDOW_SEC: float = 30.0   # seconds after user speech before proactive mode

# Printer active states — used by monitor thread and drain gating
_ACTIVE_STATES = {"RUNNING", "PREPARE", "PAUSE", "PAUSED", "SLICING", "FINISH", "FAILED"}

# ── Episodic memory ────────────────────────────────────────────────────────────
_last_user_text: str = ""   # set by voice loop before dispatch; read by say()
_last_intent:    str = ""   # same


def _mark_user_spoke() -> None:
    """Call when a user utterance is processed — opens the conversation window."""
    global _attention_state, _last_user_speech_ts
    _last_user_speech_ts = time.time()
    _attention_state = "conversing"


def _in_conversation_window() -> bool:
    """True if user spoke within the last CONVERSE_WINDOW_SEC seconds."""
    return (time.time() - _last_user_speech_ts) < _CONVERSE_WINDOW_SEC


def _update_attention_state(gcode_state: str) -> None:
    """Recompute attention state from printer status + recency of user speech."""
    global _attention_state
    if _in_conversation_window():
        _attention_state = "conversing"
    elif gcode_state == "RUNNING":
        _attention_state = "monitoring"
    else:
        _attention_state = "idle"


def _load_memories() -> dict:
    """
    Load jarvis_memories.json.  Always returns a dict with the full scaffold,
    even if the file is missing, corrupt, or in an older format that lacks
    the 'conversations' or 'user_profile' keys.
    """
    _SCAFFOLD = {
        "user_profile": {
            "name":        "Gerald",
            "known_facts": [],
            "preferences": {},
        },
        "conversations": [],
    }
    data = {}
    try:
        if MEMORY_FILE.exists():
            data = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    # Ensure top-level scaffold keys are always present
    for k, v in _SCAFFOLD.items():
        data.setdefault(k, v)
    # Ensure user_profile sub-keys are present (old format may omit them)
    up = data["user_profile"]
    up.setdefault("name",        "Gerald")
    up.setdefault("known_facts", [])
    up.setdefault("preferences", {})
    return data


def _save_memories(data: dict) -> None:
    try:
        MEMORY_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                               encoding="utf-8")
    except Exception as e:
        print(f"  [Memory save error: {e}]", flush=True)


def _extract_user_profile(user_text: str, data: dict) -> bool:
    """
    Detect personal facts in user_text and commit them to data['user_profile'].
    Returns True if anything changed.
    """
    profile  = data.setdefault("user_profile", {"name": "Gerald",
                                                  "known_facts": [], "preferences": {}})
    facts    = profile.setdefault("known_facts", [])
    t        = user_text.lower().strip()
    changed  = False

    # ── Name detection ────────────────────────────────────────────────────────
    for phrase in ["my name is ", "call me ", "i am ", "i'm "]:
        idx = t.find(phrase)
        if idx != -1:
            after = user_text[idx + len(phrase):].strip()
            name  = after.split()[0].rstrip(".,!?") if after else ""
            _reserved = {
                "a", "an", "the", "just", "jarvis", "j.a.r.v.i.s",
                "j.a.r.v.i.s.", "jarvis.", "i", "me", "my", "sir",
                # common words misheard or grabbed from surrounding context
                "by", "looking", "good", "here", "there", "going", "fine",
                "okay", "ok", "now", "not", "at", "in", "on", "it", "all",
                "that", "this", "so", "too", "yet", "well", "back", "up",
                "out", "still", "also", "very", "sure", "right", "great",
                "trying", "thinking", "saying", "doing", "being", "ready",
                "actually", "honestly", "basically", "literally",
            }
            name_clean = name.lower().rstrip(".,!?")
            if len(name) >= 2 and name_clean not in _reserved:
                name = name.rstrip(".,!?")  # strip before capitalizing
                name_proper = " ".join(w.capitalize() for w in name.split())
                profile["name"] = name_proper
                fact = f"User's name is {name_proper}"
                if fact not in facts:
                    facts.append(fact)
                changed = True
                break

    # ── Explicit preference statements ────────────────────────────────────────
    pref_triggers = [
        "i always ", "i prefer ", "i like ", "i hate ", "i don't like ",
        "i never use ", "i always use ", "i usually ",
    ]
    for phrase in pref_triggers:
        idx = t.find(phrase)
        if idx != -1:
            after = user_text[idx:].strip().rstrip(".,!?")
            fact  = f"Preference: {after[:120]}"
            if fact not in facts:
                facts.append(fact)
                changed = True
            break

    # ── Named print events ("the dragon print", "the benchy test") ────────────
    import re
    named = re.findall(r"the ([a-z][a-z ]{1,30}?) (?:print|job|test|run)\b", t)
    for event_name in named:
        fact = f'Named print event: "{event_name.strip()}"'
        if fact not in facts:
            facts.append(fact)
            changed = True

    # Keep only the last 200 facts to prevent unbounded growth
    profile["known_facts"] = facts[-200:]
    return changed


def _log_turn(user_text: str, jarvis_text: str, intent: str,
               printer_state: dict) -> None:
    """
    Append one conversation turn to jarvis_memories.json.
    Called automatically from say() via the _last_user_text global.
    Non-blocking: any I/O error is silently printed, never raised.
    """
    if not user_text:          # skip autonomous/internal say() calls
        return
    try:
        data = _load_memories()

        # Profile extraction (side-effect: updates data in-place)
        _extract_user_profile(user_text, data)

        ts   = time.time()
        turn = {
            "ts":            ts,
            "dt":            time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts)),
            "user":          user_text,
            "jarvis":        jarvis_text[:2000],  # generous cap — we want full responses
            "intent":        intent,
            "printer_state": {
                "nozzle_temper":    printer_state.get("nozzle_temper", 0),
                "bed_temper":       printer_state.get("bed_temper", 0),
                "gcode_state":      printer_state.get("gcode_state", ""),
                "mc_percent":       printer_state.get("mc_percent", 0),
                "mc_remaining_time":printer_state.get("mc_remaining_time", 0),
                "subtask_name":     printer_state.get("subtask_name", ""),
            },
        }
        convs = data.setdefault("conversations", [])   # safe even on old-format files
        convs.append(turn)

        # Rolling window: keep last 2000 turns (~weeks of heavy use)
        if len(convs) > 2000:
            data["conversations"] = convs[-2000:]

        _save_memories(data)
    except Exception as e:
        print(f"  [_log_turn error: {e}]", flush=True)


def _search_memories(query: str, max_results: int = 8) -> list[dict]:
    """
    Keyword search over jarvis_memories.json conversations.
    Returns list of matching turns sorted by recency (newest first).
    Also matches on printer_state.subtask_name for named print events,
    and known_facts from user_profile.
    """
    data  = _load_memories()
    turns = data.get("conversations", [])
    facts = data.get("user_profile", {}).get("known_facts", [])

    q_words = set(query.lower().split()) - {"the", "a", "an", "is", "was",
                                             "do", "did", "you", "can", "me",
                                             "my", "what", "when", "how",
                                             "remember", "recall", "jarvis"}
    if not q_words:
        # If nothing meaningful left after stop-word removal, use full query words
        q_words = set(query.lower().split()) - {"the", "a", "an"}

    hits = []
    for turn in reversed(turns):     # newest first
        haystack = " ".join([
            turn.get("user", ""),
            turn.get("jarvis", ""),
            turn.get("printer_state", {}).get("subtask_name", ""),
        ]).lower()
        # Also include known facts in search surface
        facts_haystack = " ".join(facts).lower()
        score = sum(1 for w in q_words if w in haystack)
        score += sum(0.5 for w in q_words if w in facts_haystack)
        if score > 0:
            hits.append((score, turn))
        if len(hits) >= max_results * 3:  # over-fetch then trim
            break

    hits.sort(key=lambda x: -x[0])
    return [h[1] for h in hits[:max_results]]


def say(text: str, _ui_ref: list = [None]):
    """
    Speak `text` via edge-tts + ffplay.

    Mouth sync: while ffplay plays, a side-thread pushes synthetic amplitude
    envelopes into the UI waveform buffer so the holographic face mouth moves
    in time with speech.  The envelope is driven by syllable-rate energy
    (vowels open wide, consonants narrow) derived from the text itself.
    """
    global _is_speaking, _last_jarvis_text
    print(f"\nJARVIS: {text}\n", flush=True)
    _last_jarvis_text = text

    with _tts_lock:
        _is_speaking = True
        # ── Tell the holographic face to open its mouth ───────────────────
        _ui = _ui_ref[0]
        if _ui is not None:
            _ui.set_mode("speaking")
        try:
            async def _synth():
                tts = edge_tts.Communicate(text, TTS_VOICE)
                await tts.save(TMP_AUDIO)

            asyncio.run(_synth())

            # ── Build a per-character amplitude envelope ──────────────────────
            # Vowels → high amplitude (mouth open); consonants → lower.
            # This gives a rough but convincing phoneme rhythm.
            VOWELS = set("aeiouAEIOU")
            STOPS  = set("bpdtgkBPDTGK")    # plosives — brief silence
            chars  = [c for c in text if c.isalpha() or c in " ,.!?"]
            if not chars:
                chars = [" "]

            amp_seq = []
            for c in chars:
                if c in VOWELS:
                    amp_seq.append(0.75 + (hash(c) % 10) * 0.025)  # 0.75–1.00
                elif c in STOPS:
                    amp_seq.extend([0.0, 0.0, 0.55])                # burst
                elif c in " ,.!?":
                    amp_seq.extend([0.0, 0.0])                       # pause
                else:
                    amp_seq.append(0.35 + (hash(c) % 10) * 0.020)  # 0.35–0.55

            # ── Estimate playback duration from text length ───────────────────
            # edge-tts / GuyNeural speaks ~150 wpm → ~2.5 chars/sec
            # We spread amp_seq over that duration.
            words        = max(1, len(text.split()))
            est_dur_sec  = words / 2.7   # 2.7 words/sec ≈ 160 wpm
            push_hz      = 30            # 30 pushes/sec = ~33 ms per frame
            total_frames = max(1, int(est_dur_sec * push_hz))
            amp_len      = len(amp_seq)

            # ── Launch amplitude-push thread alongside ffplay ─────────────────
            stop_evt = threading.Event()

            def _push_envelope():
                ui = _ui_ref[0]
                if ui is None:
                    return
                for frame in range(total_frames):
                    if stop_evt.is_set():
                        break
                    # Map frame → position in amp_seq with slight smoothing
                    pos    = (frame / total_frames) * amp_len
                    idx    = int(pos) % amp_len
                    frac   = pos - int(pos)
                    nxt    = (idx + 1) % amp_len
                    amp    = amp_seq[idx] * (1 - frac) + amp_seq[nxt] * frac
                    # Add tiny jitter so the waveform looks alive
                    amp   += (hash((frame, idx)) % 7) * 0.015
                    amp    = max(0.0, min(1.0, amp))
                    ui.push_audio(amp)
                    time.sleep(1.0 / push_hz)
                # Fade out
                if _ui_ref[0]:
                    for _ in range(8):
                        if stop_evt.is_set():
                            break
                        _ui_ref[0].push_audio(0.0)
                        time.sleep(1.0 / push_hz)

            push_thread = threading.Thread(target=_push_envelope, daemon=True)
            push_thread.start()

            subprocess.run(
                ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", TMP_AUDIO],
                check=True,
            )
            stop_evt.set()
            push_thread.join(timeout=1.0)

        finally:
            _is_speaking = False
            # Return face to idle when speech ends
            if _ui_ref[0] is not None:
                _ui_ref[0].set_mode("idle")
            # Auto-log this turn to episodic memory (only if a user turn is active)
            try:
                chat = _chat_ref[0]
                ps   = chat.status.copy() if chat else {}
                _log_turn(_last_user_text, text, _last_intent, ps)
            except Exception:
                pass


# ═══════════════════════════════════════════════════════════════════════════════
#  STT — faster-whisper
# ═══════════════════════════════════════════════════════════════════════════════

def record_turn(whisper_model) -> tuple[str, str]:
    """
    Record from microphone and transcribe with faster-whisper.
    Returns (text, status) where status is 'ok' | 'timeout' | 'interrupt' | 'error'.
    """
    # ── Wait for JARVIS to finish speaking ────────────────────────────────────
    # Poll until TTS is done, then add a 0.6 s "breath" pause before opening
    # the mic so the last word of JARVIS's sentence isn't picked up.
    while _is_speaking:
        time.sleep(0.05)
    time.sleep(0.60)   # brief pause — gives user a natural moment to begin

    audio_buffer      = []
    speech_started    = False
    last_speech_time  = None
    start_time        = time.time()

    def callback(indata, frames, t, status):
        audio_buffer.append(indata.copy())

    stream = sd.InputStream(
        samplerate=SAMPLE_RATE,
        blocksize=4000,
        device=DEVICE_INDEX,
        dtype="float32",
        channels=1,
        callback=callback,
    )

    print("  [Listening...]", flush=True)

    with stream:
        while True:
            # NOTE: do NOT check _is_speaking here — autonomous thoughts that
            # fire mid-listen get queued and spoken after the user's turn.
            # Aborting here was causing every user turn to be skipped.

            if msvcrt.kbhit():
                key = msvcrt.getch()
                if key in (b't', b'T', b'\r', b'\n', b' '):
                    return "", "interrupt"

            time.sleep(0.05)
            now = time.time()

            if not audio_buffer:
                if not speech_started and (now - start_time) > LISTEN_TIMEOUT:
                    return "", "timeout"
                continue

            rms = np.sqrt(np.mean(audio_buffer[-1] ** 2))

            if rms >= ENERGY_THRESHOLD / 32768.0:
                speech_started    = True
                last_speech_time  = now
            elif speech_started and last_speech_time:
                if (now - last_speech_time) > SILENCE_CUTOFF:
                    break

            if not speech_started and (now - start_time) > LISTEN_TIMEOUT:
                return "", "timeout"

    audio = np.concatenate(audio_buffer).flatten().astype(np.float32)

    print("  [Transcribing...]", flush=True)
    try:
        segments, _ = whisper_model.transcribe(
            audio,
            language="en",
            initial_prompt=WHISPER_PROMPT,
            beam_size=5,           # more candidates = better accuracy (default is 5)
            best_of=5,             # sample 5 and pick best (helps on ambiguous audio)
            temperature=0.0,       # greedy decoding — deterministic, less hallucination
            vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=500),
            condition_on_previous_text=False,  # prevents snowballing errors
        )
        text = " ".join([seg.text.strip() for seg in segments]).strip()
        print(f"  [Whisper raw: '{text}']", flush=True)
    except Exception as e:
        print(f"  [Whisper error: {e}]", flush=True)
        return "", "error"

    corrected = correct_vosk_text(text)
    if corrected != text:
        print(f"  [corrected: '{text}' -> '{corrected}']", flush=True)

    return corrected, "ok"


# ═══════════════════════════════════════════════════════════════════════════════
#  JARVIS CORE
# ═══════════════════════════════════════════════════════════════════════════════

class BambuChat:

    def __init__(self):
        # MQTT client
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.client.tls_set(tls_version=ssl.PROTOCOL_TLS, cert_reqs=ssl.CERT_NONE)
        self.client.tls_insecure_set(True)
        self.client.username_pw_set("bblp", ACCESS_CODE)
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message

        self.status           = {}
        self.status_lock      = threading.Lock()
        self.mqtt_connected   = False

        # File cache (SD card)
        self._file_cache: list[str] = []
        self._cache_time: float     = 0

        # Pending print confirmation
        self._pending_file:          str | None = None
        self._pending_is_local:      bool       = False  # True  = slice+upload
        self._pending_remote_exists: bool       = False  # pre-sliced copy on SD
        self._pending_remote_name:   str | None = None   # sanitised remote name

        # Online search result selection
        self._search_results: list[dict] = []   # current result set
        self._search_query:   str        = ''   # what was searched
        self._awaiting_pick:  bool       = False

        # Manual download confirmation (user downloads from browser themselves)
        self._awaiting_download_confirm: bool       = False
        self._chosen_for_download:       dict       = {}

        # Quantum stack (GhostManifold + MemoryRings + HolographicUI)
        print("Initializing Quantum Ghost Manifold stack...", flush=True)
        self.manifold, self.rings, self.ui = build_jarvis_quantum_stack(CONFIG)
        print("Quantum stack ready.", flush=True)

        # Whisper
        print(f"Loading faster-whisper ({WHISPER_MODEL_SIZE})...", flush=True)
        self.whisper_model = WhisperModel(
            WHISPER_MODEL_SIZE,
            device=WHISPER_DEVICE,
            compute_type=WHISPER_COMPUTE,
        )
        print("Whisper ready.", flush=True)

        # ── Load user name from memory before building the system prompt ─────
        # MEMORY_FILE is now script-relative so this always resolves correctly.
        # We read it directly (not via _load_memories()) to get a clean name
        # without any side-effects from the full memory loader.
        _startup_name = "Gerald"
        try:
            _mem_raw = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
            _stored  = _mem_raw.get("user_profile", {}).get("name", "").strip()
            _bad     = {
                "", "mister stark", "gerald", "jarvis", "j.a.r.v.i.s",
                # single common words that the name detector might grab incorrectly
                "by", "looking", "good", "here", "there", "going", "fine",
                "okay", "ok", "now", "not", "at", "in", "on", "it", "all",
                "that", "this", "so", "too", "yet", "well", "back", "up",
                "out", "still", "also", "very", "sure", "right", "great",
            }
            if _stored and _stored.lower() not in _bad:
                _startup_name = _stored
        except Exception as _e:
            print(f"  [Name load warning: {_e}]", flush=True)

        _name_rule = (
            f"3) Call them \'{_startup_name}\' (they told you their name)."
            if _startup_name != "Gerald"
            else "3) Call them \'Gerald\'."
        )
        print(f"  [Startup name resolved: \'{_startup_name}\']", flush=True)

        self.history = [{
            "role": "system",
            "content": (
                "You are JARVIS, a sarcastic but helpful 3D printer assistant. "
                "Your boss talks to you by voice. You read your own sensor data. "
                f"Rules: 1) Short replies, 1-2 sentences max. 2) No emojis. "
                f"{_name_rule} "
                "4) Report ONLY exact sensor values when asked, never invent numbers. "
                "5) If asked to do something mechanical say you can't move your own motors. "
                "6) When confirming a print, read back only the short filename, not the full path."
            ),
        }]

    def _name(self) -> str:
        """Return the user's current name from episodic memory."""
        try:
            return _load_memories().get("user_profile", {}).get("name", "Gerald")
        except Exception:
            return "Gerald"

    # ── MQTT callbacks ───────────────────────────────────────────────────────

    def _on_connect(self, client, userdata, flags, rc, properties=None):
        if rc == 0:
            self.mqtt_connected = True
            client.subscribe(f"device/{SERIAL}/report")

    def _on_message(self, client, userdata, msg):
        try:
            data = json.loads(msg.payload)
            if "print" in data:
                with self.status_lock:
                    self.status.update(data["print"])
                # Push live printer state to holographic UI
                s = data["print"]
                if self.ui:
                    self.ui.update_printer_state(
                        nozzle      = float(s.get("nozzle_temper", 0)),
                        bed         = float(s.get("bed_temper", 0)),
                        nozzle_tgt  = float(s.get("nozzle_target_temper", 0)),
                        bed_tgt     = float(s.get("bed_target_temper", 0)),
                        progress    = float(s.get("mc_percent", 0)) / 100.0,
                        printing    = s.get("gcode_state", "") == "RUNNING",
                    )
                    self.ui.update_gcode_state(s.get("gcode_state", "IDLE"))
                    # Push extended telemetry for HUD readouts
                    self.ui.state.update_telemetry(
                        wifi_signal   = str(s.get("wifi_signal", "N/A")),
                        layer_num     = int(s.get("layer_num", 0)),
                        layer_total   = int(s.get("total_layer_num", 0)),
                        speed_level   = int(s.get("spd_lvl", 100)),
                        fan_speed     = int(s.get("fan_speed", 0)),
                        print_error   = int(s.get("print_error", 0)),
                        chamber_temp  = float(s.get("chamber_temper", 0)),
                        subtask_name  = str(s.get("subtask_name", "")),
                        mc_remaining  = int(s.get("mc_remaining_time", 0)),
                    )
                    self.ui.state.update_connection(True)
                    # Update top status text with live state
                    gcode = s.get("gcode_state", "IDLE")
                    if gcode == "RUNNING":
                        sub = s.get("subtask_name", "Printing")
                        self.ui.state.update_top_status(f"PRINTING: {sub[:20]}")
                    elif gcode == "PAUSE":
                        self.ui.state.update_top_status("PAUSED")
                    elif gcode == "FINISH":
                        self.ui.state.update_top_status("PRINT COMPLETE")
                    else:
                        self.ui.state.update_top_status("CONNECTED")
        except Exception:
            pass

    def connect_mqtt(self, retries: int = 3, retry_delay: float = 3.0) -> bool:
        """
        Try to connect up to `retries` times.  Returns True on success.
        On each failure waits `retry_delay` seconds before the next attempt.
        """
        for attempt in range(1, retries + 1):
            try:
                print(f"  [MQTT] Connecting to {IP}:8883  (attempt {attempt}/{retries})…",
                      flush=True)
                self.client.connect(IP, 8883, keepalive=60)
            except TimeoutError:
                print(f"  [MQTT] Timed out — check printer IP ({IP}), "
                      "LAN Only mode ON, same network.", flush=True)
            except ConnectionRefusedError:
                print(f"  [MQTT] Connection refused — printer may be off or "
                      "LAN mode disabled.", flush=True)
            except OSError as e:
                print(f"  [MQTT] Network error: {e}", flush=True)
            else:
                # TCP connect succeeded — wait for CONNACK
                self.client.loop_start()
                for _ in range(20):
                    if self.mqtt_connected:
                        print("  [MQTT] Connected.", flush=True)
                        return True
                    time.sleep(0.5)
                print("  [MQTT] TCP OK but no CONNACK — wrong access code?",
                      flush=True)
                self.client.loop_stop()
                self.mqtt_connected = False

            if attempt < retries:
                print(f"  [MQTT] Retrying in {retry_delay:.0f}s…", flush=True)
                time.sleep(retry_delay)

        return False

    # ── Printer status ────────────────────────────────────────────────────────

    def get_status_text(self) -> str:
        with self.status_lock:
            s = self.status.copy()
        parts = [
            f"state={s.get('gcode_state', 'IDLE')}",
            f"nozzle={s.get('nozzle_temper', 0):.1f}C",
            f"bed={s.get('bed_temper', 0):.1f}C",
            f"wifi={s.get('wifi_signal', 'N/A')}",
        ]
        if s.get("mc_percent", 0) > 0:
            parts.append(f"progress={s['mc_percent']}%")
        if s.get("mc_remaining_time", 0) > 0:
            parts.append(f"remaining={s['mc_remaining_time']}min")
        return " | ".join(parts)

    # ── SD card file list ─────────────────────────────────────────────────────

    def get_sdcard_files(self, force: bool = False) -> list[str]:
        age = time.time() - self._cache_time
        if force or age > 300 or not self._file_cache:
            print("  [Refreshing SD card file list...]", flush=True)
            self._file_cache = list_printer_files("/")
            self._cache_time = time.time()
        return self._file_cache

    # ── Ollama ────────────────────────────────────────────────────────────────

    def ask_ollama(self, user_text: str, extra_context: str = "") -> str:
        status         = self.get_status_text()
        mem_resp       = self.rings.query(user_text)
        memory_context = mem_resp.as_llm_context()

        # ── Recent episodic context (last 6 turns for conversational continuity) ──
        try:
            _mem_data   = _load_memories()
            _recent     = _mem_data.get("conversations", [])[-6:]
            if _recent:
                recent_lines = []
                for t in _recent:
                    u = t.get("user", "")[:80]
                    j = t.get("jarvis", "")[:80]
                    dt = t.get("dt", "")
                    recent_lines.append(f"[{dt}] User: {u} | JARVIS: {j}")
                recent_block = "\n".join(recent_lines)
            else:
                recent_block = ""
        except Exception:
            recent_block = ""

        messages = self.history.copy()

        # ── Keep the system prompt's name rule current ────────────────────────
        # The system message is built once at startup; if the user later states
        # their name we patch the live history[0] so Ollama always sees the
        # latest name without needing a restart.
        _current_name = self._name()
        _sys = messages[0]["content"]
        import re as _re
        _sys = _re.sub(
            r"3\) Call them '[^']*'[^.]*\.",
            f"3) Call them '{_current_name}' (they told you their name).",
            _sys,
        )
        messages[0] = {"role": "system", "content": _sys}

        parts    = [f"[Sensors: {status}]"]
        if recent_block:
            parts.append(f"[Recent conversation history:\n{recent_block}]")
        if memory_context:
            parts.append(memory_context)
        if extra_context:
            parts.append(extra_context)
        parts.append(f"Boss says: {user_text}")

        messages.append({"role": "user", "content": "\n".join(parts)})

        try:
            r = requests.post(
                OLLAMA_URL,
                json={
                    "model":    MODEL,
                    "messages": messages,
                    "stream":   False,
                    "options":  {"temperature": TEMPERATURE, "top_p": TOP_P, "top_k": TOP_K},
                },
                timeout=30,
            )
            reply = r.json().get("message", {}).get("content", "").strip()
        except requests.exceptions.ConnectionError:
            reply = "Ollama is offline, boss."
        except Exception as e:
            reply = f"Brain glitch: {e}"

        self.history.append({"role": "user",      "content": user_text})
        if reply:
            self.history.append({"role": "assistant", "content": reply})
        if len(self.history) > 22:
            self.history = [self.history[0]] + self.history[-20:]

        return reply

    # ══════════════════════════════════════════════════════════════════════════
    #  PRINT INTENT HANDLER
    #
    #  Priority:  1. Local 3MF/ folder  →  slice + upload + print
    #             2. SD card            →  print directly from card
    # ══════════════════════════════════════════════════════════════════════════

    def handle_print_intent(self, query: str) -> str:
        # Normalise query
        clean = query.lower().strip()
        for strip_word in ["a ", "an ", "the ", "me ", "us ", "please ",
                           "jarvis ", "jarvis, ", "hey ", "hey, "]:
            if clean.startswith(strip_word):
                clean = clean[len(strip_word):]
        clean = clean.strip('.!?,"').strip()

        print(f"  [Print search: raw='{query}' cleaned='{clean}']", flush=True)

        # ── 0a. Strip search/find preambles so fuzzy match gets just the noun ──
        # e.g. "can you search me for a minion sprinter model" → "minion sprinter"
        _PRE_PATTERNS = [
            r"^(?:can you |could you |please |hey\s+)?search\s+(?:me\s+)?for\s+(?:a |an |the |me\s+)?",
            r"^(?:can you |could you |please |hey\s+)?find\s+(?:me\s+)?(?:a |an |the )?",
            r"^(?:can you |could you |please |hey\s+)?look\s+(?:up|for)\s+(?:a |an |the )?",
            r"^(?:can you |could you |please )?search\s+",
            r"^(?:hey\s+)?jarvis,?\s+",
            r"^(?:a |an |the |me |us |please |hey |can you |could you )+",
        ]
        for _pre in _PRE_PATTERNS:
            _pm = re.match(_pre, clean, re.IGNORECASE)
            if _pm:
                _stripped = clean[_pm.end():].strip()
                if _stripped:          # only accept if something remains
                    clean = _stripped
                    print(f"  [Preamble stripped → '{clean}']", flush=True)
                    break
        # Also drop trailing generic suffixes like "model", "figure", "toy"
        clean = re.sub(
            r"\s+(?:model|figure|toy|file|print|object|thing|3d\s+print)s?\s*$",
            "", clean, flags=re.IGNORECASE
        ).strip()

        # ── 0b. Guard: bare pronouns / stop-words → online search ──────────────
        _STOP_QUERIES = {"it", "one", "this", "that", "them", "those", "these",
                         "something", "anything", "file", "model", "print", "a",
                         "me", "us", "you", ""}
        if clean in _STOP_QUERIES or len(clean) <= 2:
            print(f"  [Query '{clean}' is non-specific — going straight to online search]",
                  flush=True)
            _noun_pat = r"(?:search(?:\s+me)?\s+for|find(?:\s+me)?|look\s+(?:up|for))\s+(?:a |an |the )?([\w]+(?:\s[\w]+){0,4})\s+(?:model|figure|toy|file|thing|object)"
            _nm = re.search(_noun_pat, query.lower())
            if _nm:
                clean = _nm.group(1).strip()
                print(f"  [Re-extracted subject: '{clean}']", flush=True)
            return self.handle_online_search(clean)

        # ── 1. Search local 3MF/ folder ──────────────────────────────────────
        local_files = find_local_3mf_files()
        local_match = None
        if local_files:
            print(f"  [Local 3MF files found: {len(local_files)}]", flush=True)
            local_match = fuzzy_match_file(clean, local_files)
            if local_match:
                short       = os.path.basename(local_match)
                safe_stem   = Path(local_match).stem.replace(" ", "_")
                remote_name = f"{safe_stem}.gcode.3mf"

                self._pending_file        = local_match
                self._pending_is_local    = True
                self._pending_remote_name = remote_name

                # Check if a pre-sliced copy already lives on the printer
                print(f"  [Checking SD card for: {remote_name}]", flush=True)
                remote_exists = check_remote_file_exists(remote_name)
                self._pending_remote_exists = remote_exists

                if remote_exists:
                    return (
                        f"I found '{short}' locally. "
                        f"There's also a pre-sliced copy '{remote_name}' already on the printer "
                        "from a previous upload. "
                        "Say 'existing' to print the one already on the printer, "
                        "'fresh' to re-slice and upload a new copy, "
                        "or 'cancel'."
                    )
                return (
                    f"I found '{short}' on your machine. "
                    "Should I slice it and send it to the printer? "
                    "Say yes to confirm or no to cancel."
                )
            else:
                print(f"  [No local match for '{clean}' — trying SD card]", flush=True)

        # ── 2. SD card fallback ──────────────────────────────────────────────
        sd_files = self.get_sdcard_files()
        if not sd_files:
            # SD unreachable — go straight to online search
            print(f"  [SD card unreachable — falling through to online search]", flush=True)
            return self.handle_online_search(clean)

        sd_match = fuzzy_match_file(clean, sd_files)
        if not sd_match:
            scored = sorted(
                [(difflib.SequenceMatcher(None, clean.lower(),
                   os.path.basename(f).lower()).ratio(), f) for f in sd_files],
                reverse=True
            )
            print(f"  [SD best candidates: {scored[:3]}]", flush=True)
            # ── 3. Online search fallback ─────────────────────────────────────
            return self.handle_online_search(clean)

        short = os.path.basename(sd_match)
        self._pending_file          = sd_match
        self._pending_is_local      = False
        self._pending_remote_exists = False
        self._pending_remote_name   = None
        print(f"  [SD card match: {sd_match}]", flush=True)
        return (
            f"I found '{short}' on the SD card. "
            "Shall I print it, or were you just curious? "
            "Say yes to confirm or no to cancel."
        )

    # ── Pending-state helpers ────────────────────────────────────────────────

    def _clear_pending(self):
        """Reset all pending-print state vars atomically."""
        self._pending_file          = None
        self._pending_is_local      = False
        self._pending_remote_exists = False
        self._pending_remote_name   = None

    def _print_existing_remote(self) -> str:
        """Print the pre-sliced copy already on the printer — no upload needed."""
        remote_name = self._pending_remote_name
        short       = os.path.basename(self._pending_file)
        self._clear_pending()
        print(f"  [Printing existing remote: {remote_name}]", flush=True)
        try:
            cmd_start_print_uploaded(self.client, remote_name)
            return (
                f"Printing '{remote_name}' straight from the printer's SD card. "
                f"Skipped the slicing — efficiency at its finest, {self._name()}."
            )
        except Exception as e:
            return f"Found the file but the start command failed: {e}"

    # ── Confirm print ─────────────────────────────────────────────────────────

    def confirm_print(self) -> str:
        """Simple yes/no path — no pre-existing remote copy involved."""
        path     = self._pending_file
        is_local = self._pending_is_local
        short    = os.path.basename(path)
        self._clear_pending()

        if is_local:
            return self._slice_upload_and_print(path)
        else:
            print(f"  [SD card print: {path}]", flush=True)
            try:
                cmd_start_print_sdcard(self.client, path)
                return (
                    f"Alright, '{short}' is queued from the SD card. "
                    "Try not to open the door while it's running."
                )
            except Exception as e:
                return f"Something went wrong sending the command: {e}"

    def _slice_upload_and_print(self, local_path: str) -> str:
        """Full local-file print flow: slice → upload via curl → MQTT."""
        short       = os.path.basename(local_path)
        stem        = Path(local_path).stem
        safe_stem   = stem.replace(" ", "_")          # curl rejects spaces in URLs (exit code 3)
        sliced_path = str((_SCRIPT_DIR / f"__sliced_{safe_stem}.gcode.3mf").resolve())
        remote_name = f"{safe_stem}.gcode.3mf"

        say(f"Slicing {short}, please hold on, {self._name()}.")

        # ── Slice ─────────────────────────────────────────────────────────────
        if not slice_with_orca(local_path, sliced_path):
            return (
                f"Slicing failed, {self._name()}. "
                "Make sure OrcaSlicer or Bambu Studio is installed and the 3MF has embedded print settings."
            )

        # ── Upload ────────────────────────────────────────────────────────────
        say("Slicing done. Uploading to the printer now.")
        if not upload_with_curl(IP, ACCESS_CODE, sliced_path, remote_name):
            if os.path.exists(sliced_path):
                os.remove(sliced_path)
            return f"Upload to the printer failed, {self._name()}. Check the network and curl installation."

        # ── Clean up temp file ────────────────────────────────────────────────
        try:
            os.remove(sliced_path)
        except Exception:
            pass

        # ── MQTT print command ────────────────────────────────────────────────
        print(f"  [Sending print command for: {remote_name}]", flush=True)
        try:
            cmd_start_print_uploaded(self.client, remote_name)
            return (
                f"'{short}' is sliced, uploaded, and printing. "
                f"Try not to waste the filament, {self._name()}."
            )
        except Exception as e:
            return f"The file made it to the printer but the start command failed: {e}"

    def cancel_pending(self) -> str:
        self._clear_pending()
        self._search_results = []
        self._awaiting_pick  = False
        self._awaiting_download_confirm = False
        self._chosen_for_download = {}
        close_search_preview()
        return "Fine. Print cancelled. Probably for the best."
 
    # ── Online search ─────────────────────────────────────────────────────────
 
    def handle_online_search(self, query: str) -> str:
        mat     = CONFIG["filament"]["material"]
        printer = CONFIG["printer"]["model"]
        say(
            f"Nothing found locally or on the card. "
            f"Searching online for '{query}' — {printer}, {mat}..."
        )
        results = search_online(query)
        if not results:
            self._awaiting_pick = False
            close_search_preview()
            return (
                f"I searched Printables and MakerWorld for '{query}' and "
                f"came up empty, {self._name()}. Try different keywords."
            )
        self._search_results = results
        self._search_query   = query
        self._awaiting_pick  = True

        # ── Show thumbnail preview window ─────────────────────────────────────
        show_search_results_preview(results)

        lines = [f"Found {len(results)} option{'s' if len(results)>1 else ''}."]
        for i, r in enumerate(results[:3], 1):
            ft   = r["file_type"].upper()
            size = f", {r['file_size']//1024} KB" if r.get("file_size") else ""
            lines.append(
                f"Option {i}: {r['name']} by {r['author']}, "
                f"{r['likes']:,} likes on {r['source']}, {ft}{size}."
            )
        if len(results) > 3:
            lines.append(
                f"Plus {len(results)-3} more. "
                "Say a number to pick, more for the rest, or cancel."
            )
        else:
            lines.append("Say a number to pick one. You can also say cancel.")
        return " ".join(lines)
 
    def handle_pick_result(self, text: str) -> str:
        results = self._search_results
        t = text.lower().strip()

        # ── Cancel check (safety net in case the gate above missed it) ────────
        if any(w in t for w in ["cancel", "never mind", "forget", "abort", "nope", "no"]):
            self._search_results = []
            self._awaiting_pick  = False
            close_search_preview()
            return f"Search cancelled. Shout if you change your mind, {self._name()}."

        ordinal_map = {
            # Standard words
            "first": 0, "one": 0,
            "second": 1, "two": 1,
            "third": 2, "three": 2,
            "fourth": 3, "four": 3,
            "fifth": 4, "five": 4,
            # Whisper mishearings of "two" (very common)
            "to": 1, "too": 1, "tue": 1, "tu": 1,
            "t-w-o": 1, "t w o": 1,
            # Whisper mishearings of "three" (very common: "tree")
            "tree": 2, "thr": 2, "free": 2,
            "t-h-r-e-e": 2, "t h r e e": 2,
            # Whisper mishearings of "four"
            "for": 3, "fore": 3,
            # Whisper mishearings of "one"
            "won": 0, "wan": 0,
        }
        idx = None
        # Longest-match first so "three" beats "thr" etc.
        for word in sorted(ordinal_map, key=len, reverse=True):
            if word in t:
                idx = ordinal_map[word]
                break
        if idx is None:
            m = re.search(r'\b([1-5])\b', t)
            if m:
                idx = int(m.group(1)) - 1

        if idx is None or idx >= len(results):
            return (
                f"I need a number between 1 and {len(results)}, {self._name()}. "
                "Which option? You can also say cancel."
            )
 
        chosen               = results[idx]
        self._search_results = []
        self._awaiting_pick  = False
        close_search_preview()

        # ── Open the model page in the user's real browser ────────────────────
        # Automated downloads are unreliable (auth, anti-bot, file variants).
        # Instead: open the page, let the user download to the 3MF folder,
        # then say "ready" and JARVIS picks up the newest file automatically.
        import webbrowser
        webbrowser.open(chosen["url"])

        self._chosen_for_download       = chosen
        self._awaiting_download_confirm = True

        safe     = re.sub(r'[^A-Za-z0-9_\-]', '_', chosen['name'])[:40]
        dest_dir = (_SCRIPT_DIR / LOCAL_3MF_DIR).resolve()
        return (
            f"I've opened '{chosen['name']}' in your browser. "
            f"Download the 3MF to {dest_dir}, "
            "then say 'ready' and I'll slice and send it."
        )

    def handle_download_confirm(self) -> str:
        """
        Called when the user says 'ready' (or 'done' / 'ok') after manually
        downloading a file to the 3MF folder.  Picks the newest file in that
        folder and kicks off the standard slice → upload → print flow.
        """
        self._awaiting_download_confirm = False
        chosen   = self._chosen_for_download
        self._chosen_for_download = {}

        dest_dir = (_SCRIPT_DIR / LOCAL_3MF_DIR).resolve()
        candidates = sorted(
            [f for f in dest_dir.iterdir()
             if f.suffix.lower() in (".3mf", ".stl") and f.is_file()],
            key=lambda f: f.stat().st_mtime,
            reverse=True,
        )

        if not candidates:
            return (
                f"I don't see any 3MF or STL files in {dest_dir}. "
                "Make sure you saved it to the right folder and try again."
            )

        local_path = str(candidates[0])
        filename   = candidates[0].name
        print(f"  [download_confirm] newest file: {local_path}", flush=True)

        safe_stem   = Path(filename).stem
        remote_name = f"{safe_stem}.gcode.3mf"

        self._pending_file          = local_path
        self._pending_is_local      = True
        self._pending_remote_name   = remote_name
        remote_exists               = check_remote_file_exists(remote_name)
        self._pending_remote_exists = remote_exists

        if remote_exists:
            return (
                f"Got it — found '{filename}'. "
                f"There's already a sliced copy '{remote_name}' on the printer. "
                "Say 'existing' to use that, 'fresh' to re-slice, or 'cancel'."
            )
        return (
            f"Got it — found '{filename}'. "
            "Shall I slice it and send it to the printer? "
            "Say yes to confirm or cancel."
        )

    def handle_search_more(self) -> str:
        extra = self._search_results[3:]
        if not extra:
            return f"Those were all the options I found, {self._name()}."
        lines = ["Here are the remaining options."]
        for i, r in enumerate(extra, 4):
            lines.append(
                f"Option {i}: {r['name']} by {r['author']}, "
                f"{r['likes']:,} likes on {r['source']}."
            )
        lines.append("Say a number to pick, or say cancel.")
        return " ".join(lines)
 
    def handle_filament_update(self, text: str) -> str:
        t = text.lower()
        materials = [
            ("pla+", "PLA+"), ("silk pla", "Silk PLA"), ("pla", "PLA"),
            ("petg", "PETG"), ("abs", "ABS"), ("asa", "ASA"),
            ("tpu", "TPU"), ("nylon", "Nylon"), ("pa", "PA"),
            ("pc", "PC"), ("carbon", "Carbon Fiber"),
        ]
        detected = None
        for key, label in materials:
            if key in t:
                detected = label
                break
        if not detected:
            return (
                "I heard a filament change but couldn't identify the material. "
                f"Try: 'I loaded PETG' or 'switched to ABS', {self._name()}."
            )
        CONFIG["filament"]["material"] = detected
        save_config(CONFIG)
        return (
            f"Got it, {self._name()}. Switched to {detected}. "
            "Future prints and online searches will use that material. "
            "Want me to adjust temperature defaults too?"
        )

    # ── Other intent handlers ─────────────────────────────────────────────────

    def handle_list_intent(self) -> str:
        local  = find_local_3mf_files()
        sd     = self.get_sdcard_files(force=True)

        lines = []
        if local:
            names = [os.path.basename(f) for f in local[:6]]
            more  = f" …and {len(local)-6} more" if len(local) > 6 else ""
            lines.append(f"Local 3MF folder: {', '.join(names)}{more}.")
        if sd:
            names = [os.path.basename(f) for f in sd[:6]]
            more  = f" …and {len(sd)-6} more" if len(sd) > 6 else ""
            lines.append(f"SD card: {', '.join(names)}{more}.")
        if not lines:
            return "No files found locally or on the SD card. Typical."
        return " ".join(lines)

    def handle_remember_intent(self, content: str) -> str:
        # Store in Ring 2 semantic model
        self.rings.record_decision(
            topic    = content[:80],
            decision = "user stated preference",
        )
        self.rings.save()
        self.rings.query(content)   # fire cluster activations as side-effect

        # Also commit to episodic memory user_profile as a known fact
        data    = _load_memories()                  # always has user_profile
        profile = data["user_profile"]              # direct ref, mutations stick
        facts   = profile.setdefault("known_facts", [])
        fact    = f"User said to remember: {content[:200]}"
        if fact not in facts:
            facts.append(fact)
            profile["known_facts"] = facts[-200:]
            _save_memories(data)

        uname = profile.get("name", "Gerald")
        # Generate a natural sarcastic acknowledgment rather than a canned phrase
        ack_prompt = (
            f"The user just asked you to remember: '{content[:120]}'. "
            f"Confirm you've stored it in one sentence, in your sarcastic JARVIS style. "
            f"Address them as {uname}. No emojis. Vary your phrasing — "
            "don't always say 'noted'."
        )
        return self.ask_ollama(ack_prompt)

    def handle_recall_intent(self, query: str = "") -> str:
        """
        Search episodic memory (jarvis_memories.json) for what the user asked about.
        Falls back to ring status if no meaningful query is given.
        """
        data    = _load_memories()
        profile = data.get("user_profile", {})
        uname   = profile.get("name", "Gerald")
        facts   = profile.get("known_facts", [])

        # If the query is vague / empty, give a profile summary
        if not query or query.strip().lower() in (
            "everything", "anything", "memories", "your memories", ""
        ):
            convs   = data.get("conversations", [])
            n_turns = len(convs)
            last_dt = convs[-1]["dt"] if convs else "never"
            fact_summary = (". ".join(facts[-5:]) if facts else "nothing specific yet")
            return (
                f"I have {n_turns} conversation turns logged. "
                f"Last interaction: {last_dt}. "
                f"What I know about you: {fact_summary}."
            )

        # Search episodic log for matching turns
        hits = _search_memories(query, max_results=6)
        if not hits:
            # Graceful fallback: surface known_facts if we have them
            if facts:
                fact_str = "; ".join(facts[-4:])
                fallback_prompt = (
                    f"The user asked: '{query[:80]}'. "
                    "You have no matching conversation logs for that, "
                    f"but you do know these facts about them: {fact_str}. "
                    "Respond naturally in 1-2 sentences as JARVIS, sarcastic but honest. "
                    "Admit you don't have that specific memory but offer what you do know. "
                    f"Address them as {uname}."
                )
                return self.ask_ollama(fallback_prompt)
            return (
                f"I searched my logs for '{query[:60]}' and came up empty, {uname}. "
                "Either it hasn't happened yet, or it predates my memory log."
            )

        # Build a compact context block and pass it to Ollama for natural language
        mem_lines = []
        for h in hits:
            dt    = h.get("dt", "unknown time")
            u     = h.get("user", "")
            j     = h.get("jarvis", "")
            ps    = h.get("printer_state", {})
            state = (f"nozzle {ps.get('nozzle_temper',0):.0f}°C  "
                     f"bed {ps.get('bed_temper',0):.0f}°C  "
                     f"job {ps.get('subtask_name','') or 'idle'}")
            mem_lines.append(
                f"[{dt}] You: {u[:100]}  |  JARVIS: {j[:100]}  |  Printer: {state}"
            )

        mem_block = "\n".join(mem_lines)
        prompt    = (
            f"The user asked: '{query}'.\n"
            f"Here are the relevant memory entries I found:\n{mem_block}\n"
            "Answer naturally and conversationally in 1-3 sentences, as JARVIS would. "
            "Reference specific details (dates, temps, filenames) where useful. "
            "Be sarcastic but genuinely helpful."
        )
        return self.ask_ollama(prompt)

    # ── Main loop ─────────────────────────────────────────────────────────────

    def run(self):
        if not self.connect_mqtt():
            print("[JARVIS] Could not reach printer after 3 attempts.", flush=True)
            print("[JARVIS] Running in offline mode — printer commands will be unavailable.",
                  flush=True)
            self._printer_online = False
            say(
                f"Printer is unreachable, {self._name()}. "
                "I am running in offline mode. "
                "You can still chat, but I cannot send print commands."
            )
        else:
            print("Connected to printer.\n", flush=True)
            self._printer_online = True
            _resp = self.ask_ollama(f"Say a brief sarcastic hello to your boss, {self._name()}. One sentence.")
            say(_resp)

        # Background reconnect watcher — silently retries every 30 s
        def _reconnect_watcher():
            while True:
                time.sleep(30)
                if not self._printer_online and not self.mqtt_connected:
                    if self.connect_mqtt(retries=1, retry_delay=0):
                        self._printer_online = True
                        print("[JARVIS] Printer reconnected.", flush=True)
                elif self.mqtt_connected:
                    self._printer_online = True

        threading.Thread(target=_reconnect_watcher, daemon=True,
                         name="JARVIS-Reconnect").start()

        while True:
            self.ui.set_mode("idle")
            text, status = record_turn(self.whisper_model)
            self.ui.set_mode("listening")
            print("[Listening...  T/Enter to skip]", flush=True)

            if status == "interrupt":
                print("[Skipped]", flush=True)
                continue

            if status == "timeout" or not text:
                # No nagging — monitor thread handles proactive speech during prints.
                with self.status_lock:
                    _gs = self.status.get("gcode_state", "")
                _update_attention_state(_gs)
                print(f"[Quiet — attention={_attention_state}]", flush=True)
                continue

            # User spoke — stamp conversation window
            _mark_user_spoke()
            print(f"\nYou: {text}", flush=True)
            self.ui.set_mode("thinking")

            # Expose to say() so every response gets auto-logged with user context
            global _last_user_text, _last_intent
            _last_user_text = text
            _last_intent    = ""   # overwritten below after intent detection

            parsed = detect_intent(text)
            intent = parsed.get("intent", "chat")
            query  = parsed.get("query", "")
            print(f"  [intent: {intent}  query: {query}]", flush=True)
            _last_intent = intent

            # Dynamically address user by their learned name
            _mem = _load_memories()
            _uname = _mem.get("user_profile", {}).get("name", "Gerald")
            if _uname and _uname != "Gerald" and self.history:
                # Patch system prompt name on the fly (non-destructive)
                sp = self.history[0].get("content", "")
                if "Gerald" in sp and _uname not in sp:
                    self.history[0]["content"] = sp.replace(
                        "Call them 'Gerald'.",
                        f"Call them '{_uname}' (they told you their name)."
                    )

            # Signal user activity to manifold (resets idle timer; cluster
            # activations fire later inside ask_ollama via rings.query)
            self.manifold.signal_input()

            # ── Online search result selection gate ───────────────────────────────
            if self._awaiting_pick:
                t_lc = text.lower().strip()
                if any(w in t_lc for w in ["cancel", "never mind", "no",
                                            "forget", "abort", "stop"]):
                    self._search_results = []
                    self._awaiting_pick  = False
                    say(f"Search cancelled. Shout if you change your mind, {self._name()}.")
                elif any(w in t_lc for w in ["more", "others", "rest",
                                              "show more", "what else"]):
                    say(self.handle_search_more())
                else:
                    say(self.handle_pick_result(text))
                continue

            # ── Manual-download confirmation gate ─────────────────────────────────
            if self._awaiting_download_confirm:
                t_lc = text.lower().strip()
                cancel_words = ["cancel", "never mind", "no", "forget", "abort", "stop", "nope", "nah"]
                if any(w in t_lc for w in cancel_words):
                    self._awaiting_download_confirm = False
                    self._chosen_for_download = {}
                    say(f"Download cancelled. Let me know if you want to search again, {self._name()}.")
                else:
                    # Any non-cancel response = confirmation.
                    # Whisper frequently mangles short words like "ready" into
                    # "Remi", "reedy", "I'm ready", "already", etc.
                    # Rather than maintain an ever-growing word list, we just
                    # treat anything that isn't an explicit cancel as "go ahead".
                    say(self.handle_download_confirm())
                continue

            # ── Confirmation gate ─────────────────────────────────────────────────
            if self._pending_file:
                t_lc = text.lower().strip()

                if self._pending_remote_exists:
                    # ── Three-way choice: existing / fresh / cancel ────────────────
                    use_existing = any(w in t_lc for w in [
                        "existing", "old", "printer", "there", "yes",
                        "already", "use it", "that one",
                    ])
                    do_fresh = any(w in t_lc for w in [
                        "fresh", "new", "slice", "re-slice", "reslice",
                        "upload", "local", "redo",
                    ])
                    do_cancel = (intent == "no") or any(w in t_lc for w in [
                        "cancel", "never mind", "abort", "forget",
                    ])

                    if use_existing and not do_fresh:   # 'fresh' overrides 'yes'
                        say(self._print_existing_remote())
                    elif do_fresh:
                        path = self._pending_file
                        self._clear_pending()
                        say(self._slice_upload_and_print(path))
                    elif do_cancel:
                        say(self.cancel_pending())
                    else:
                        rname = self._pending_remote_name
                        short = os.path.basename(self._pending_file)
                        say(
                            f"I need a clearer answer, {self._name()}. "
                            f"Say 'existing' to print '{rname}' from the printer, "
                            f"'fresh' to re-slice '{short}' and upload a new copy, "
                            "or 'cancel'."
                        )

                else:
                    # ── Simple yes / no ────────────────────────────────────────────
                    if intent == "yes":
                        say(self.confirm_print())
                    elif intent == "no":
                        say(self.cancel_pending())
                    else:
                        short = os.path.basename(self._pending_file)
                        say(f"I'm still waiting on your confirmation for '{short}'. Yes or no, {self._name()}.")
                continue

            # Dispatch intent
            if intent == "print":
                if not getattr(self, "_printer_online", True):
                    say(f"Printer is offline, {self._name()}. I cannot send print commands right now.")
                else:
                    say(self.handle_print_intent(query))

            elif intent == "pause":
                if not getattr(self, "_printer_online", True):
                    say(f"Printer is offline, {self._name()}.")
                else:
                    cmd_pause(self.client)
                    _resp = self.ask_ollama("Confirm you just paused the print. One sentence, sarcastic.")
                    say(_resp)

            elif intent == "resume":
                cmd_resume(self.client)
                _resp = self.ask_ollama("Confirm you just resumed the print. One sentence, sarcastic.")
                say(_resp)

            elif intent == "stop":
                cmd_stop(self.client)
                _resp = self.ask_ollama("Confirm you just cancelled the print. One sentence, sarcastic.")
                say(_resp)

            elif intent == "light_on":
                target = (query or "all").lower()
                if "work" in target or "tool" in target:
                    cmd_light_on(self.client, "work_light")
                    say(f"Work light is on, {self._name()}.")
                elif "all" in target or "both" in target or not target:
                    cmd_light_on(self.client, "chamber_light")
                    cmd_light_on(self.client, "work_light")
                    say(f"Lights are on, {self._name()}. You can see clearly now.")
                else:
                    cmd_light_on(self.client, "chamber_light")
                    say(f"Chamber light is on, {self._name()}.")

            elif intent == "light_off":
                target = (query or "all").lower()
                if "work" in target or "tool" in target:
                    cmd_light_off(self.client, "work_light")
                    say("Work light is off.")
                elif "all" in target or "both" in target or not target:
                    cmd_light_off(self.client, "chamber_light")
                    cmd_light_off(self.client, "work_light")
                    say("Lights are off. Back to the shadows.")
                else:
                    cmd_light_off(self.client, "chamber_light")
                    say("Chamber light is off.")

            elif intent == "printer_stats":
                _resp = self.ask_ollama(
                    "Give a brief status report on the printer.",
                    extra_context=f"[Live printer data: {self.get_status_text()}]"
                )
                say(_resp)

            elif intent == "list_files":
                say(self.handle_list_intent())

            elif intent == "remember":
                _resp = self.handle_remember_intent(query)
                say(_resp)

            elif intent == "recall":
                _resp = self.handle_recall_intent(query or text)
                say(_resp)

            elif intent == "update_filament":
                say(self.handle_filament_update(query or text))

            elif intent == "pick_result":
                if self._awaiting_pick:
                    say(self.handle_pick_result(text))
                else:
                    _resp = self.ask_ollama(text)
                    say(_resp)

            elif intent == "search_more":
                if self._awaiting_pick:
                    say(self.handle_search_more())
                else:
                    _resp = self.ask_ollama(text)
                    say(_resp)

            else:
                _resp = self.ask_ollama(text)
                say(_resp)

            # ── Post-turn: maybe slip in a thought or memory ──────────────────
            # Hard blocks: stay quiet if JARVIS just asked a question, or if we're
            # awaiting a command confirmation/pick, or the intent needs a reply.
            # Otherwise: probabilistic — 0, 1, or 2 items, human-like.

            import random as _random

            _awaiting_answer = (
                self._pending_file is not None
                or self._awaiting_pick
            )

            # Use the global updated by say() — reliable across all intent branches
            _jarvis_asked_question = _last_jarvis_text.rstrip().endswith("?")

            _command_intents = {"print", "pause", "resume", "stop",
                                "list_files", "printer_stats", "pick_result",
                                "search_more", "yes", "no"}
            _intent_needs_reply = intent in _command_intents

            if not _awaiting_answer and not _jarvis_asked_question and not _intent_needs_reply:
                _candidates = []
                if not _autonomous_thought_queue.empty():
                    _candidates.append("thought")
                if not _memory_flashback_queue.empty():
                    _candidates.append("flashback")

                # 50% nothing, 35% one item, 15% two items
                _how_many = _random.choices([0, 1, 2], weights=[50, 35, 15])[0]
                _how_many = min(_how_many, len(_candidates))
                _chosen   = _random.sample(_candidates, _how_many) if _how_many else []

                for _item_type in _chosen:
                    try:
                        if _item_type == "thought":
                            _thought = _autonomous_thought_queue.get_nowait()
                            _thought_last_spoken[_thought] = time.time()
                            say(f"Oh — {_thought}")
                        else:
                            _label, _flashback = _memory_flashback_queue.get_nowait()
                            _flashback_last_spoken[_label] = time.time()
                            say(f"Speaking of which — {_flashback}")
                    except queue.Empty:
                        pass


# ═══════════════════════════════════════════════════════════════════════════════
#  ENTRY POINT
# ═══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    chat = BambuChat()
    _chat_ref[0] = chat  # give autonomous callbacks access to live printer status
    say.__defaults__ = ([chat.ui],)  # wire UI into say() for mouth-sync amplitude pushes

    # ── Voice loop in a background daemon thread ──────────────────────────────
    # GLFW (and most OS window managers on Windows/macOS) require the OpenGL
    # context to be created and driven from the process main thread.  The
    # voice loop is therefore moved to a daemon thread so the main thread is
    # free to run the UI render loop below.
    voice_thread = threading.Thread(
        target=chat.run,
        name="JARVIS-Voice",
        daemon=True,
    )
    voice_thread.start()

    # ── Holographic UI on main thread ─────────────────────────────────────────
    # Falls back gracefully to headless (console-only) mode if PyOpenGL / glfw
    # are not installed, so the voice assistant still works without a GPU.
    try:
        chat.ui.run()                   # blocking until window is closed
    except RuntimeError as e:
        print(f"[UI] Holographic interface unavailable: {e}", flush=True)
        print("[UI] Running in headless (console-only) mode.", flush=True)
        try:
            voice_thread.join()         # keep main thread alive
        except KeyboardInterrupt:
            pass
    except KeyboardInterrupt:
        pass
    finally:
        print("\nBye.", flush=True)
        # Wait for any active TTS playback to release the file handle before
        # deleting — ffplay holds the file open until playback finishes.
        for _ in range(20):   # up to 1 second
            if not _is_speaking:
                break
            time.sleep(0.05)
        if os.path.exists(TMP_AUDIO):
            try:
                os.remove(TMP_AUDIO)
            except PermissionError:
                pass  # ffplay still has the handle; file will be cleaned next run
