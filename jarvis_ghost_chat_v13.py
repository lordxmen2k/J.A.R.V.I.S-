# -*- coding: utf-8 -*-
"""
JARVIS Ghost v13 — Cognitive OS Entry Point
═══════════════════════════════════════════════════════════════════════════════
Builds on v12's stable foundation and adds the v13 cognitive layer.

v12 entry point remains completely untouched.
Both can run independently.

Architecture: Inherit GhostChat, override _process_query to inject
CognitiveOrchestrator.  v12's run() loop is used unchanged — all v12
features (games, stocks, recipes, memories, etc.) remain fully functional.

Usage:  python jarvis_ghost_chat_v13.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent / "modules"))

# ══════════════════════════════════════════════════════════════════════════════
#  v12 Stable Imports (read-only)
# ══════════════════════════════════════════════════════════════════════════════

import warnings
import logging

logging.getLogger("kokoro").setLevel(logging.ERROR)
warnings.filterwarnings("ignore", category=FutureWarning, module="torch.nn.utils.weight_norm")
warnings.filterwarnings("ignore", category=UserWarning, message=".*Torch was not compiled with flash attention.*")

import jarvis_ghost_chat_v12 as v12_module
from jarvis_ghost_chat_v12 import detect_intent as _detect_intent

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


class GhostChatV13(v12_module.GhostChat):
    """
    v13 extends v12 by intercepting _process_query.
    All v12 features remain fully functional — games, stocks, recipes,
    memories, security, music, reading, etc.
    """

    # v13 intents that the orchestrator handles exclusively.
    # Everything else falls through to v12's normal pipeline.
    _V13_INTENTS = frozenset({
        # Phase 1 — Reasoning
        "portfolio_advice",
        # Phase 2 — Response Forge
        "generate_report", "write_code", "execute_code",
        "make_dashboard", "make_spreadsheet", "newspaper",
        # Phase 3 — Agent Layer
        "web_search", "find_price", "check_status",
        "check_email", "draft_email", "send_email",
        "suggest_meeting", "send_sms", "book_appointment",
        # Phase 4 — Visual + Data
        "screen_read", "morning_briefing", "check_alerts",
        # Phase 5 — Project + Reflection
        "create_project", "check_in_project", "project_status",
        "generate_drills", "reflect",
        # Human Chess (v13 standalone)
        "human_chess",
        # Vision
        "vision_query",
        # Voice
        "voice_analysis", "lie_detect",
        # Options Trading
        "options_trading",
    })

    def __init__(self):
        super().__init__()
        self._orchestrator = None
        self._hc_quiet = False  # Human Chess quiet mode — suppress non-wake speech
        if _HAS_ORCHESTRATOR:
            try:
                self._orchestrator = CognitiveOrchestrator(
                    say_func=v12_module.say,
                    intent_detector=self._detect_intent_for_orchestrator,
                    ghost_responder=self._v12_respond,
                    knowledge_vault=getattr(self, "_vault", None),
                    output_dir=Path("outputs"),
                )
                print("  [v13] CognitiveOrchestrator online.", flush=True)
            except Exception as e:
                print(f"  [v13] Orchestrator init failed: {e}", flush=True)

    def _detect_intent_for_orchestrator(self, text: str) -> str:
        """Bridge v12's intent detection to the orchestrator.
        v13 exclusive intents are detected first so v12 never sees them."""
        import re as _re
        # Strip wake-word prefix so self-hearing and noise don't break detection
        payload = _re.sub(r"^(hey[,]?\s+)?jarvis[,]?\s*", "", text, flags=_re.IGNORECASE).strip()
        # Strip dotted H.A.R.V.I.S variants Whisper sometimes produces
        payload = _re.sub(r"^h\.?a\.?r\.?v\.?i\.?s\.?\s*", "", payload, flags=_re.IGNORECASE).strip()
        # Also strip any echoed JARVIS phrases (e.g. "welcome back, gerald.")
        payload = _re.sub(r"^welcome back[,]?\s*[^,]+[,]?\s*", "", payload, flags=_re.IGNORECASE).strip()
        t = payload.lower().strip()

        # Human Chess (v13 standalone — completely separate from v12 relax mode)
        _HC_STOP = (
            "stop human chess", "end human chess", "quit human chess",
            "shut down human chess", "close human chess",
        )
        _HC_START = (
            "human chess", "play human chess", "start human chess",
            "launch human chess", "begin human chess", "lichess bot",
            "play on lichess", "start lichess",
        )
        if any(p in t for p in _HC_STOP):
            return "human_chess"
        if any(p in t for p in _HC_START):
            return "human_chess"

        # Wake phrases also stop Human Chess if it's currently running
        if (self._orchestrator and self._orchestrator.human_chess and
                self._orchestrator.human_chess.is_running()):
            wake_phrases = [
                "hey jarvis", "jarvis", "wake up", "back to work",
                "i need you", "time to work", "stop playing",
                "return to work", "i'm back", "im back",
            ]
            if any(p in t for p in wake_phrases):
                return "human_chess"

        # Newspaper — dedicated render intent
        _NEWSPAPER_PATTERNS = (
            "newspaper", "create me a newspaper", "make me a newspaper",
            "generate a newspaper", "daily newspaper", "print a newspaper",
            "news paper", "the news in a newspaper",
        )
        if any(p in t for p in _NEWSPAPER_PATTERNS):
            return "newspaper"

        # Vision / camera queries — JARVIS looks at the user
        _VISION_PATTERNS = (
            "look at me", "what do you see",
            "can you see me", "can you see me now", "do you see me",
            "how many fingers", "how many fingers am i holding",
            "what color is my shirt", "what color shirt",
            "what color are my eyes", "what color eyes",
            "am i bald", "do i have hair", "do i still have hair",
            "am i wearing a hat", "am i wearing glasses",
            "what am i wearing", "what do i look like",
            "can you see my face", "describe my appearance",
            "what is behind me", "who is behind me",
        )
        if any(p in t for p in _VISION_PATTERNS):
            return "vision_query"

        # Voice analysis — how do I sound
        _VOICE_PATTERNS = (
            "how do i sound", "what do i sound like",
            "do i sound like a human", "do i sound like an alien",
            "analyze my voice", "voice analysis", "my voice",
        )
        if any(p in t for p in _VOICE_PATTERNS):
            return "voice_analysis"

        # Lie detector as relax-mode activity — multi-statement game
        # These route to v12's relax engine so the game runs in its own thread
        _LIE_DETECTOR_RELAX = (
            "let's play lie detector", "play lie detector", "lie detector game",
            "start lie detector", "lie detector relax", "relax lie detector",
            "playlight detector",  # Whisper artifact: "play lie" → "playlight"
            "detector",            # Fallback — if they say anything with detector, route to relax
            "which of the next", "which of this next", "tell me which",
            "which one is false", "which one is the lie",
            "which one is true", "which one is the truth",
            "which of these is true", "which of these is the truth",
            "which statement is true",
            "next 3 statements", "next three statements",
            "next 2 statements", "next two statements",
            "next 4 statements", "next four statements",
            "next 5 statements", "next five statements",
            "i am going to make", "i'm going to make",
        )
        if any(p in t for p in _LIE_DETECTOR_RELAX):
            return "relax_mode_enter"

        # Virtual Environment (Basketball) — relax-mode activity
        _BASKETBALL_RELAX = (
            "play basketball", "basketball",
        )
        if any(p in t for p in _BASKETBALL_RELAX):
            return "relax_mode_enter"

        # Single-statement lie detection (quick check — stays in v13 orchestrator)
        _LIE_PATTERNS = (
            "am i lying", "am i telling the truth", "is that true",
            "was that a lie", "detect lie",
            "establish baseline", "calibrate lie",
        )
        if any(p in t for p in _LIE_PATTERNS):
            return "lie_detect"

        # News / briefing — intercept before v12's IntentV2 misclassifies it
        _NEWS_PATTERNS = (
            "what's going on", "what is going on", "tell me the news",
            "what's happening", "what is happening", "any news",
            "current events", "latest news", "headlines", "top news",
            "what's new", "what is new", "world news", "news today",
            "tell me what's going on", "give me the news",
            "morning briefing", "daily briefing", "briefing",
            "today's news", "news feed", "what's the news",
            "around the world", "in the world", "global news",
            "international news", "news around", "news in the",
        )
        if any(p in t for p in _NEWS_PATTERNS):
            return "morning_briefing"

        # Options Trading — intercept before v12's IntentV2 misclassifies as stock_research
        _OPTIONS_PATTERNS = (
            "options dashboard", "open options", "show options", "options window",
            "options monitor", "credit spread", "iron condor", "bull put",
            "bear call", "zen mode", "stop zen mode", "end zen mode",
            "options strategy", "options trading", "trade options",
            "fidelity options", "options workflow",
        )
        if any(p in t for p in _OPTIONS_PATTERNS):
            return "options_trading"

        result = _detect_intent(text)
        if isinstance(result, dict):
            return result.get("intent", "chat")
        return str(result)

    def _v12_respond(self, query: str) -> str:
        """
        Run v12's full _process_query pipeline and return just the text.
        Used by the orchestrator as its fallback responder.
        """
        resp, _ = super()._process_query(query)
        return resp

    def _process_query(self, text: str) -> tuple[str, str]:
        """
        v13 override: intercept v13-specific intents and route them through
        the CognitiveOrchestrator.  All other intents fall through to v12's
        normal pipeline (games, stocks, recipes, memories, etc.).
        """
        # Keep quiet mode in sync with Human Chess state (cheap poll check)
        if self._orchestrator and self._orchestrator.human_chess:
            self._hc_quiet = self._orchestrator.human_chess.is_running()

        # Human Chess quiet mode: suppress all non-wake speech
        if getattr(self, '_hc_quiet', False):
            t = text.lower().strip()
            _pass_through = (
                # v12 relax-mode wake phrases
                "hey jarvis", "jarvis", "wake up", "back to work",
                "i need you", "time to work", "stop relaxing",
                "stop playing", "exit relax", "end relax",
                "return to work", "i'm back", "im back",
                # Human Chess stop commands
                "stop human chess", "end human chess", "quit human chess",
                "shut down human chess", "close human chess",
            )
            if not any(p in t for p in _pass_through):
                print(f"  [Human Chess] Quiet mode — ignored: '{text}'", flush=True)
                return "", "ignored"

        # Wake-word guard: any "wake up" / "back to work" phrase stops zen mode
        t_wake = text.lower().strip()
        _WAKE_PHRASES = (
            "wake up", "back to work", "i need you", "time to work",
            "stop relaxing", "return to work", "i'm back", "im back",
            "stop playing", "exit relax", "end relax",
        )
        if any(p in t_wake for p in _WAKE_PHRASES):
            try:
                from modules.jarvis_options_trading import get_engine as _get_options_engine
                _opts_engine = _get_options_engine()
                if _opts_engine._zen_active:
                    _opts_engine.deactivate_zen_mode()
            except Exception:
                pass

        # Self-hearing guard: strip JARVIS's own echoed phrases from the mic input
        import re as _re_clean
        clean_text = _re_clean.sub(
            r"^(welcome back[,]?\s*[^,]+[,]?\s*)+(hey[,]?\s+)?jarvis[,]?\s*",
            "", text, flags=_re_clean.IGNORECASE
        ).strip()
        # Also strip dotted H.A.R.V.I.S variants
        clean_text = _re_clean.sub(
            r"^h\.?a\.?r\.?v\.?i\.?s\.?\s*",
            "", clean_text, flags=_re_clean.IGNORECASE
        ).strip()
        # Strip zen alert echoes that cause market_overview misfires
        _ZEN_ALERT_PATTERNS = (
            r"spx is at \d+[,.]?\d*.*?near a key level.*?vix is \d+\.?\d*",
            r"spx is at \d+[,.]?\d*.*?vix is \d+\.?\d*.*?consider entering",
            r"vix just crossed \d+.*?fear is entering",
            r"this is a high.probability zone",
            r"consider entering a .*?spread",
        )
        for pat in _ZEN_ALERT_PATTERNS:
            clean_text = _re_clean.sub(pat, "", clean_text, flags=_re_clean.IGNORECASE).strip()
        # If stripping emptied the string, fall back to original
        if not clean_text:
            clean_text = text.strip()

        # 1. Fast-path: if orchestrator isn't loaded, skip entirely
        if not self._orchestrator:
            return super()._process_query(clean_text)

        # 2. Detect intent (on cleaned text)
        try:
            intent = self._detect_intent_for_orchestrator(clean_text)
        except Exception:
            return super()._process_query(clean_text)

        # 3. Relax mode is a v12 feature — handle directly so v12's intent
        #    detector can't misclassify it (e.g. as 'unmute')
        if intent == "relax_mode_enter":
            return self._handle_relax_enter(clean_text), "relax_mode_enter"
        if intent == "relax_mode_exit":
            return self._handle_relax_exit(), "relax_mode_exit"

        # 4. If it's NOT a v13 intent, use v12's full pipeline unchanged
        if intent not in self._V13_INTENTS:
            return super()._process_query(clean_text)

        # 4. v13 intent — route through orchestrator (with cleaned text)
        try:
            resp = self._orchestrator.handle(clean_text)

            # Sync quiet mode with Human Chess state
            if self._orchestrator.human_chess:
                self._hc_quiet = self._orchestrator.human_chess.is_running()

            return resp, intent
        except Exception as e:
            print(f"  [v13] Orchestrator error, falling back to v12: {e}", flush=True)
            # Don't leave quiet mode stuck on if orchestrator failed
            if self._orchestrator and self._orchestrator.human_chess:
                self._hc_quiet = self._orchestrator.human_chess.is_running()
            return super()._process_query(clean_text)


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
