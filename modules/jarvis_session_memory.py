"""
modules/jarvis_session_memory.py
═══════════════════════════════════════════════════════════════════════════════
Working Memory & Session Context for JARVIS Ghost v10.

Tracks the last N conversation turns, resolves anaphoric references
("it", "them", "that", "how much?"), and maintains context across
multi-turn interactions.

Key behaviors:
  • record()         — logs a conversation turn (user text, intent, entity)
  • resolve()        — expands pronouns / short queries using context
  • get_context()    — returns current context for debugging / logging
  • clear()          — wipes session (on goodbye / manual reset)
  • entity_decay()   — old topics fade after max_turns unless reinforced
═══════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import time
from collections import deque


class SessionContext:
    """Lightweight working memory for a single conversation session."""

    def __init__(self, max_turns: int = 10):
        self.max_turns = max(max_turns, 3)
        self.turns: deque[dict] = deque(maxlen=self.max_turns)
        self._topic: str | None = None
        self._entity: str | None = None
        self._intent: str | None = None
        self._pending_clarification: str | None = None

    # ── Core recording ────────────────────────────────────────────────────

    def record(
        self,
        user_text: str,
        intent: str,
        entity: str | None = None,
        response_summary: str | None = None,
    ) -> None:
        """Log a conversation turn."""
        turn = {
            "timestamp": time.time(),
            "user_text": user_text.strip(),
            "intent": intent,
            "entity": entity,
            "response_summary": response_summary,
        }
        self.turns.append(turn)

        # Update working pointers
        self._intent = intent
        if entity:
            self._entity = entity
        if intent not in ("greeting", "farewell", "chat", "yes", "no"):
            # Use the user's raw text as topic (stripped of fluff)
            self._topic = user_text.strip()

    # ── Anaphora resolution ───────────────────────────────────────────────

    def resolve(self, query: str) -> str:
        """
        Expand pronouns / vague references using session context.
        Returns the original query if nothing matches.
        """
        q = query.strip().lower()

        # Exact pronoun / anaphor patterns
        # Pronouns prefer entity (specific named thing); "this"/"that" prefer entity too
        anaphor_map = {
            "it": self._entity,
            "that": self._entity or self._topic,
            "them": self._entity,
            "this": self._entity or self._topic,
        }

        # Direct pronoun queries
        if q in anaphor_map and anaphor_map[q]:
            return anaphor_map[q]

        # "How much?" → last stock/crypto/price topic
        if q in ("how much?", "how much", "what's the price?", "what is the price?",
                 "price?", "current price?", "what's it at?", "what is it at?"):
            if self._entity:
                return f"What's the price of {self._entity}?"
            if self._topic:
                return f"What's the price of {self._topic}?"

        # "Research it" / "Research that" / "Analyze it"
        if q.startswith(("research ", "analyze ", "look up ", "check ", "pull up ")):
            for pronoun, replacement in anaphor_map.items():
                if replacement and q.endswith(f" {pronoun}"):
                    return query.rsplit(" ", 1)[0] + f" {replacement}"

        # "What about ___?" → if blank, use last entity
        if q.startswith("what about") and len(q.split()) <= 3:
            tail = q[len("what about"):].strip()
            if not tail or tail in anaphor_map:
                if self._entity:
                    return f"What about {self._entity}?"
                if self._topic:
                    return f"What about {self._topic}?"

        # "More on that" / "Tell me more" / "Details?"
        if q in ("more", "more on that", "tell me more", "details", "details?",
                 "more details", "more info", "more information"):
            if self._entity:
                return f"Research {self._entity}"
            if self._topic:
                return self._topic

        # No match — return original
        return query

    # ── Context accessors ─────────────────────────────────────────────────

    def last_intent(self) -> str | None:
        return self._intent

    def last_entity(self) -> str | None:
        return self._entity

    def last_topic(self) -> str | None:
        return self._topic

    def get_context_string(self) -> str:
        """Human-readable summary of current context."""
        parts = []
        if self._entity:
            parts.append(f"entity={self._entity}")
        if self._intent:
            parts.append(f"intent={self._intent}")
        if self._topic:
            parts.append(f"topic={self._topic[:40]}")
        return " ".join(parts) if parts else "(empty)"

    def to_dict(self) -> dict:
        """Serialize for inspection / debugging."""
        return {
            "last_intent": self._intent,
            "last_entity": self._entity,
            "last_topic": self._topic,
            "pending_clarification": self._pending_clarification,
            "turn_count": len(self.turns),
            "recent_turns": list(self.turns)[-3:],
        }

    # ── Lifecycle ─────────────────────────────────────────────────────────

    def clear(self) -> None:
        """Wipe session (goodbye, reset, or new user)."""
        self.turns.clear()
        self._topic = None
        self._entity = None
        self._intent = None
        self._pending_clarification = None

    def set_pending_clarification(self, question: str | None) -> None:
        """When JARVIS asks "Which stock?", record the pending question."""
        self._pending_clarification = question

    def pending_clarification(self) -> str | None:
        return self._pending_clarification


# ── ═══════════════════════════════════════════════════════════════════════
#  Singleton (import once, use everywhere)
# ═══════════════════════════════════════════════════════════════════════

_session: SessionContext | None = None


def get_session() -> SessionContext:
    global _session
    if _session is None:
        _session = SessionContext()
    return _session


def reset_session() -> None:
    global _session
    _session = SessionContext()
