# -*- coding: utf-8 -*-
"""
JARVIS Ghost v13 — Cognitive OS Entry Point
═══════════════════════════════════════════════════════════════════════════════
Builds on v12's stable foundation and adds the v13 cognitive layer.

v12 entry point remains completely untouched.
Both can run independently.

Usage:  python jarvis_ghost_chat_v13.py
"""

from __future__ import annotations

import asyncio
import json
import msvcrt
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent / "modules"))

# ══════════════════════════════════════════════════════════════════════════════
#  v12 Stable Imports (read-only inheritance)
# ══════════════════════════════════════════════════════════════════════════════

import numpy as np
import sounddevice as sd
import edge_tts
from faster_whisper import WhisperModel
import warnings
import logging

logging.getLogger("kokoro").setLevel(logging.ERROR)
warnings.filterwarnings("ignore", category=FutureWarning, module="torch.nn.utils.weight_norm")
warnings.filterwarnings("ignore", category=UserWarning, message=".*Torch was not compiled with flash attention.*")

from ghost_manifold_quantum import GhostManifold, SEMANTIC_CLUSTERS, NodeState, ManifoldState
from jarvis_memory_rings import MemoryRings
from jarvis_session_memory import SessionContext
from jarvis_voice_mirror import VoiceHarvester, VoiceRemixer, VoiceModel

try:
    from jarvis_knowledge_vault import KnowledgeVault, get_vault
    _HAS_VAULT = True
except ImportError:
    _HAS_VAULT = False

try:
    from jarvis_scheduler import ProactiveScheduler
    from jarvis_proactive_cards import CardGenerator
    from jarvis_camera_dashboard import CameraDashboard
    _HAS_SCHEDULER = True
except ImportError:
    _HAS_SCHEDULER = False

try:
    from jarvis_ui_holographic import HolographicUI
    _HAS_UI = True
except ImportError:
    _HAS_UI = False

try:
    from jarvis_relax_mode import RelaxModeEngine
    _HAS_RELAX = True
except ImportError:
    _HAS_RELAX = False

try:
    from modules.jarvis_presence_v1 import PresenceDetector, PresenceConfig
    from modules.jarvis_presence_callbacks_v1 import create_callbacks
    _HAS_PRESENCE = True
except ImportError:
    _HAS_PRESENCE = False

# ══════════════════════════════════════════════════════════════════════════════
#  v13 Config (self-contained)
# ══════════════════════════════════════════════════════════════════════════════

_V13_CONFIG_PATH = Path("config/v13_config.json")


def _load_v13_cfg() -> dict:
    if _V13_CONFIG_PATH.exists():
        try:
            return json.loads(_V13_CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"  [v13 Config error: {e}]", flush=True)
    return {}


_V13_CFG = _load_v13_cfg()
_AUDIO_CFG = _V13_CFG.get("audio", {})
_TTS_CFG = _V13_CFG.get("tts", {})

SAMPLE_RATE = _AUDIO_CFG.get("sample_rate", 16000)
DEVICE_INDEX = _AUDIO_CFG.get("device_index")
ENERGY_THRESHOLD = _AUDIO_CFG.get("energy_threshold", 3000)
LISTEN_TIMEOUT = _AUDIO_CFG.get("listen_timeout", 10)
SILENCE_CUTOFF = _AUDIO_CFG.get("silence_cutoff", 1.5)
TTS_VOICE = _TTS_CFG.get("voice", "en-US-GuyNeural")
TMP_AUDIO = _TTS_CFG.get("tmp_audio", "outputs/v13_speech.mp3")
WHISPER_PROMPT = "JARVIS, Gerald, remember, recall, prefer, always, never, like, hate"

Path(TMP_AUDIO).parent.mkdir(parents=True, exist_ok=True)

# ══════════════════════════════════════════════════════════════════════════════
#  v13 Native Runtime State (no sharing with v12)
# ══════════════════════════════════════════════════════════════════════════════

_is_speaking = False
_mute_until = 0.0
_last_user_text = ""
_last_jarvis_text = ""
_last_response_time = 0.0
_conversation_active = False
_tts_lock = threading.Lock()
_ui_ref: list = [None]
_voice_remixer: list = [None]

_CORRECTIONS = {
    "jarvis.": "JARVIS", "mister stark": "Gerald", "mr stark": "Gerald",
    "t-w-o": "two", "t w o": "two", "t-h-r-e-e": "three", "t h r e e": "three",
}


def _correct(text: str) -> str:
    if not text:
        return text
    c = text.lower()
    for wrong, right in sorted(_CORRECTIONS.items(), key=lambda x: -len(x[0])):
        c = c.replace(wrong.lower(), right)
    return c[0].upper() + c[1:] if c and text[0].isupper() else c


