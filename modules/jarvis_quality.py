"""
jarvis_quality.py — Self-Improvement: Response Quality Scoring

Tracks implicit user-feedback signals to score interaction quality.
Persists per-interaction scores and intent-level aggregates to JSON.
Part of JARVIS Ghost v10 — Phase 6: Self-Improvement.
"""

from __future__ import annotations

import json
import os
import time
import warnings
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


DEFAULT_QUALITY_PATH = Path(__file__).with_name("jarvis_quality_log.json")

# --------------------------------------------------------------------------- #
#  Signal constants
# --------------------------------------------------------------------------- #

_POSITIVE_SIGNALS = {
    "thanks": +1,
    "thank you": +1,
    "thx": +1,
    "great": +1,
    "awesome": +1,
    "perfect": +1,
    "good job": +1,
    "nice": +1,
    "cool": +1,
    "ok": 0,
    "okay": 0,
}

_NEGATIVE_SIGNALS = {
    "no": -1,
    "wrong": -1,
    "incorrect": -1,
    "bad": -1,
    "stupid": -2,
    "useless": -2,
    "no i meant": -2,
    "not what i meant": -2,
    "that is not": -1,
    "that's not": -1,
    "repeat": -1,
    "again": -1,
    "huh": -1,
    "what": -1,
    "?": -1,  # standalone question mark in follow-up is often confusion
}

# If the follow-up is identical or nearly identical to the original query,
# treat it as a strong negative signal (user had to repeat themselves).
_REPEAT_PENALTY = -1


# --------------------------------------------------------------------------- #
#  Data model
# --------------------------------------------------------------------------- #

@dataclass
class QualityRecord:
    """A single scored interaction."""

    query: str
    response: str
    follow_up: str
    score: int
    intent: str
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "QualityRecord":
        return cls(**data)


# --------------------------------------------------------------------------- #
#  Engine
# --------------------------------------------------------------------------- #

