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

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent / "modules"))

# ══════════════════════════════════════════════════════════════════════════════
#  v12 Stable Imports (same as v12, read-only)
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
#  v13 New Imports
# ══════════════════════════════════════════════════════════════════════════════

try:
    from modules.v13.cognitive_orchestrator import CognitiveOrchestrator
    _HAS_ORCHESTRATOR = True
except ImportError as e:
    print(f"  [v13] CognitiveOrchestrator unavailable: {e}", flush=True)
    _HAS_ORCHESTRATOR = False

# ══════════════════════════════════════════════════════════════════════════════
#  v13 Minimal Entry Point (Phase 1: Foundation)
# ══════════════════════════════════════════════════════════════════════════════

# For Phase 1, v13 is a thin wrapper:
#   1. Imports v12's GhostChat class
#   2. Wraps the response generation with CognitiveOrchestrator
#   3. Falls back to v12 behavior if v13 modules fail

# Rather than duplicating 10,000 lines of v12, we import the GhostChat
# class and monkey-patch the response method. This keeps v13 minimal
# while giving us full v12 functionality.

import jarvis_ghost_chat_v12 as v12_module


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
                    say_func=v12_module.say,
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
        result = v12_module.detect_intent(text)
        if isinstance(result, dict):
            return result.get("intent", "chat")
        return str(result)

    def _ghost_respond_fallback(self, query: str) -> str:
        """Bridge v12's response generation as orchestrator fallback."""
        try:
            return self.matrix.pick("chat")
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

    # ── Override the main loop's response generation ───────────────────────────

    def run(self):
        """v13 main loop — identical to v12 but with orchestrator hook."""
        v12_module.say(self.matrix.pick("greeting"))

        if hasattr(self, '_presence_detector') and self._presence_detector is not None:
            self._presence_detector.start()
            print("  [Presence] Detector started.", flush=True)

        while True:
            try:
                text = v12_module._transcribe_audio()
                if not text:
                    continue

                # Mute guard
                if v12_module.is_muted():
                    if v12_module._contains_wake_or_unmute(text):
                        v12_module.clear_mute()
                        print("  [MUTE] Wake word detected — unmuting.", flush=True)
                    else:
                        print(f"  [MUTE] Ignored: '{text}'", flush=True)
                        continue

                print(f"You: {text}", flush=True)
                v12_module._last_user_text = text
                v12_module._mark_conversation_active()
                self.manifold.signal_input()

                # v13: route through orchestrator
                response = self._generate_response_v13(text)

                if response:
                    v12_module.say(response)
                    v12_module._last_response_time = v12_module.time.time()

            except KeyboardInterrupt:
                break
            except Exception as e:
                print(f"  [v13 Loop] Error: {e}", flush=True)
                import traceback
                traceback.print_exc()

        # Cleanup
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
        import threading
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