def _is_muted() -> bool:
    return time.time() < _mute_until


def _clear_mute() -> None:
    global _mute_until
    _mute_until = 0.0
    print("  [v13 MUTE] Unmuted", flush=True)


def _contains_wake_or_unmute(text: str) -> bool:
    t = text.lower().strip()
    for ch in ",.!?;:'\"":
        t = t.replace(ch, " ")
    t = " ".join(t.split())
    wake_phrases = [
        "jarvis", "hey jarvis", "jarvis unmute", "jarvis wake up", "jarvis wake",
        "unmute", "wake up jarvis", "jarvis i'm back", "jarvis im back",
        "jarvis listen", "jarvis pay attention",
    ]
    return any(p in t for p in wake_phrases)


def _mark_conversation_active() -> None:
    global _conversation_active
    _conversation_active = True


def _sanitize_speech(text: str) -> str:
    """Strip lines containing sensitive keywords before TTS."""
    forbidden = ("api key", "api_key", "placeholder", "add your key", "set your key", "replace with your")
    lines = text.splitlines()
    clean = []
    for line in lines:
        low = line.lower()
        if any(f in low for f in forbidden):
            continue
        clean.append(line)
    return "\n".join(clean)


# ══════════════════════════════════════════════════════════════════════════════
#  v13 Voice Engine — Kokoro primary, Edge-TTS fallback
# ══════════════════════════════════════════════════════════════════════════════

_KOKORO_ENABLED = _V13_CFG.get("tts", {}).get("kokoro_enabled", True)
_KOKORO_VOICE = _V13_CFG.get("tts", {}).get("kokoro_voice", "bm_daniel")
_kokoro_pipeline = None
_kokoro_voice_loaded = None


def _get_kokoro_pipeline():
    """Lazy-load Kokoro TTS pipeline. Returns pipeline or False if unavailable."""
    global _kokoro_pipeline, _kokoro_voice_loaded
    if _kokoro_pipeline is None:
        if not _KOKORO_ENABLED:
            _kokoro_pipeline = False
            return _kokoro_pipeline
        try:
            import warnings as _warnings
            _warnings.filterwarnings("ignore", category=UserWarning, module="torch")
            from kokoro import KPipeline
            lang_code = _KOKORO_VOICE[0] if _KOKORO_VOICE[0] in ("a", "b") else "b"
            _kokoro_pipeline = KPipeline(lang_code=lang_code, repo_id='hexgrad/Kokoro-82M')
            _kokoro_voice_loaded = _KOKORO_VOICE
            print(f"  [v13 Voice] Kokoro loaded: {_KOKORO_VOICE}", flush=True)
        except Exception as e:
            print(f"  [v13 Voice] Kokoro unavailable: {e}", flush=True)
            _kokoro_pipeline = False
    return _kokoro_pipeline


def _generate_speech_audio(text: str, out_path: str) -> bool:
    """
    Generate speech audio file. Tries Kokoro first, silently falls back to Edge-TTS.
    Returns True on success, False on failure.
    """
    pipeline = _get_kokoro_pipeline()
    if pipeline and pipeline is not False:
        try:
            import soundfile as sf
            import numpy as np
            generator = pipeline(text, voice=_kokoro_voice_loaded, speed=1.0)
            chunks = []
            for _gs, _ps, audio in generator:
                chunks.append(audio)
            if chunks:
                full_audio = np.concatenate(chunks)
                sf.write(out_path, full_audio, 24000)
                return True
        except Exception as e:
            print(f"  [v13 Voice] Kokoro failed: {e}, falling back to Edge-TTS", flush=True)
    # Fallback: Edge-TTS
    try:
        asyncio.run(edge_tts.Communicate(text, TTS_VOICE).save(out_path))
        return True
    except Exception as e:
        print(f"  [v13 Voice] Edge-TTS failed: {e}", flush=True)
        return False


