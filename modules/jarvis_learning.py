"""
jarvis_learning.py — Self-Improvement: Failure Analysis Log

Structured failure logging, root-cause taxonomy, and suggested fixes.
Persists data to a local JSON file.
Part of JARVIS Ghost v10 — Phase 6: Self-Improvement.
"""

from __future__ import annotations

import json
import os
import time
import uuid
import warnings
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


DEFAULT_LOG_PATH = Path(__file__).with_name("jarvis_learning_log.json")


# --------------------------------------------------------------------------- #
#  Data model
# --------------------------------------------------------------------------- #

@dataclass
class FailureRecord:
    """Immutable-ish record of a single failure event."""

    query: str
    intent: str
    error: str
    root_cause: str
    timestamp: float = field(default_factory=time.time)
    record_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    resolved: bool = False
    fix_applied: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FailureRecord":
        return cls(**data)


# --------------------------------------------------------------------------- #
#  Engine
# --------------------------------------------------------------------------- #

class LearningEngine:
    """
    Failure-analysis engine for JARVIS self-improvement.

    Logs structured failures to JSON, surfaces suggested fixes, and
    produces taxonomy statistics so recurring problems can be spotted.
    """

    def __init__(self, log_path: Optional[os.PathLike] = None) -> None:
        """
        Args:
            log_path: Path to the JSON persistence file.  Defaults to
                      ``jarvis_learning_log.json`` next to this module.
        """
        self._log_path = Path(log_path) if log_path else DEFAULT_LOG_PATH
        self._failures: List[FailureRecord] = []
        self._load()

    # -- Persistence -------------------------------------------------------- #

    def _load(self) -> None:
        """Load existing records from disk, or start fresh."""
        if not self._log_path.exists():
            return
        try:
            raw_text = self._log_path.read_text(encoding="utf-8")
            raw_data = json.loads(raw_text)
            if isinstance(raw_data, list):
                self._failures = [FailureRecord.from_dict(item) for item in raw_data]
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            warnings.warn(
                f"Corrupt learning log at {self._log_path}: {exc}. Starting fresh.",
                RuntimeWarning,
                stacklevel=2,
            )
            self._failures = []

    def _save(self) -> None:
        """Flush in-memory records to disk."""
        try:
            self._log_path.parent.mkdir(parents=True, exist_ok=True)
            serialised = [f.to_dict() for f in self._failures]
            self._log_path.write_text(
                json.dumps(serialised, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError as exc:
            warnings.warn(
                f"Failed to write learning log to {self._log_path}: {exc}",
                RuntimeWarning,
                stacklevel=2,
            )

    # -- Public API --------------------------------------------------------- #

    def log_failure(
        self,
        query: str,
        intent: str,
        error: str,
        root_cause: str,
    ) -> str:
        """
        Store a structured failure record.

        Args:
            query: The user's original query that triggered the failure.
            intent: Classified intent (e.g. ``"weather"``, ``"music"``).
            error: Exception message or human-readable error description.
            root_cause: Free-text taxonomy label (e.g. ``"missing_api_key"``,
                        ``"bad_intent_match"``, ``"network_timeout"``).

        Returns:
            The unique ``record_id`` assigned to this entry.
        """
        record = FailureRecord(
            query=query,
            intent=intent,
            error=error,
            root_cause=root_cause,
        )
        self._failures.append(record)
        self._save()
        return record.record_id

    def mark_resolved(self, record_id: str, fix_applied: Optional[str] = None) -> bool:
        """
        Mark a failure record as resolved.

        Args:
            record_id: The 8-character ID returned by :meth:`log_failure`.
            fix_applied: Optional description of the fix.

        Returns:
            ``True`` if the record was found and updated.
        """
        for rec in self._failures:
            if rec.record_id == record_id:
                rec.resolved = True
                rec.fix_applied = fix_applied
                self._save()
                return True
        return False

    def get_suggestions(self, intent: Optional[str] = None, top_n: int = 5) -> List[str]:
        """
        Return a list of suggested fixes based on historical failures.

        Heuristics:
        - Most common unresolved root-causes are surfaced first.
        - If *intent* is provided, only failures for that intent are considered.

        Args:
            intent: Filter suggestions to a specific intent (optional).
            top_n: Maximum number of suggestions to return.

        Returns:
            List of human-readable suggestion strings.
        """
        pool = self._failures
        if intent is not None:
            pool = [f for f in pool if f.intent == intent]

        unresolved = [f for f in pool if not f.resolved]
        if not unresolved:
            return []

        cause_counts: Dict[str, int] = {}
        for rec in unresolved:
            cause_counts[rec.root_cause] = cause_counts.get(rec.root_cause, 0) + 1

        # Sort by frequency descending
        sorted_causes = sorted(cause_counts.items(), key=lambda x: x[1], reverse=True)

        suggestions: List[str] = []
        for cause, count in sorted_causes[:top_n]:
            # Map common root causes to canned suggestions
            suggestion = self._suggestion_for(cause, count)
            suggestions.append(suggestion)

        return suggestions

    def get_failure_stats(self) -> Dict[str, Any]:
        """
        Produce taxonomy counts and summary statistics.

        Returns:
            Dictionary with keys:
            - ``total_failures``: overall count.
            - ``unresolved_count``: failures not yet marked resolved.
            - ``resolved_count``: failures marked resolved.
            - ``by_intent``: ``{intent: count}`` mapping.
            - ``by_root_cause``: ``{root_cause: count}`` mapping.
            - ``top_unresolved``: list of ``(root_cause, count)`` tuples.
        """
        total = len(self._failures)
        unresolved = [f for f in self._failures if not f.resolved]
        resolved = [f for f in self._failures if f.resolved]

        by_intent: Dict[str, int] = {}
        by_root_cause: Dict[str, int] = {}
        for rec in self._failures:
            by_intent[rec.intent] = by_intent.get(rec.intent, 0) + 1
            by_root_cause[rec.root_cause] = by_root_cause.get(rec.root_cause, 0) + 1

        unresolved_causes: Dict[str, int] = {}
        for rec in unresolved:
            unresolved_causes[rec.root_cause] = unresolved_causes.get(rec.root_cause, 0) + 1

        top_unresolved = sorted(
            unresolved_causes.items(), key=lambda x: x[1], reverse=True
        )

        return {
            "total_failures": total,
            "unresolved_count": len(unresolved),
            "resolved_count": len(resolved),
            "by_intent": by_intent,
            "by_root_cause": by_root_cause,
            "top_unresolved": top_unresolved,
        }

    def get_failures(
        self,
        intent: Optional[str] = None,
        root_cause: Optional[str] = None,
        unresolved_only: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Retrieve raw failure records, optionally filtered.

        Args:
            intent: Filter by intent label.
            root_cause: Filter by root-cause label.
            unresolved_only: If ``True``, exclude resolved records.

        Returns:
            List of record dictionaries.
        """
        results: List[FailureRecord] = self._failures
        if intent is not None:
            results = [r for r in results if r.intent == intent]
        if root_cause is not None:
            results = [r for r in results if r.root_cause == root_cause]
        if unresolved_only:
            results = [r for r in results if not r.resolved]
        return [r.to_dict() for r in results]

    # -- Internal helpers --------------------------------------------------- #

    @staticmethod
    def _suggestion_for(root_cause: str, count: int) -> str:
        """Map a root-cause slug to a human-readable suggestion."""
        cause_lower = root_cause.lower()

        # Canonical suggestion map
        _SUGGESTION_MAP = {
            "missing_api_key": "Verify that all required API keys are present in the environment or config file.",
            "bad_intent_match": "Retrain or refine the intent classifier; consider adding more training examples for this intent.",
            "network_timeout": "Check network connectivity and consider increasing timeout values or adding retry logic.",
            "rate_limit": "Implement exponential backoff and respect rate-limit headers from the upstream service.",
            "parsing_error": "Review the response schema; the parser may be out of date with the upstream API.",
            "permission_denied": "Ensure the running user has the correct file-system or API permissions.",
            "module_not_found": "Install the missing dependency or degrade gracefully when optional modules are absent.",
            "unknown_command": "Add the command to the recognised set, or improve the command parser's fuzzy matching.",
        }

        for key, suggestion in _SUGGESTION_MAP.items():
            if key in cause_lower:
                return f"[{count} hits] {suggestion}"

        return f"[{count} hits] Investigate root cause '{root_cause}' and add mitigation logic."