class QualityTracker:
    """
    Implicit feedback quality tracker.

    Scores interactions by inspecting the user's follow-up utterance for
    positive / negative / confusion signals.  Stores per-interaction logs
    and computes intent-level averages.
    """

    def __init__(self, log_path: Optional[os.PathLike] = None) -> None:
        """
        Args:
            log_path: Path to the JSON persistence file.  Defaults to
                      ``jarvis_quality_log.json`` next to this module.
        """
        self._log_path = Path(log_path) if log_path else DEFAULT_QUALITY_PATH
        self._records: List[QualityRecord] = []
        self._load()

    # -- Persistence -------------------------------------------------------- #

    def _load(self) -> None:
        """Hydrate records from disk, or start fresh."""
        if not self._log_path.exists():
            return
        try:
            raw_text = self._log_path.read_text(encoding="utf-8")
            raw_data = json.loads(raw_text)
            if isinstance(raw_data, list):
                self._records = [QualityRecord.from_dict(item) for item in raw_data]
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            warnings.warn(
                f"Corrupt quality log at {self._log_path}: {exc}. Starting fresh.",
                RuntimeWarning,
                stacklevel=2,
            )
            self._records = []

    def _save(self) -> None:
        """Flush in-memory records to disk."""
        try:
            self._log_path.parent.mkdir(parents=True, exist_ok=True)
            serialised = [r.to_dict() for r in self._records]
            self._log_path.write_text(
                json.dumps(serialised, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError as exc:
            warnings.warn(
                f"Failed to write quality log to {self._log_path}: {exc}",
                RuntimeWarning,
                stacklevel=2,
            )

    # -- Public API --------------------------------------------------------- #

    def score_interaction(
        self,
        query: str,
        response: str,
        follow_up: str,
        intent: str = "unknown",
    ) -> int:
        """
        Score an interaction based on implicit feedback in *follow_up*.

        Signals:
        - Positive words ("thanks", "great", …)  → +1
        - Negative words ("wrong", "bad", …)     → -1
        - Confusion / correction ("no I meant", …) → -2
        - Repeated question (near-identical to *query*) → extra -1

        Args:
            query: The original user query.
            response: JARVIS's response text.
            follow_up: The user's next utterance (may be empty).
            intent: Classified intent label for aggregation.

        Returns:
            The computed integer score.
        """
        score = 0
        follow_lower = follow_up.lower().strip()

        if not follow_lower:
            # No follow-up is treated as neutral (0)
            score = 0
        else:
            # Positive signals
            for phrase, delta in _POSITIVE_SIGNALS.items():
                if phrase in follow_lower:
                    score += delta

            # Negative signals
            for phrase, delta in _NEGATIVE_SIGNALS.items():
                if phrase in follow_lower:
                    score += delta

            # Repeat detection (user restated the original query)
            if self._is_repeat(query, follow_up):
                score += _REPEAT_PENALTY

        # Clamp to a sensible range
        score = max(-5, min(5, score))

        record = QualityRecord(
            query=query,
            response=response,
            follow_up=follow_up,
            score=score,
            intent=intent,
        )
        self._records.append(record)
        self._save()
        return score

    def get_intent_quality(self, intent: str) -> dict:
        """
        Return average quality metrics for a given intent.

        Args:
            intent: Intent label to aggregate.

        Returns:
            Dictionary with keys:
            - ``intent``: the intent label.
            - ``count``: number of recorded interactions.
            - ``average_score``: mean score (float).
            - ``min_score``: lowest score observed.
            - ``max_score``: highest score observed.
            - ``trend``: ``"improving"``, ``"declining"``, or ``"stable"``
              based on the last 5 interactions vs the previous 5.
        """
        subset = [r for r in self._records if r.intent == intent]
        if not subset:
            return {
                "intent": intent,
                "count": 0,
                "average_score": 0.0,
                "min_score": 0,
                "max_score": 0,
                "trend": "insufficient_data",
            }

        scores = [r.score for r in subset]
        avg = sum(scores) / len(scores)

        # Trend: compare mean of last 5 vs previous 5
        trend = "stable"
        if len(scores) >= 10:
            recent = scores[-5:]
            previous = scores[-10:-5]
            if sum(recent) / 5 > sum(previous) / 5 + 0.5:
                trend = "improving"
            elif sum(recent) / 5 < sum(previous) / 5 - 0.5:
                trend = "declining"

        return {
            "intent": intent,
            "count": len(subset),
            "average_score": round(avg, 2),
            "min_score": min(scores),
            "max_score": max(scores),
            "trend": trend,
        }

    def get_global_stats(self) -> Dict[str, Any]:
        """
        Return global quality statistics across all intents.

        Returns:
            Dictionary with keys:
            - ``total_interactions``: total number of scored interactions.
            - ``overall_average``: mean score across all records.
            - ``by_intent``: mapping ``intent -> get_intent_quality(intent)``.
        """
        if not self._records:
            return {
                "total_interactions": 0,
                "overall_average": 0.0,
                "by_intent": {},
            }

        all_scores = [r.score for r in self._records]
        overall_avg = sum(all_scores) / len(all_scores)

        intents = sorted({r.intent for r in self._records})
        by_intent = {intent: self.get_intent_quality(intent) for intent in intents}

        return {
            "total_interactions": len(self._records),
            "overall_average": round(overall_avg, 2),
            "by_intent": by_intent,
        }

    def get_low_quality_intents(self, threshold: float = -0.5) -> List[str]:
        """
        Return intent labels whose average score falls below *threshold*.

        Args:
            threshold: Score floor (default -0.5).

        Returns:
            List of intent labels that need attention.
        """
        bad: List[str] = []
        for intent in {r.intent for r in self._records}:
            stats = self.get_intent_quality(intent)
            if stats["average_score"] < threshold:
                bad.append(intent)
        return sorted(bad)

    # -- Internal helpers --------------------------------------------------- #

    @staticmethod
    def _is_repeat(query: str, follow_up: str, threshold: float = 0.75) -> bool:
        """
        Detect whether *follow_up* is a restatement of *query*.

        Uses difflib.SequenceMatcher on lower-cased, stripped strings.
        """
        if not query or not follow_up:
            return False
        import difflib
        sm = difflib.SequenceMatcher(None, query.lower().strip(), follow_up.lower().strip())
        return sm.ratio() >= threshold