def _say(text: str) -> None:
    """v13-native TTS. Kokoro primary, Edge-TTS fallback."""
    global _is_speaking, _last_jarvis_text, _last_response_time

    # Voice Mirror: reshape JARVIS output to match learned user speech DNA
    vr = _voice_remixer[0]
    if vr:
        text = vr.remix(text)

    # Safety: never speak API keys, placeholders, or setup instructions
    text = _sanitize_speech(text)
    print(f"\nJARVIS: {text}\n", flush=True)
    _last_jarvis_text = text
    _last_response_time = time.time()

    with _tts_lock:
        _is_speaking = True
        ui = _ui_ref[0]
        if ui:
            try:
                ui.set_mode("speaking")
            except Exception:
                pass
        try:
            _generate_speech_audio(text, TMP_AUDIO)

            # Audio amplitude visualization for UI
            VOWELS = set("aeiouAEIOU")
            STOPS = set("bpdtgkBPDTGK")
            chars = [c for c in text if c.isalpha() or c in " ,.!?"] or [" "]
            amp_seq = []
            for c in chars:
                if c in VOWELS:
                    amp_seq.append(0.75 + (hash(c) % 10) * 0.025)
                elif c in STOPS:
                    amp_seq.extend([0.0, 0.0, 0.55])
                elif c in " ,!?":
                    amp_seq.extend([0.0, 0.0])
                else:
                    amp_seq.append(0.35 + (hash(c) % 10) * 0.020)
            words = max(1, len(text.split()))
            push_hz = 30
            total_frames = max(1, int((words / 2.7) * push_hz))
            amp_len = len(amp_seq)
            stop_evt = threading.Event()

            def _push():
                u = _ui_ref[0]
                if not u:
                    return
                for fr in range(total_frames):
                    if stop_evt.is_set():
                        break
                    pos = (fr / total_frames) * amp_len
                    idx = int(pos) % amp_len
                    frac = pos - int(pos)
                    amp = amp_seq[idx] * (1 - frac) + amp_seq[(idx + 1) % amp_len] * frac
                    amp = max(0.0, min(1.0, amp + (hash((fr, idx)) % 7) * 0.015))
                    try:
                        u.push_audio(amp)
                    except Exception:
                        pass
                    time.sleep(1.0 / push_hz)

            th = threading.Thread(target=_push, daemon=True)
            th.start()
            subprocess.run(
                ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", TMP_AUDIO],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            stop_evt.set()
            th.join(timeout=1.0)
        except Exception as e:
            print(f"  [v13 TTS error: {e}]", flush=True)
        finally:
            _is_speaking = False
            ui2 = _ui_ref[0]
            if ui2:
                try:
                    ui2.set_mode("idle")
                except Exception:
                    pass


# ══════════════════════════════════════════════════════════════════════════════
#  v13 New Imports
# ══════════════════════════════════════════════════════════════════════════════

try:
    from modules.v13.cognitive_orchestrator import CognitiveOrchestrator
    _HAS_ORCHESTRATOR = True
except ImportError as e:
    print(f"  [v13] CognitiveOrchestrator unavailable: {e}", flush=True)
    _HAS_ORCHESTRATOR = False

# ══════════════════════════════════════════════════════════════════════════════
#  v13 Entry Point
# ══════════════════════════════════════════════════════════════════════════════

import jarvis_ghost_chat_v12 as v12_module
from jarvis_ghost_chat_v12 import detect_intent as _detect_intent


class GhostChatV13(v12_module.GhostChat):
    """
    v13 extends v12 by intercepting the response pipeline.
    All v12 features remain fully functional.
    """

    def __init__(self):
        super().__init__()
        self._orchestrator = None
        if _HAS_ORCHESTRATOR:
            try:
                self._orchestrator = CognitiveOrchestrator(
                    say_func=_say,
                    intent_detector=self._detect_intent_for_orchestrator,
                    ghost_responder=self._ghost_respond_fallback,
                    knowledge_vault=getattr(self, "_vault", None),
                    output_dir=Path("outputs"),
                )
                print("  [v13] CognitiveOrchestrator online.", flush=True)
            except Exception as e:
                print(f"  [v13] Orchestrator init failed: {e}", flush=True)

    def _detect_intent_for_orchestrator(self, text: str) -> str:
        """Bridge v12's intent detection to the orchestrator."""
        result = _detect_intent(text)
        if isinstance(result, dict):
            return result.get("intent", "chat")
        return str(result)

    def _ghost_respond_fallback(self, query: str) -> str:
        """Bridge v12's response generation as orchestrator fallback."""
        try:
            resp, _ = self._process_query(query)
            return resp
        except Exception:
            return "I'm processing that, sir."

    def _generate_response_v13(self, text: str) -> str:
        """
        v13 override: route through CognitiveOrchestrator.
        If orchestrator fails or isn't loaded, fall back to v12.
        """
        if self._orchestrator:
            try:
                return self._orchestrator.handle(text)
            except Exception as e:
                print(f"  [v13] Orchestrator error, falling back to v12: {e}", flush=True)
        return self._ghost_respond_fallback(text)

    # ── v13-native voice loop (completely separate from v12 runtime) ───────────

    def _record_turn(self) -> tuple[str, str]:
        """
        Record one turn of audio and transcribe with Whisper.
        Returns (transcript, status).
        """
        while _is_speaking:
            time.sleep(0.05)
        time.sleep(0.60)

        audio_buffer = []
        speech_started = False
        last_speech_time = None
        start_time = time.time()

        def callback(indata, frames, t, status):
            audio_buffer.append(indata.copy())

        print("  [v13 Listening...]", flush=True)
        stream = sd.InputStream(
            samplerate=SAMPLE_RATE,
            blocksize=4000,
            device=DEVICE_INDEX,
            dtype="float32",
            channels=1,
            callback=callback,
        )
        with stream:
            while True:
                if msvcrt.kbhit():
                    if msvcrt.getch() in (b't', b'T', b'\r', b'\n', b' '):
                        return "", "interrupt"
                time.sleep(0.05)
                now = time.time()
                if not audio_buffer:
                    if not speech_started and (now - start_time) > LISTEN_TIMEOUT:
                        return "", "timeout"
                    continue
                rms = float(np.sqrt(np.mean(audio_buffer[-1] ** 2)))
                if rms >= ENERGY_THRESHOLD / 32768.0:
                    speech_started = True
                    last_speech_time = now
                elif speech_started and last_speech_time:
                    if (now - last_speech_time) > SILENCE_CUTOFF:
                        break
                if not speech_started and (now - start_time) > LISTEN_TIMEOUT:
                    return "", "timeout"

        audio = np.concatenate(audio_buffer).flatten().astype(np.float32)
        print("  [v13 Transcribing...]", flush=True)
        try:
            segs, _ = self.whisper.transcribe(
                audio, language="en", initial_prompt=WHISPER_PROMPT,
                beam_size=5, best_of=5, temperature=0.0, vad_filter=True,
                vad_parameters=dict(min_silence_duration_ms=500),
                condition_on_previous_text=False,
            )
            text = " ".join(s.text.strip() for s in segs).strip()
            print(f"  [v13 Whisper raw: '{text}']", flush=True)
        except Exception as e:
            print(f"  [v13 Whisper error: {e}]", flush=True)
            return "", "error"

        corrected = _correct(text)
        if corrected != text:
            print(f"  [v13 corrected: '{text}' -> '{corrected}']", flush=True)
        return corrected, "ok"

    def run(self):
        """v13 main loop — self-contained, no v12 runtime sharing."""
        _say(self.matrix.pick("greeting"))

        if hasattr(self, '_presence_detector') and self._presence_detector is not None:
            self._presence_detector.start()
            print("  [v13 Presence] Detector started.", flush=True)

        while True:
            try:
                if _is_muted():
                    time.sleep(0.5)

                text, status = self._record_turn()

                if status == "interrupt":
                    continue
                if status in ("timeout", "error") or not text.strip():
                    continue

                if _is_muted() and len(text) > 120 and not _contains_wake_or_unmute(text):
                    print("  [v13 MUTE] Long audio detected — ignored.", flush=True)
                    continue

                if _is_muted():
                    if _contains_wake_or_unmute(text):
                        _clear_mute()
                        print("  [v13 MUTE] Wake word detected — unmuting.", flush=True)
                    else:
                        print(f"  [v13 MUTE] Ignored: '{text}'", flush=True)
                        continue

                print(f"You: {text}", flush=True)
                global _last_user_text
                _last_user_text = text
                _mark_conversation_active()
                self.manifold.signal_input()

                response = self._generate_response_v13(text)

                if response:
                    _say(response)

            except KeyboardInterrupt:
                break
            except Exception as e:
                print(f"  [v13 Loop] Error: {e}", flush=True)
                import traceback
                traceback.print_exc()

        self._shutdown_v13()

    def _shutdown_v13(self):
        """Graceful shutdown."""
        if hasattr(self, '_presence_detector') and self._presence_detector is not None:
            try:
                self._presence_detector.stop()
            except Exception:
                pass
        if hasattr(self, '_relax_engine') and self._relax_engine and self._relax_engine.is_active():
            self._relax_engine.stop()
        if hasattr(self, 'ui') and self.ui:
            try:
                self.ui.stop()
            except Exception:
                pass


# ══════════════════════════════════════════════════════════════════════════════
#  Entry Point
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 62, flush=True)
    print("  JARVIS Ghost v13 — Cognitive OS (Phase 5: Complete)", flush=True)
    print("  Ghost brain  •  ReasoningChain  •  ResponseForge  •  WebAgent", flush=True)
    print("  CommHub  •  VisualCortex  •  DataBridge  •  ReflectionEngine  •  ProjectForge", flush=True)
    print("=" * 62, flush=True)

    chat = GhostChatV13()

    if chat.ui is not None:
        voice_thread = threading.Thread(
            target=chat.run,
            name="JARVIS-V13-Voice",
            daemon=True,
        )
        voice_thread.start()
        try:
            chat.ui.run()
        except RuntimeError as e:
            print(f"[UI] Holographic interface unavailable: {e}", flush=True)
            voice_thread.join()
    else:
        chat.run()
