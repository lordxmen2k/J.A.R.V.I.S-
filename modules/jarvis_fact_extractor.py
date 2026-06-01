"""
modules/jarvis_fact_extractor.py
═══════════════════════════════════════════════════════════════════════════════
Rule-Based Fact Extractor for JARVIS Ghost v10 — Phase 2.2

Extracts (subject, relation, object) triples from user utterances
using regex + keyword templates. No ML required for 80%+ of facts.

Patterns:
  "I like/love/hate/prefer X"        → (Gerald, likes, X)
  "I live in / am from X"            → (Gerald, lives_in, X)
  "I work at / for X"                → (Gerald, works_at, X)
  "My favorite X is Y"               → (Gerald, favorite_X, Y)
  "I watch / follow X"               → (Gerald, watches, X)
  "I own / have X"                   → (Gerald, owns, X)
  "Remind me to X at Y"              → (Gerald, reminder, "X @ Y")
  "I am a / work as X"               → (Gerald, profession, X)
  "My name is X"                     → (user_name, X)
═══════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import re
from typing import Any


class FactExtractor:
    """Extract structured facts from natural-language utterances."""

    def __init__(self, default_subject: str = "Gerald"):
        self.default_subject = default_subject

    # ── Pattern registry ────────────────────────────────────────────────
    # Each entry: (relation_name, list_of_regex_patterns, group_indices)
    _PATTERNS: list[tuple[str, list[str], tuple[int, ...]]] = [
        # Preference patterns
        ("likes", [
            r"\bi\s+(?:like|love|enjoy)\s+(.+?)(?:\.|$|\band\b)",
            r"\bi\s+(?:really\s+)?(?:like|love)\s+(.+?)(?:\.|$|\band\b)",
        ], (1,)),
        ("dislikes", [
            r"\bi\s+(?:hate|dislike|can't\s+stand)\s+(.+?)(?:\.|$|\band\b)",
        ], (1,)),
        ("prefers", [
            r"\bi\s+prefer\s+(.+?)(?:\.|$|\bover\b|\bto\b)",
        ], (1,)),
        # Location
        ("lives_in", [
            r"\bi\s+(?:live\s+in|am\s+from)\s+(.+?)(?:\.|$|\band\b)",
            r"\bi\s+(?:live\s+at|reside\s+in)\s+(.+?)(?:\.|$|\band\b)",
        ], (1,)),
        # Work
        ("works_at", [
            r"\bi\s+(?:work\s+(?:at|for)|am\s+employed\s+by)\s+(.+?)(?:\.|$|\band\b)",
        ], (1,)),
        ("profession", [
            r"\bi\s+(?:am\s+a|work\s+as)\s+(.+?)(?:\.|$|\band\b)",
        ], (1,)),
        # Ownership
        ("owns", [
            r"\bi\s+(?:own|have|bought)\s+(?:a|an|some)?\s*(.+?)(?:\.|$|\band\b)",
        ], (1,)),
        # Watching / following
        ("watches", [
            r"\bi\s+(?:watch|follow)\s+(.+?)(?:\.|$|\band\b)",
            r"\bi\s+(?:keep\s+an\s+eye\s+on)\s+(.+?)(?:\.|$|\band\b)",
        ], (1,)),
        # Favorites
        ("favorite_genre", [
            r"\bmy\s+favorite\s+(?:genre|type)\s+(?:of\s+music\s+)?is\s+(.+?)(?:\.|$|\band\b)",
            r"\bi\s+(?:like|love)\s+(.+?)\s+music",
        ], (1,)),
        ("favorite_food", [
            r"\bmy\s+favorite\s+food\s+(?:is)?\s*(.+?)(?:\.|$|\band\b)",
        ], (1,)),
        ("favorite_book", [
            r"\bmy\s+favorite\s+book\s+(?:is)?\s*(.+?)(?:\.|$|\band\b)",
        ], (1,)),
        # Reminders
        ("reminder", [
            r"\bremind\s+me\s+(?:to\s+)?(.+?)(?:\s+at\s+(.+?))?(?:\.|$)\b",
        ], (1, 2)),
        # Name
        ("name", [
            r"\bmy\s+name\s+is\s+(.+?)(?:\.|$|\band\b)",
            r"\bi\s+am\s+called\s+(.+?)(?:\.|$|\band\b)",
        ], (1,)),
        # Risk / investing
        ("risk_tolerance", [
            r"\bi\s+(?:am|have)\s+(?:a|an)?\s*(aggressive|conservative|moderate)\s+(?:investor|risk\s+tolerance)",
        ], (1,)),
        # Schedule / routine
        ("wake_time", [
            r"\bi\s+(?:wake\s+up|get\s+up)\s+(?:at|around)\s+(.+?)(?:\.|$|\band\b)",
        ], (1,)),
    ]

    def extract(self, text: str, intent: str = "", response: str = "",
                context: dict | None = None) -> list[dict]:
        """
        Extract facts from a user utterance.
        Returns list of dicts: {"subject", "relation", "object", "confidence"}
        """
        t = text.lower().strip()
        facts = []
        subject = self.default_subject

        # Override subject if name was previously learned
        if context and "user_name" in context:
            subject = context["user_name"]

        seen_relations = set()
        for relation, patterns, groups in self._PATTERNS:
            if relation in seen_relations:
                continue
            for pat in patterns:
                m = re.search(pat, t, re.IGNORECASE)
                if not m:
                    continue
                # Extract object from capture groups
                objects = []
                for gi in groups:
                    if gi <= len(m.groups()) and m.group(gi):
                        val = m.group(gi).strip().rstrip(".,!?;")
                        if val and len(val) > 1:
                            objects.append(val)
                if not objects:
                    continue

                # Special case: name changes default subject for future
                if relation == "name":
                    subject = objects[0].title()

                for obj in objects:
                    obj = obj.strip().rstrip(".,!?;")
                    if len(obj) < 2:
                        continue
                    # Title-case for readability (preserves multi-word like "New York")
                    obj = " ".join(w.capitalize() for w in obj.split())
                    facts.append({
                        "subject": subject,
                        "relation": relation,
                        "object": obj,
                        "confidence": 0.85,
                    })
                seen_relations.add(relation)
                break  # only first matching pattern per relation

        # Intent-based inference (implicit facts)
        if intent == "stock_price" or intent == "stock_research":
            ticker = self._extract_ticker(text)
            if ticker:
                facts.append({
                    "subject": subject,
                    "relation": "watches",
                    "object": ticker.upper(),
                    "confidence": 0.6,
                })

        if intent == "create_music":
            genre = self._extract_genre(text)
            if genre:
                facts.append({
                    "subject": subject,
                    "relation": "prefers_genre",
                    "object": genre,
                    "confidence": 0.6,
                })

        return facts

    # ── Helpers ─────────────────────────────────────────────────────────

    _KNOWN_TICKERS = {
        "AAPL", "MSFT", "GOOGL", "GOOG", "AMZN", "TSLA", "NVDA", "META",
        "NFLX", "AMD", "INTC", "CRM", "ORCL", "IBM", "UBER", "LYFT",
        "SHOP", "SQ", "PYPL", "COIN", "PLTR", "SNOW", "ZM", "ROKU",
        "BABA", "TCEHY", "JD", "NIO", "XPEV", "LI",
        "SPY", "QQQ", "DIA", "IWM", "VTI", "VOO", "VXUS",
        "JPM", "BAC", "WFC", "GS", "MS", "C", "AXP",
        "JNJ", "PFE", "UNH", "ABBV", "MRK", "LLY",
        "PG", "KO", "PEP", "WMT", "COST", "HD", "LOW",
        "V", "MA", "AXP", "DIS", "NKE", "LULU",
        "BA", "LMT", "RTX", "GE", "HON",
        "XOM", "CVX", "COP", "OXY", "SLB",
        "T", "VZ", "TMUS", "CMCSA", "CHTR",
    }

    def _extract_ticker(self, text: str) -> str | None:
        t = text.upper()
        for tk in self._KNOWN_TICKERS:
            if re.search(rf"\b{re.escape(tk)}\b", t):
                return tk
        return None

    def _extract_genre(self, text: str) -> str | None:
        genres = {
            "jazz", "blues", "rock", "classical", "electronic", "ambient",
            "hip hop", "rap", "pop", "country", "funk", "soul", "metal",
            "orchestral", "baroque", "romantic", "reggae", "lo-fi", "lofi",
            "folk", "indie", "edm", "techno", "house", "trance",
        }
        t = text.lower()
        for g in genres:
            if g in t:
                return g
        return None
