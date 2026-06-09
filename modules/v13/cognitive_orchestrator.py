# -*- coding: utf-8 -*-
"""
JARVIS v13 — Cognitive Orchestrator
═══════════════════════════════════════════════════════════════════════════════
The brain conductor. Decides, for every user query, which cognitive module
handles it:

  speak    → Ghost Manifold (creative, conversational, emotional)
  reason   → ReasoningChain (math, logic, debugging, comparisons)
  render   → ResponseForge (PDF, HTML, code, spreadsheets)
  act      → WebAgent / CodeSandbox (do things on the web / execute code)
  reflect  → ReflectionEngine (post-response validation)

Also maintains SemanticWorkingMemory for conversation thread tracking.
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
import time
import webbrowser
from pathlib import Path
from typing import Any, Callable

# v13 modules (lazy-loaded to avoid import errors if not built yet)
try:
    from modules.v13.reasoning_chain import ReasoningChain
    _HAS_REASONING = True
except ImportError:
    _HAS_REASONING = False

try:
    from modules.v13.response_forge import ResponseForge
    _HAS_FORGE = True
except ImportError:
    _HAS_FORGE = False

try:
    from modules.v13.web_agent import WebAgent
    _HAS_WEB_AGENT = True
except ImportError:
    _HAS_WEB_AGENT = False

try:
    from modules.v13.communication_hub import CommunicationHub
    _HAS_COMM_HUB = True
except ImportError:
    _HAS_COMM_HUB = False

try:
    from modules.v13.visual_cortex import VisualCortex
    _HAS_VISUAL = True
except ImportError:
    _HAS_VISUAL = False

try:
    from modules.v13.data_bridge import DataBridge
    _HAS_DATA_BRIDGE = True
except ImportError:
    _HAS_DATA_BRIDGE = False

try:
    from modules.v13.reflection_engine import ReflectionEngine
    _HAS_REFLECTION = True
except ImportError:
    _HAS_REFLECTION = False

try:
    from modules.v13.project_forge import ProjectForge
    _HAS_PROJECT = True
except ImportError:
    _HAS_PROJECT = False

try:
    from modules.v13.human_chess import HumanChessManager
    _HAS_HUMAN_CHESS = True
except ImportError:
    _HAS_HUMAN_CHESS = False

try:
    from modules.v13.voice_analyzer import VoiceAnalyzer
    _HAS_VOICE_ANALYZER = True
except ImportError:
    _HAS_VOICE_ANALYZER = False

try:
    from modules.jarvis_options_trading import get_engine as _get_options_engine
    _HAS_OPTIONS = True
except ImportError:
    _HAS_OPTIONS = False

try:
    from modules.v13.lie_detector import LieDetector
    _HAS_LIE_DETECTOR = True
except ImportError:
    _HAS_LIE_DETECTOR = False


class SemanticWorkingMemory:
    """
    Sliding-window semantic summary of the current conversation.
    Tracks entities, unresolved questions, topic stack, emotional trajectory.
    """

    def __init__(self, max_turns: int = 20):
        self.max_turns = max_turns
        self.turns: list[dict] = []
        self._entities: set[str] = set()
        self._topic_stack: list[str] = []
        self._pending: list[str] = []
        self._mood_trajectory: list[str] = []

    def record(self, user_text: str, intent: str, response: str) -> None:
        """Log a turn and update semantic state."""
        turn = {
            "timestamp": time.time(),
            "user_text": user_text,
            "intent": intent,
            "response_summary": response[:200] if response else "",
        }
        self.turns.append(turn)
        if len(self.turns) > self.max_turns:
            self.turns.pop(0)

        # Extract simple entities (capitalized words, quoted phrases)
        self._extract_entities(user_text)

        # Track topic stack
        if intent not in ("greeting", "farewell", "chat", "yes", "no"):
            self._topic_stack.append(intent)
            if len(self._topic_stack) > 5:
                self._topic_stack.pop(0)

    def _extract_entities(self, text: str) -> None:
        import re
        # Quoted phrases
        for m in re.finditer(r'"([^"]+)"', text):
            self._entities.add(m.group(1).lower())
        # Capitalized words (likely proper nouns)
        for m in re.finditer(r'\b([A-Z][a-zA-Z]{2,})\b', text):
            self._entities.add(m.group(1).lower())

    def get_context_summary(self) -> str:
        """Return a concise summary for the orchestrator."""
        recent_intents = [t["intent"] for t in self.turns[-5:]]
        recent_topics = self._topic_stack[-3:]
        entities = list(self._entities)[-8:]
        return (
            f"Recent intents: {recent_intents}. "
            f"Topic stack: {recent_topics}. "
            f"Entities: {entities}."
        )

    def resolve_backreference(self, query: str) -> str | None:
        """
        Handle 'go back to...', 'the second thing', 'what about that?'
        Returns the resolved topic/intent or None.
        """
        q = query.lower().strip()
        if "go back" in q or "what about" in q or "the second" in q:
            if len(self._topic_stack) >= 2:
                return self._topic_stack[-2]
        if "that" in q and len(self._topic_stack) >= 1:
            return self._topic_stack[-1]
        return None


class CognitiveOrchestrator:
    """
    Routes every user query to the right cognitive module.
    """

    # Intent → cognitive mode mapping
    _MODE_MAP = {
        # Analytical intents → reason
        "stock_price": "speak",
        "stock_research": "speak",
        "portfolio_advice": "reason",
        "market_overview": "speak",
        "financial_education": "speak",
        "trading_platform": "speak",
        "options_trading": "options",

        # Creative / expressive → speak
        "draw": "render",
        "create_music": "render",
        "create_recipe": "speak",
        "joke": "speak",
        "greeting": "speak",
        "farewell": "speak",
        "chat": "speak",
        "compliment": "speak",
        "insult": "speak",

        # Relax → speak (handled by relax engine)
        "relax_mode_enter": "speak",
        "relax_mode_exit": "speak",

        # Information → speak (vault handles this)
        "wiki": "speak",
        "define": "speak",
        "time": "speak",
        "weather": "speak",
        "news": "speak",

        # v13 new intents
        "generate_report": "render",
        "newspaper": "render",
        "write_code": "render",
        "execute_code": "act",
        "web_search": "act",
        "screen_read": "act",
        "make_dashboard": "render",
        "make_spreadsheet": "render",
        "check_email": "act",
        "draft_email": "act",
        "send_email": "act",
        "suggest_meeting": "act",
        "send_sms": "act",
        "find_price": "act",
        "check_status": "act",
        "book_appointment": "act",
        # Phase 4 — Visual + Data
        "screen_read": "act",
        "morning_briefing": "act",
        "check_alerts": "act",
        # Vision — camera-based visual intelligence
        "vision_query": "vision",
        # Voice analysis
        "voice_analysis": "voice",
        "lie_detect": "voice",
        "lie_game": "voice",
        # Phase 5 — Project + Reflection
        "create_project": "project",
        "check_in_project": "project",
        "project_status": "project",
        "generate_drills": "project",
        "reflect": "reflect",
        # Human Chess (v13 standalone — completely separate from v12 relax mode)
        "human_chess": "act",
    }

    def __init__(
        self,
        say_func: Callable[[str], None],
        intent_detector: Callable[[str], str],
        ghost_responder: Callable[[str], str],
        knowledge_vault: Any | None = None,
        output_dir: Path | None = None,
    ):
        self.say = say_func
        self.detect_intent = intent_detector
        self.ghost_respond = ghost_responder
        self.vault = knowledge_vault
        self.semantic_memory = SemanticWorkingMemory()
        self.reasoning = ReasoningChain(
            knowledge_lookup=self._vault_lookup if knowledge_vault else None
        ) if _HAS_REASONING else None
        self.forge = ResponseForge(output_dir or Path("outputs")) if _HAS_FORGE else None
        self.web_agent = WebAgent() if _HAS_WEB_AGENT else None
        self.comm_hub = CommunicationHub() if _HAS_COMM_HUB else None
        self.visual = VisualCortex() if _HAS_VISUAL else None
        self.data_bridge = DataBridge() if _HAS_DATA_BRIDGE else None
        self.reflection = ReflectionEngine(
            knowledge_lookup=self._vault_lookup if knowledge_vault else None,
        ) if _HAS_REFLECTION else None
        self.project_forge = ProjectForge() if _HAS_PROJECT else None
        self.human_chess = HumanChessManager(Path(".")) if _HAS_HUMAN_CHESS else None
        self.voice_analyzer = VoiceAnalyzer() if _HAS_VOICE_ANALYZER else None
        self.lie_detector = LieDetector(
            vision_analyzer=self.visual.vision_analyzer if self.visual else None
        ) if _HAS_LIE_DETECTOR else None

    # ── Compound query detection ───────────────────────────────────────────────

    _COMPOUND_SPLIT_PATTERNS = (" and ", " then ", ", and ", " plus ", " as well as ", " followed by ")

    def _split_compound(self, text: str) -> list[str]:
        """
        Detect compound queries: multiple intents joined by conjunctions.
        Returns list of sub-queries if compound, else [text].
        Only splits when BOTH sides contain a non-chat intent.
        """
        t = text.lower()
        for pattern in self._COMPOUND_SPLIT_PATTERNS:
            if pattern in t:
                idx = text.lower().find(pattern)
                part_a = text[:idx].strip()
                part_b = text[idx + len(pattern):].strip()
                if not part_a or not part_b:
                    continue
                intent_a = self.detect_intent(part_a)
                intent_b = self.detect_intent(part_b)
                # Only split if at least one side has a non-trivial intent
                # and both sides are actionable (not pure chat filler)
                if (intent_a not in ("chat", "greeting") and
                        intent_b not in ("chat", "greeting")):
                    return [part_a, part_b]
        return [text]

    def _handle_compound(self, parts: list[str]) -> str:
        """
        Execute a compound query sequentially.
        Data-gathering parts run first and accumulate text.
        Render parts consume the accumulated text as content.
        """
        print(f"  [Orchestrator] Compound query detected: {len(parts)} parts", flush=True)

        # Detect intents for each part
        part_intents = [(part, self.detect_intent(part)) for part in parts]

        # Separate: data-gathering first, then render
        data_parts = [(p, i) for p, i in part_intents if self._decide_mode(p, i) != "render"]
        render_parts = [(p, i) for p, i in part_intents if self._decide_mode(p, i) == "render"]

        accumulated_content = []
        responses = []

        # 1. Execute data parts sequentially
        for part, intent in data_parts:
            mode = self._decide_mode(part, intent)
            try:
                if mode == "reason" and self.reasoning and self.reasoning.is_analytical(part):
                    resp = self._handle_reason(part, intent)
                elif mode == "act":
                    resp = self._handle_act(part, intent)
                elif mode == "project":
                    resp = self._handle_project(part, intent)
                else:
                    resp = self._handle_speak(part, intent)
            except Exception as e:
                resp = f"[Error processing '{part}': {e}]"

            accumulated_content.append(resp)
            responses.append(resp)
            self.semantic_memory.record(part, intent, resp)

        # 2. Execute render parts with accumulated content
        combined_content = "\n\n".join(accumulated_content)
        for part, intent in render_parts:
            try:
                resp = self._handle_render(part, intent, pre_content=combined_content)
            except Exception as e:
                resp = f"[Error rendering '{part}': {e}]"
            responses.append(resp)
            self.semantic_memory.record(part, intent, resp)

        return "\n".join(responses)

    # ── Main entry point ───────────────────────────────────────────────────────

    def handle(self, user_text: str) -> str:
        """
        The central router. Returns the response string.
        May also trigger side effects (say, file generation, etc.).
        """
        # 1. Compound query? Split and process sequentially
        compound_parts = self._split_compound(user_text)
        if len(compound_parts) > 1:
            return self._handle_compound(compound_parts)

        # 2. Check for backreferences
        resolved = self.semantic_memory.resolve_backreference(user_text)
        if resolved:
            user_text = f"{resolved}: {user_text}"

        # 3. Detect intent
        intent = self.detect_intent(user_text)

        # 4. Determine cognitive mode
        mode = self._decide_mode(user_text, intent)

        # 5. Route to the right handler
        if mode == "reason" and self.reasoning and self.reasoning.is_analytical(user_text):
            response = self._handle_reason(user_text, intent)
        elif mode == "render":
            response = self._handle_render(user_text, intent)
        elif mode == "act":
            response = self._handle_act(user_text, intent)
        elif mode == "project":
            response = self._handle_project(user_text, intent)
        elif mode == "vision":
            response = self._handle_vision(user_text, intent)
        elif mode == "voice":
            response = self._handle_voice(user_text, intent)
        elif mode == "options":
            response = self._handle_options(user_text, intent)
        else:
            response = self._handle_speak(user_text, intent)

        # 5. Post-response reflection (Phase 5)
        if self.reflection and len(response) > 50:
            try:
                reflection = self.reflection.reflect(response, user_text)
                if reflection.corrected:
                    response = reflection.corrected
                elif reflection.checks:
                    # Append humility note without rewriting
                    humility = " ".join(c.claim.text for c in reflection.checks if c.status == "tentative")
                    if humility:
                        response += f" (Note: some claims need verification.)"
            except Exception as e:
                print(f"  [Orchestrator] Reflection failed: {e}", flush=True)

        # 6. Record in semantic memory
        self.semantic_memory.record(user_text, intent, response)

        return response

    # ── Mode decision ──────────────────────────────────────────────────────────

    def _decide_mode(self, query: str, intent: str) -> str:
        """
        Decide which cognitive mode to use.
        Priority: intent map > analytical override (only for generic intents) > default speak
        """
        mapped = self._MODE_MAP.get(intent, "speak")

        # Analytical override: only for generic intents that would otherwise speak
        # Don't override act/render/project intents just because the query contains a number
        if mapped == "speak" and self.reasoning and self.reasoning.is_analytical(query):
            return "reason"

        return mapped

    # ── Handlers ───────────────────────────────────────────────────────────────

    def _handle_speak(self, query: str, intent: str) -> str:
        """Default: let the Ghost Manifold respond conversationally."""
        return self.ghost_respond(query)

    def _handle_reason(self, query: str, intent: str) -> str:
        """Use sequential reasoning for analytical queries."""
        if not self.reasoning:
            # Fallback to ghost if reasoning unavailable
            return self.ghost_respond(query)

        answer, steps = self.reasoning.reason(query, self.semantic_memory.get_context_summary())

        # For short answers, speak them directly
        # For long answers, speak summary + offer details
        if len(answer) < 200:
            return answer

        # Truncate for speech, offer file if detailed
        summary = answer[:250] + "..." if len(answer) > 250 else answer
        return f"{summary} I have the full breakdown if you want it."

    def _open_artifact(self, artifact) -> None:
        """Open a generated file in its default application."""
        if not artifact.file_path or not artifact.file_path.exists():
            return
        path = str(artifact.file_path)
        try:
            if artifact.open_action == "open_browser":
                uri = path if path.startswith("http") else f"file:///{path.replace(os.sep, '/')}"
                webbrowser.open(uri, new=2)
            else:
                # open_editor, open_spreadsheet, or generic open
                if platform.system() == "Windows":
                    os.startfile(path)
                elif platform.system() == "Darwin":
                    subprocess.Popen(["open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            # Fail silently — don't crash the orchestrator if the OS can't open the file
            pass

    def _handle_render(self, query: str, intent: str, pre_content: str | None = None) -> str:
        """Generate a file/format via ResponseForge.

        pre_content: if provided (from a compound query), use this as the content
                     instead of generating fresh ghost text.
        """
        if not self.forge:
            return self.ghost_respond(query) + " (Output formatting unavailable.)"

        # Special handling for newspaper: fetch live headlines first
        if intent == "newspaper" and self.data_bridge:
            try:
                headlines = self.data_bridge.news_headlines(limit=12)
                # Pass structured data as JSON string to the forge
                import json
                content = json.dumps(headlines) if headlines else "[]"
            except Exception as e:
                content = f"[]  # fetch failed: {e}"
        elif pre_content:
            content = pre_content
        else:
            content = self.ghost_respond(query)

        # Route through forge
        artifact = self.forge.forge(query, content, intent)

        # Auto-open generated files
        self._open_artifact(artifact)

        # If a file was generated, mention it (speech is handled by caller/run loop)
        if artifact.file_path:
            return f"{artifact.spoken_summary} File generated: {artifact.file_path.name}."

        return artifact.spoken_summary

    def _handle_act(self, query: str, intent: str) -> str:
        """Perform an action via WebAgent or CommunicationHub."""
        if intent in ("web_search", "find_price") and self.web_agent:
            # Extract search query from the text
            search_q = query.lower().replace("find", "").replace("search", "").replace("price", "").replace("for", "").strip(" ?")
            result = self.web_agent.search_and_compare(search_q)
            return result.get("summary", "Search completed.")

        if intent in ("check_status", "screen_read") and self.web_agent:
            # Extract URL if present
            import re
            urls = re.findall(r'https?://[^\s]+', query)
            if urls:
                result = self.web_agent.check_status(urls[0])
                return result.get("summary", "Status check completed.")
            return "I need a URL to check the status. What's the website?"

        if intent == "check_email" and self.comm_hub:
            return self.comm_hub.summarize_unread()

        if intent == "draft_email" and self.comm_hub:
            # Parse: "draft a reply to client@example.com about project update saying it's ready"
            return self.comm_hub.draft_reply("Subject", "recipient@example.com", query)

        if intent == "suggest_meeting" and self.comm_hub:
            return self.comm_hub.suggest_meeting_times()

        if intent == "book_appointment" and self.web_agent:
            # Parse: "book me a table at olive garden friday 8pm"
            import re
            url_match = re.search(r'https?://[^\s]+', query)
            if url_match:
                url = url_match.group(0)
            else:
                # Default: try OpenTable or a generic fallback
                url = "https://www.opentable.com"
            result = self.web_agent.book_appointment(
                url=url,
                details={"date": "Friday", "time": "8:00 PM", "party_size": "2"},
            )
            return result.get("summary", "Booking form prepared for your review.")

        if intent == "send_sms" and self.comm_hub:
            return "SMS requires explicit confirmation. Configure Twilio in config/communication.json first."

        # Phase 4 — Visual Cortex
        if intent == "screen_read" and self.visual:
            return self.visual.analyze_screen(query)

        # Phase 4 — Data Bridge
        if intent == "morning_briefing" and self.data_bridge:
            try:
                briefing = self.data_bridge.get_briefing()
                return briefing
            except Exception as e:
                print(f"  [Orchestrator] DataBridge briefing failed: {e}", flush=True)
                return "Morning briefing is unavailable at the moment, sir."

        if intent == "check_alerts" and self.data_bridge:
            try:
                alerts = self.data_bridge.check_alerts()
                if not alerts:
                    return "No urgent alerts at this time, sir."
                return f"{len(alerts)} alert(s): " + " | ".join(alerts[:5])
            except Exception as e:
                print(f"  [Orchestrator] DataBridge alerts failed: {e}", flush=True)
                return "Alert check is unavailable at the moment, sir."

        # Phase 5 — Project Forge
        if intent == "create_project" and self.project_forge:
            # Parse: "I want to learn Spanish in 6 months"
            import re
            goal = query
            deadline_match = re.search(r'(\d+)\s*months?', query, re.I)
            deadline = f"{deadline_match.group(1)} months" if deadline_match else "3 months"
            category = "general"
            if any(w in query.lower() for w in ("spanish", "french", "german", "language", "learn")):
                category = "language"
            elif any(w in query.lower() for w in ("fitness", "gym", "workout", "run", "lose weight")):
                category = "fitness"
            elif any(w in query.lower() for w in ("book", "read", "reading")):
                category = "reading"
            elif any(w in query.lower() for w in ("cert", "certification", "exam")):
                category = "certification"
            proj = self.project_forge.create_project(goal, deadline, category)
            return f"Project '{proj.name}' created with {len(proj.milestones)} milestones. First up: {proj.milestones[0].title}."

        if intent == "check_in_project" and self.project_forge:
            # Parse: "I finished my vocabulary drill" or generic check-in
            return self.project_forge.check_in("latest", "active", 25)

        if intent == "project_status" and self.project_forge:
            return self.project_forge.get_status("latest")

        if intent == "generate_drills" and self.project_forge:
            drills = self.project_forge.generate_drills("latest")
            drill_names = ", ".join(d["type"] for d in drills[:4])
            return f"Generated {len(drills)} drills: {drill_names}. Good luck, sir."

        # Human Chess (v13 standalone)
        if intent == "human_chess" and self.human_chess:
            if self.human_chess.is_running():
                return self.human_chess.stop()
            return self.human_chess.start()

        # Fallback
        return self.ghost_respond(query) + " (Action mode unavailable for this intent.)"

    # ── Helpers ─────────────────────────────────────────────────────────────────

    def _handle_project(self, query: str, intent: str) -> str:
        """Handle project/goal-tracking intents."""
        if not self.project_forge:
            return self.ghost_respond(query) + " (Project tracking unavailable.)"
        # Delegate to _handle_act for specific project intents
        return self._handle_act(query, intent)

    def _handle_vision(self, query: str, intent: str) -> str:
        """Capture webcam and answer a vision query."""
        if not self.visual or not self.visual.vision_analyzer:
            return "My vision system isn't configured, sir. I need a camera and Ollama with moondream."
        return self.visual.look_at_camera(query)

    def _handle_voice(self, query: str, intent: str) -> str:
        """Voice analysis and single-statement lie detection."""
        q = query.lower()

        # ── Establish baseline ──
        if "baseline" in q or "calibrate" in q:
            if not self.lie_detector:
                return "Lie detection requires sounddevice and scipy."
            return self.lie_detector.record_baseline()

        # ── Single-statement lie detect ──
        if intent == "lie_detect" or any(p in q for p in (
            "am i lying", "am i telling the truth", "is that true",
            "was that a lie", "detect lie",
        )):
            return self._run_lie_detect()

        # ── Voice analysis (how do I sound) ──
        if intent == "voice_analysis" or any(p in q for p in (
            "how do i sound", "what do i sound like",
            "do i sound like a human", "do i sound like an alien",
            "analyze my voice", "voice analysis",
        )):
            return self._run_voice_analysis()

        return self.ghost_respond(query)

    def _handle_options(self, query: str, intent: str) -> str:
        """Options trading strategy handler — credit spreads, zen mode, Fidelity workflow."""
        if not _HAS_OPTIONS:
            return "Options trading module is not available."

        engine = _get_options_engine(say_func=self.say)
        q = query.lower().strip()

        # ── Zen mode activation (without dashboard) ──
        if any(p in q for p in ("zen mode", "zenmode", "monitor mode", "watch mode", "alert mode")):
            if "stop" in q or "end" in q or "deactivate" in q or "off" in q:
                return engine.deactivate_zen_mode()
            # Zen-only request: just activate zen, no dashboard
            return engine.activate_zen_mode()

        # ── Fidelity workflow (spoken only) ──
        if any(p in q for p in ("fidelity", "how to place", "how do i enter", "order entry", "active trader")):
            return engine.get_fidelity_steps()

        # ── Market update (spoken only) ──
        if any(p in q for p in ("market update", "what's the market", "spx now", "vix now", "current levels")):
            return engine.get_market_update()

        # ── Strategy brief (spoken only — must explicitly ask for a ticker strategy) ──
        if any(p in q for p in ("strategy", "brief", "explain", "what's the play", "what is the play", "setup for")):
            ticker = "SPX"
            for t in ("spx", "spy", "qqq", "ndx", "iwm", "tlt", "gld"):
                if t in q:
                    ticker = t.upper()
                    break
            return engine.get_strategy_brief(ticker)

        # ── DEFAULT: open dashboard + zen mode ──
        # "options trading", "options dashboard", "show me options", etc. → open the window
        try:
            from modules.jarvis_options_trading import show_dashboard
            show_dashboard(engine)
            engine.activate_zen_mode()
            return "Opening Options Dashboard, sir. Zen mode is active."
        except Exception as e:
            print(f"  [Options] Dashboard launch failed: {e}", flush=True)
            return f"I tried to open the options dashboard but hit an error: {e}"

    def _run_lie_detect(self) -> str:
        """Single-statement lie detection using last recorded audio."""
        if not self.lie_detector:
            return "My lie detection circuits are offline. I need sounddevice and scipy."

        import jarvis_ghost_chat_v12 as v12
        audio = getattr(v12, "_last_recorded_audio", None)
        if audio is None or len(audio) < 1000:
            return "I don't have audio to analyze. Try saying something first."

        if not self.lie_detector.has_baseline():
            return (
                "I need a truthful baseline first. Say 'establish baseline' and tell me something true, "
                "then ask me again after your next statement."
            )

        # Optional visual analysis
        visual = None
        if self.visual and self.visual.vision_analyzer:
            try:
                visual = self.visual.vision_analyzer.analyze_face_stress()
            except Exception:
                pass

        return self.lie_detector.analyze_statement(audio, visual=visual)

    def _run_voice_analysis(self) -> str:
        """Analyze the user's voice from last recorded audio."""
        if not self.voice_analyzer:
            return "My voice analysis module is offline. I need scipy."

        import jarvis_ghost_chat_v12 as v12
        audio = getattr(v12, "_last_recorded_audio", None)
        transcript = getattr(v12, "_last_user_text", "")
        if audio is None or len(audio) < 1000:
            return "I don't have audio to analyze. Try saying something first."

        return self.voice_analyzer.analyze(audio, transcript)

    def _vault_lookup(self, query: str) -> list[dict]:
        if self.vault is None:
            return []
        try:
            return self.vault.search(query, top_k=3)
        except Exception:
            return []


# ── Smoke test ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    def fake_say(text: str) -> None:
        print(f"[SPEAK] {text}")

    def fake_detect(text: str) -> str:
        if "invest" in text.lower():
            return "portfolio_advice"
        if "draw" in text.lower():
            return "draw"
        return "chat"

    def fake_ghost(text: str) -> str:
        return f"Ghost says: {text[:40]}..."

    orch = CognitiveOrchestrator(
        say_func=fake_say,
        intent_detector=fake_detect,
        ghost_responder=fake_ghost,
    )

    tests = [
        "If I invest $500 a month at 7% for 20 years what's the total?",
        "Draw me a whale",
        "How's the weather?",
    ]

    for t in tests:
        print(f"\nUser: {t}")
        resp = orch.handle(t)
        print(f"JARVIS: {resp}")
