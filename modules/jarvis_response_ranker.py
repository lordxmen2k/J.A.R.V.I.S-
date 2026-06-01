"""
modules/jarvis_response_ranker.py
═══════════════════════════════════════════════════════════════════════════════
Response Ranking & Selection for JARVIS Ghost v10 — Phase 1.3

Quality-gates every response before TTS. For chat intents, generates
multiple candidates and picks the most relevant, coherent, and diverse.

Metrics:
  • Relevance   – embedding cosine similarity(query, response)
  • Coherence   – sentence structure, length, no artifact detection
  • Diversity   – penalizes near-duplicates of recent responses
  • Factuality  – for data intents, checks key numbers are present

Model: Reuses the intent classifier's SentenceTransformer if available;
       falls back to keyword overlap if not.
═══════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import re, math, time
from typing import Any


class ResponseRanker:
    """Scores, ranks, and validates JARVIS responses before TTS."""

    # Weights for composite quality score
    _W_RELEVANCE = 0.45
    _W_COHERENCE = 0.30
    _W_DIVERSITY = 0.25

    # Thresholds
    MIN_COMPOSITE_SCORE = 0.35
    MIN_COHERENCE_SCORE = 0.20

    def __init__(self, embedding_model: Any | None = None, history_size: int = 20):
        self._model = embedding_model
        self._history: list[str] = []          # recent responses (for diversity)
        self._history_size = history_size
        self._query_history: list[str] = []    # recent queries
        self._score_log: list[dict] = []       # (query, intent, scores) for monitoring

    # ── Public API ──────────────────────────────────────────────────────

    def rank_chat_candidates(self, query: str, candidate_generator, n: int = 3) -> tuple[str, dict]:
        """
        Generate N chat candidates and return the best one + its scores.
        candidate_generator: callable() -> str  (called N times)
        """
        candidates = []
        for _ in range(n):
            try:
                c = candidate_generator()
                if c and len(c.strip()) > 3:
                    candidates.append(c)
            except Exception:
                continue

        # De-duplicate while preserving order
        seen = set()
        unique = []
        for c in candidates:
            key = c.lower().strip()
            if key not in seen:
                seen.add(key)
                unique.append(c)

        if not unique:
            return "I'm not sure what to say to that.", {"composite": 0.0}
        if len(unique) == 1:
            scores = self.score(query, unique[0], intent="chat")
            return unique[0], scores

        best_resp, best_scores = self._pick_best(query, unique, intent="chat")
        return best_resp, best_scores

    def validate(self, query: str, intent: str, response: str, context: dict | None = None) -> tuple[bool, str, dict]:
        """
        Pre-TTS quality gate. Returns (ok, reason, scores).
        If ok=False, reason explains why; caller should fallback.
        """
        if not response or len(response.strip()) < 3:
            return False, "empty_response", {"composite": 0.0}

        scores = self.score(query, response, intent=intent)

        # Hard reject: incoherent gibberish
        if scores["coherence"] < self.MIN_COHERENCE_SCORE:
            return False, "incoherent", scores

        # Hard reject for data intents: missing expected data
        if intent in ("stock_price", "stock_research", "market_overview"):
            if context and "expected_price" in context:
                price_str = f"{context['expected_price']:,.2f}"
                if price_str not in response and str(context["expected_price"]) not in response:
                    # Allow if response contains "unavailable" or "N/A"
                    if not any(w in response.lower() for w in ("unavailable", "n/a", "couldn't", "failed")):
                        return False, "missing_expected_data", scores

        # Soft warning: low composite score still allowed but logged
        if scores["composite"] < self.MIN_COMPOSITE_SCORE:
            scores["warning"] = "low_composite_score"

        self._log_score(query, intent, scores)
        return True, "", scores

    def score(self, query: str, response: str, intent: str = "chat") -> dict:
        """Compute all quality metrics for a single response."""
        rel = self._relevance_score(query, response)
        coh = self._coherence_score(response)
        div = self._diversity_score(response)
        composite = rel * self._W_RELEVANCE + coh * self._W_COHERENCE + div * self._W_DIVERSITY
        return {
            "relevance": round(rel, 3),
            "coherence": round(coh, 3),
            "diversity": round(div, 3),
            "composite": round(composite, 3),
        }

    def record_response(self, response: str, query: str = "") -> None:
        """Add a delivered response to history for future diversity scoring."""
        self._history.append(response.strip())
        self._query_history.append(query.strip())
        if len(self._history) > self._history_size:
            self._history.pop(0)
            self._query_history.pop(0)

    def get_stats(self) -> dict:
        """Return aggregate quality stats for monitoring."""
        if not self._score_log:
            return {}
        comps = [s["scores"]["composite"] for s in self._score_log]
        return {
            "n_scored": len(self._score_log),
            "avg_composite": round(sum(comps) / len(comps), 3),
            "min_composite": round(min(comps), 3),
            "max_composite": round(max(comps), 3),
        }

    # ── Internal scorers ────────────────────────────────────────────────

    def _relevance_score(self, query: str, response: str) -> float:
        """0.0–1.0 cosine similarity between query and response embeddings."""
        if self._model is not None and self._model is not False:
            try:
                import numpy as np
                vecs = self._model.encode([query, response], convert_to_numpy=True, show_progress_bar=False)
                a, b = vecs[0], vecs[1]
                sim = float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
                # Map from [-1,1] to [0,1]
                return max(0.0, (sim + 1.0) / 2.0)
            except Exception:
                pass
        # Fallback: keyword overlap Jaccard
        return self._keyword_overlap(query, response)

    def _coherence_score(self, response: str) -> float:
        """0.0–1.0 basic text quality heuristics."""
        text = response.strip()
        if not text:
            return 0.0

        score = 0.5  # baseline

        # Length bonus (sweet spot: 20–200 chars)
        L = len(text)
        if L < 10:
            score -= 0.3
        elif L < 20:
            score -= 0.1
        elif 20 <= L <= 200:
            score += 0.15
        elif L > 400:
            score -= 0.1  # too long might be rambling

        # Sentence structure: needs at least one complete sentence
        sentences = [s.strip() for s in re.split(r"[.!?]+", text) if s.strip()]
        if not sentences:
            score -= 0.2
        elif len(sentences) >= 2:
            score += 0.05

        # No repeating the same word 3+ times in a row
        if re.search(r"(\b\w+\b)(\s+\1){2,}", text, re.IGNORECASE):
            score -= 0.3

        # No excessive punctuation
        if text.count("!") > 3 or text.count("?") > 3:
            score -= 0.15

        # Starts with capital (or is all-caps acronym like "AAPL")
        if text[0].isupper():
            score += 0.05

        return max(0.0, min(1.0, score))

    def _diversity_score(self, response: str) -> float:
        """0.0–1.0 penalizes responses similar to recent history."""
        if not self._history:
            return 1.0

        resp_lower = response.lower().strip()
        # Exact match penalty
        for past in self._history[-5:]:
            if past.lower().strip() == resp_lower:
                return 0.0

        # High overlap penalty (Jaccard > 0.7)
        best_overlap = 0.0
        for past in self._history:
            overlap = self._keyword_overlap(response, past)
            if overlap > best_overlap:
                best_overlap = overlap

        # Scale: 0.7 overlap → 0.3 diversity, 0.0 overlap → 1.0 diversity
        diversity = 1.0 - max(0.0, (best_overlap - 0.3) / 0.7)
        return max(0.0, min(1.0, diversity))

    # ── Helpers ─────────────────────────────────────────────────────────

    def _pick_best(self, query: str, candidates: list[str], intent: str = "chat") -> tuple[str, dict]:
        best_resp = candidates[0]
        best_scores = self.score(query, best_resp, intent)
        for c in candidates[1:]:
            s = self.score(query, c, intent)
            if s["composite"] > best_scores["composite"]:
                best_resp = c
                best_scores = s
        return best_resp, best_scores

    def _keyword_overlap(self, a: str, b: str) -> float:
        """Jaccard similarity of word sets, ignoring stopwords."""
        stops = {
            "the", "a", "an", "is", "are", "was", "were", "be", "been",
            "being", "have", "has", "had", "do", "does", "did", "will",
            "would", "could", "should", "may", "might", "must", "shall",
            "can", "need", "dare", "ought", "used", "to", "of", "in",
            "for", "on", "with", "at", "by", "from", "as", "into",
            "through", "during", "before", "after", "above", "below",
            "between", "under", "and", "but", "or", "yet", "so", "if",
            "because", "although", "though", "while", "where", "when",
            "that", "which", "who", "whom", "whose", "what", "this",
            "these", "those", "i", "you", "he", "she", "it", "we", "they",
            "me", "him", "her", "us", "them", "my", "your", "his",
            "its", "our", "their", "mine", "yours", "hers", "ours",
            "theirs", "jarvis",
        }
        sa = set(w.strip(".,!?;:\"'") for w in a.lower().split() if len(w) > 2) - stops
        sb = set(w.strip(".,!?;:\"'") for w in b.lower().split() if len(w) > 2) - stops
        if not sa and not sb:
            return 1.0
        inter = len(sa & sb)
        union = len(sa | sb)
        return inter / union if union else 0.0

    def _log_score(self, query: str, intent: str, scores: dict) -> None:
        self._score_log.append({
            "timestamp": time.time(),
            "query": query[:100],
            "intent": intent,
            "scores": scores,
        })
        # Keep last 1000 entries
        if len(self._score_log) > 1000:
            self._score_log = self._score_log[-1000:]
