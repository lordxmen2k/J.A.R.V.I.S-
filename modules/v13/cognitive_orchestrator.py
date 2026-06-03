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
        "stock_price": "speak",           # simple lookup
        "stock_research": "speak",
        "portfolio_advice": "reason",      # may involve calculations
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
        else:
            response = self._handle_speak(user_text, intent)

        # 5. Record in semantic memory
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
        """Perform an action. For now, fall back to speech until WebAgent is built."""
        # Phase 3 will replace this with actual agents
        return self.ghost_respond(query) + " (Web actions coming in v13 Phase 3.)"

    # ── Helpers ─────────────────────────────────────────────────────────────────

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
