# -*- coding: utf-8 -*-
"""
jarvis_patterns.py
════════════════════════════════════════════════════════════════════════════════
Pattern Recognition Engine for JARVIS Ghost v10: Proactive Intelligence.

Tracks recurring user behaviour across four axes:
  • time-of-day   (e.g. checks stocks at 09:00)
  • day-of-week   (e.g. draws on Saturday / Sunday)
  • intent sequence  (e.g. music → drawing)
  • silence pattern  (e.g. long gaps before market open)

Detected patterns are written to a JSON file for persistence across sessions.
════════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

# ══════════════════════════════════════════════════════════════════════════════
#  CONFIG
# ══════════════════════════════════════════════════════════════════════════════

_SCRIPT_DIR = Path(__file__).parent.parent
PATTERNS_FILE = _SCRIPT_DIR / "preferences" / "jarvis_patterns.json"
PATTERNS_FILE.parent.mkdir(parents=True, exist_ok=True)

# Default tunables ─ over-ride by passing kwargs to PatternEngine.__init__
_DEFAULT_MIN_OBSERVATIONS = 3
_DEFAULT_MIN_CONFIDENCE  = 0.70

# Bucketing
_HOUR_BUCKET = 1          # group events within ±1 hour
_SEQUENCE_WINDOW_SEC = 300  # two intents within 5 min count as a sequence
_SILENCE_THRESHOLD_SEC = 3600  # gaps > 1 h are "long silence"

_INTENT_NORMALISATION: dict[str, str] = {
    "stock": "stocks",
    "share": "stocks",
    "equity": "stocks",
    "draw": "drawing",
    "paint": "drawing",
    "sketch": "drawing",
    "song": "music",
    "playlist": "music",
    "tune": "music",
}


# ══════════════════════════════════════════════════════════════════════════════
#  HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def _normalise_intent(raw: str) -> str:
    """Collapse synonyms into a canonical intent label."""
    key = raw.lower().strip()
    return _INTENT_NORMALISATION.get(key, key)


def _hour_label(dt: datetime) -> str:
    """Round to the nearest hour for time-of-day patterns."""
    return f"{dt.hour:02d}:00"


def _day_label(dt: datetime) -> str:
    """Day-of-week label."""
    return dt.strftime("%A")


def _confidence(total: int, matches: int) -> float:
    """Laplace-smoothed confidence for a binary proportion."""
    if total == 0:
        return 0.0
    return (matches + 1) / (total + 2)


# ══════════════════════════════════════════════════════════════════════════════
#  PATTERN ENGINE
# ══════════════════════════════════════════════════════════════════════════════

class PatternEngine:
    """Record user events and surface statistically confident patterns."""

    def __init__(
        self,
        *,
        min_observations: int = _DEFAULT_MIN_OBSERVATIONS,
        min_confidence: float = _DEFAULT_MIN_CONFIDENCE,
        data_file: Path | str | None = None,
    ) -> None:
        """
        Args:
            min_observations: minimum number of matching events before a
                              pattern is reported.
            min_confidence:   minimum confidence threshold (0.0–1.0).
            data_file:        path to the JSON persistence file.
        """
        self.min_observations = max(1, min_observations)
        self.min_confidence   = max(0.0, min(1.0, min_confidence))
        self.data_file = Path(data_file) if data_file else PATTERNS_FILE

        # Internal buffers
        self._events: list[dict[str, Any]] = []
        self._patterns: list[dict[str, Any]] = []

        self._load()

    # ── Persistence ─────────────────────────────────────────────────────────

    def _load(self) -> None:
        """Hydrate events and previously detected patterns from disk."""
        if not self.data_file.exists():
            return
        try:
            payload = json.loads(self.data_file.read_text(encoding="utf-8"))
            self._events   = payload.get("events", [])
            self._patterns = payload.get("patterns", [])
        except Exception as exc:
            print(f"  [PatternEngine load warning: {exc}]", flush=True)
            self._events, self._patterns = [], []

    def _save(self) -> None:
        """Persist events and patterns to disk."""
        try:
            payload = {
                "events": self._events,
                "patterns": self._patterns,
            }
            self.data_file.write_text(
                json.dumps(payload, indent=2, default=str), encoding="utf-8"
            )
        except Exception as exc:
            print(f"  [PatternEngine save warning: {exc}]", flush=True)

    # ── Event intake ────────────────────────────────────────────────────────

    def record_event(self, timestamp: datetime | str, intent: str) -> None:
        """Record a single user intent with its timestamp.

        Args:
            timestamp: ``datetime`` or ISO-8601 string.
            intent:    raw intent keyword (will be normalised).
        """
        if isinstance(timestamp, str):
            timestamp = datetime.fromisoformat(timestamp)

        entry = {
            "iso": timestamp.isoformat(),
            "intent": _normalise_intent(intent),
            "hour": _hour_label(timestamp),
            "day": _day_label(timestamp),
        }
        self._events.append(entry)
        # Prune very old events to keep RAM / disk bounded (keep 90 days)
        cutoff = datetime.now() - timedelta(days=90)
        self._events = [
            e for e in self._events
            if datetime.fromisoformat(e["iso"]) > cutoff
        ]
        self._save()

    # ── Detection ───────────────────────────────────────────────────────────

    def detect_patterns(self) -> list[dict[str, Any]]:
        """Analyse recorded events and return a list of confident patterns.

        Each pattern dict contains:
            * ``type``       – one of ``time_of_day``, ``day_of_week``,
              ``intent_sequence``, ``silence``.
            * ``description``– human-readable summary.
            * ``confidence`` – float 0.0–1.0.
            * ``intent``     – canonical intent (where applicable).
            * ``details``    – extra structured data.
        """
        if len(self._events) < self.min_observations:
            return []

        detected: list[dict[str, Any]] = []

        # 1. Time-of-day patterns
        detected.extend(self._detect_time_of_day())
        # 2. Day-of-week patterns
        detected.extend(self._detect_day_of_week())
        # 3. Intent sequences
        detected.extend(self._detect_sequences())
        # 4. Silence patterns
        detected.extend(self._detect_silence())

        # Sort by confidence descending
        detected.sort(key=lambda p: p["confidence"], reverse=True)

        self._patterns = detected
        self._save()
        return detected

    # ── Time-of-day ─────────────────────────────────────────────────────────

    def _detect_time_of_day(self) -> list[dict[str, Any]]:
        """Find intents that reliably occur at the same hour."""
        results: list[dict[str, Any]] = []
        by_intent_hour: dict[str, Counter] = defaultdict(Counter)

        for ev in self._events:
            by_intent_hour[ev["intent"]].update([ev["hour"]])

        for intent, hour_counter in by_intent_hour.items():
            total = sum(hour_counter.values())
            for hour, count in hour_counter.most_common(3):
                if count < self.min_observations:
                    continue
                conf = _confidence(total, count)
                if conf < self.min_confidence:
                    continue
                results.append({
                    "type": "time_of_day",
                    "description": f"{intent} around {hour}",
                    "confidence": round(conf, 3),
                    "intent": intent,
                    "details": {"hour": hour, "observations": count, "total": total},
                })
        return results

    # ── Day-of-week ─────────────────────────────────────────────────────────

    def _detect_day_of_week(self) -> list[dict[str, Any]]:
        """Find intents that reliably occur on specific days."""
        results: list[dict[str, Any]] = []
        by_intent_day: dict[str, Counter] = defaultdict(Counter)

        for ev in self._events:
            by_intent_day[ev["intent"]].update([ev["day"]])

        for intent, day_counter in by_intent_day.items():
            total = sum(day_counter.values())
            for day, count in day_counter.most_common(3):
                if count < self.min_observations:
                    continue
                conf = _confidence(total, count)
                if conf < self.min_confidence:
                    continue
                results.append({
                    "type": "day_of_week",
                    "description": f"{intent} on {day}s",
                    "confidence": round(conf, 3),
                    "intent": intent,
                    "details": {"day": day, "observations": count, "total": total},
                })
        return results

    # ── Intent sequences ────────────────────────────────────────────────────

    def _detect_sequences(self) -> list[dict[str, Any]]:
        """Find pairs of intents that occur in rapid succession."""
        results: list[dict[str, Any]] = []
        pair_counter: Counter = Counter()
        pair_totals: Counter = Counter()

        events = sorted(self._events, key=lambda e: e["iso"])
        intents = [e["intent"] for e in events]
        times = [datetime.fromisoformat(e["iso"]) for e in events]

        for i in range(len(intents) - 1):
            a, b = intents[i], intents[i + 1]
            if a == b:
                continue
            gap = (times[i + 1] - times[i]).total_seconds()
            pair_totals[(a, b)] += 1
            if gap <= _SEQUENCE_WINDOW_SEC:
                pair_counter[(a, b)] += 1

        for (a, b), count in pair_counter.most_common(10):
            if count < self.min_observations:
                continue
            total = pair_totals[(a, b)]
            conf = _confidence(total, count)
            if conf < self.min_confidence:
                continue
            results.append({
                "type": "intent_sequence",
                "description": f"{a} → {b}",
                "confidence": round(conf, 3),
                "intent": a,
                "details": {
                    "from_intent": a,
                    "to_intent": b,
                    "observations": count,
                    "total_transitions": total,
                },
            })
        return results

    # ── Silence patterns ────────────────────────────────────────────────────

    def _detect_silence(self) -> list[dict[str, Any]]:
        """Detect recurring long gaps before a specific intent."""
        results: list[dict[str, Any]] = []
        gap_counter: Counter = Counter()
        gap_totals: Counter = Counter()

        events = sorted(self._events, key=lambda e: e["iso"])
        if len(events) < 2:
            return results

        for i in range(1, len(events)):
            prev = datetime.fromisoformat(events[i - 1]["iso"])
            curr = datetime.fromisoformat(events[i]["iso"])
            intent = events[i]["intent"]
            gap = (curr - prev).total_seconds()
            gap_totals[intent] += 1
            if gap >= _SILENCE_THRESHOLD_SEC:
                gap_counter[intent] += 1

        for intent, count in gap_counter.most_common(5):
            if count < self.min_observations:
                continue
            total = gap_totals[intent]
            conf = _confidence(total, count)
            if conf < self.min_confidence:
                continue
            results.append({
                "type": "silence",
                "description": f"long silence before {intent}",
                "confidence": round(conf, 3),
                "intent": intent,
                "details": {
                    "observations": count,
                    "total_occurrences": total,
                    "threshold_sec": _SILENCE_THRESHOLD_SEC,
                },
            })
        return results

    # ── Convenience ─────────────────────────────────────────────────────────

    def get_patterns_for_intent(self, intent: str) -> list[dict[str, Any]]:
        """Return cached patterns that match the given canonical intent."""
        needle = _normalise_intent(intent)
        return [p for p in self._patterns if p.get("intent") == needle]

    def summary(self) -> str:
        """Human-readable summary of detected patterns."""
        if not self._patterns:
            return "No patterns detected yet."
        lines = [f"Detected {len(self._patterns)} pattern(s):"]
        for p in self._patterns:
            lines.append(
                f"  • {p['description']} "
                f"(confidence {p['confidence']:.0%})"
            )
        return "\n".join(lines)


# ══════════════════════════════════════════════════════════════════════════════
#  Import-safe default instance
# ══════════════════════════════════════════════════════════════════════════════

_DEFAULT_ENGINE: PatternEngine | None = None

def get_engine(**kwargs) -> PatternEngine:
    """Return a singleton PatternEngine (lazy initialised)."""
    global _DEFAULT_ENGINE
    if _DEFAULT_ENGINE is None:
        _DEFAULT_ENGINE = PatternEngine(**kwargs)
    return _DEFAULT_ENGINE


if __name__ == "__main__":
    # Quick sanity check
    eng = PatternEngine(min_observations=2, min_confidence=0.5)
    now = datetime.now()
    for i in range(5):
        eng.record_event(now.replace(hour=9, minute=0) + timedelta(days=i), "stocks")
    for i in range(3):
        eng.record_event(now.replace(hour=14, minute=0) + timedelta(days=i * 2), "music")
    for i in range(4):
        eng.record_event(
            now.replace(hour=10, minute=0) + timedelta(weeks=i, days=5), "drawing"
        )
    eng.detect_patterns()
    print(eng.summary())
