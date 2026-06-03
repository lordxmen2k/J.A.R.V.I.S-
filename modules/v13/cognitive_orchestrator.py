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
import time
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

    # ── Main entry point ───────────────────────────────────────────────────────

    def handle(self, user_text: str) -> str:
        """
        The central router. Returns the response string.
        May also trigger side effects (say, file generation, etc.).
        """
        # 1. Check for backreferences
        resolved = self.semantic_memory.resolve_backreference(user_text)
        if resolved:
            user_text = f"{resolved}: {user_text}"

        # 2. Detect intent
        intent = self.detect_intent(user_text)

        # 3. Determine cognitive mode
        mode = self._decide_mode(user_text, intent)

        # 4. Route to the right handler
        if mode == "reason" and self.reasoning and self.reasoning.is_analytical(user_text):
            response = self._handle_reason(user_text, intent)
        elif mode == "render":
            response = self._handle_render(user_text, intent)
        elif mode == "act":
            response = self._handle_act(user_text, intent)
        elif mode == "project":
            response = self._handle_project(user_text, intent)
        else:
            response = self._handle_speak(user_text, intent)

        # 5. Post-response reflection (Phase 5)
        if self.reflection and len(response) > 50:
            try:
                reflection = self.reflection.reflect(response, user_text)
                if reflection.corrected_response:
                    response = reflection.corrected_response
                elif reflection.flags:
                    # Append humility note without rewriting
                    humility = " ".join(f.flag_note for f in reflection.flags if f.flag_note)
                    if humility:
                        response += f" ({humility})"
            except Exception as e:
                print(f"  [Orchestrator] Reflection failed: {e}", flush=True)

        # 6. Record in semantic memory
        self.semantic_memory.record(user_text, intent, response)

        return response

    # ── Mode decision ──────────────────────────────────────────────────────────

    def _decide_mode(self, query: str, intent: str) -> str:
        """
        Decide which cognitive mode to use.
        Priority: analytical override > intent map > default speak
        """
        # Analytical override: even if intent is 'chat', if it smells like math, reason
        if self.reasoning and self.reasoning.is_analytical(query):
            return "reason"

        return self._MODE_MAP.get(intent, "speak")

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

    def _handle_render(self, query: str, intent: str) -> str:
        """Generate a file/format via ResponseForge."""
        if not self.forge:
            return self.ghost_respond(query) + " (Output formatting unavailable.)"

        # Get ghost's content first
        content = self.ghost_respond(query)

        # Route through forge
        artifact = self.forge.forge(query, content, intent)

        # If a file was generated, mention it
        if artifact.file_path:
            self.say(artifact.spoken_summary)
            # Could also auto-open the file here
            return f"File generated: {artifact.file_path.name}. Opening now..."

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
            q = query.lower().strip()
            stop_words = ("stop", "end", "quit", "shut down", "close")
            if any(w in q for w in stop_words):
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
