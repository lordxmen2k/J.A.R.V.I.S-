# -*- coding: utf-8 -*-
"""
JARVIS v13 — Reflection Engine
═══════════════════════════════════════════════════════════════════════════════
Post-response validation layer. Extracts factual claims, cross-checks them
against the Knowledge Vault, and self-corrects when confidence is low or
claims are contradicted.

No LLM required — uses regex heuristics + optional vault search.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

# ── Lazy imports ─────────────────────────────────────────────────────────────
try:
    import numpy as np
    _HAS_NUMPY = True
except ImportError:
    _HAS_NUMPY = False

try:
    from sentence_transformers import SentenceTransformer
    _HAS_ST = True
except ImportError:
    _HAS_ST = False


# ── Data structures ──────────────────────────────────────────────────────────
@dataclass
class Claim:
    text: str
    claim_type: str  # e.g. "is_a", "has_a", "means", "date", "measurement", "entity"
    span: tuple[int, int] = (0, 0)


@dataclass
class ClaimCheck:
    claim: Claim
    confidence: float  # 0.0 – 1.0
    status: str  # "verified", "tentative", "contradicted", "unchecked"
    sources: list[dict] = field(default_factory=list)


@dataclass
class ReflectionResult:
    original: str
    corrected: str
    checks: list[ClaimCheck]
    was_corrected: bool = False


# ── Engine ───────────────────────────────────────────────────────────────────
class ReflectionEngine:
    """
    After every response >50 words, cross-check claims against Knowledge Vault.
    Flag low-confidence facts. Self-correct if needed.
    """

    _NEGATIONS = {
        "not", "no", "never", "none", "nothing", "nobody", "nowhere",
        "neither", "nor", "false", "incorrect", "wrong", "didn't", "doesn't",
        "don't", "wasn't", "weren't", "isn't", "aren't", "hasn't", "haven't",
        "cannot", "can't", "won't", "wouldn't", "shouldn't", "couldn't",
    }

    _SKIP_ENTITY_LEADS = {
        "the", "a", "an", "this", "that", "it", "he", "she", "they",
        "we", "you", "i", "in", "on", "at", "to", "for", "of", "with", "by",
    }

    # (regex, claim_type) — order matters: more specific first
    _CLAIM_PATTERNS = [
        # X is/was Y  (group 2 catches optional negation)
        (
            r"\b([A-Z][a-zA-Z\s,]{2,40}?)\s+(?:is|was|are|were)\s+(not\s+)?([^.]+?)(?:\.|$)",
            "is_a",
        ),
        # X has/had Y (group 2 catches optional negation)
        (
            r"\b([A-Z][a-zA-Z\s,]{2,40}?)\s+(?:has|have|had)\s+(no\s+)?([^.]+?)(?:\.|$)",
            "has_a",
        ),
        # X means Y
        (
            r"\b([A-Z][a-zA-Z\s,]{2,40}?)\s+means\s+([^.]+?)(?:\.|$)",
            "means",
        ),
        # Dates: in 2023, on January 1, since last year, etc.
        (
            r"\b(in|on|since|until|during)\s+((?:the\s+)?(?:\d{4}|(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)(?:\s+\d{1,2}(?:st|nd|rd|th)?)?(?:,?\s+\d{4})?))",
            "date",
        ),
        # Measurements: 50 miles, $100, 12.5%, etc.
        (
            r"(\$\d+(?:,\d{3})*(?:\.\d+)?|\d+(?:,\d{3})*(?:\.\d+)?)\s*(miles|km|kg|pounds|lbs|tons|dollars|USD|%|percent|degrees|°C|°F|mph|km/h|hours|minutes|seconds|days|years|people|users|members)",
            "measurement",
        ),
    ]

    _st_model: Any | None = None

    def __init__(
        self,
        knowledge_lookup: Callable[[str], list[dict]] | None = None,
        memory_path: str | Path | None = None,
    ):
        self.knowledge_lookup = knowledge_lookup
        self.memory_path = Path(memory_path) if memory_path else Path("outputs/humility_memory.json")
        self.memory_path.parent.mkdir(parents=True, exist_ok=True)
        self._humility_memory: list[dict] = self._load_humility_memory()

    # ── Public API ────────────────────────────────────────────────────────────

    def reflect(self, response: str, query: str = "") -> ReflectionResult:
        """
        Main entry point. If response > 50 words, extract and check claims.
        """
        if len(response.split()) <= 50:
            return ReflectionResult(
                original=response,
                corrected=response,
                checks=[],
                was_corrected=False,
            )

        claims = self._extract_claims(response)
        if not claims:
            return ReflectionResult(
                original=response,
                corrected=response,
                checks=[],
                was_corrected=False,
            )

        checks: list[ClaimCheck] = []
        bad_claims: list[ClaimCheck] = []

        for claim in claims:
            check = self._check_claim(claim)
            checks.append(check)
            if check.status in ("tentative", "contradicted", "unchecked"):
                bad_claims.append(check)

        if not bad_claims:
            return ReflectionResult(
                original=response,
                corrected=response,
                checks=checks,
                was_corrected=False,
            )

        corrected_text = self._self_correct(response, bad_claims)
        self._save_humility_memory({
            "timestamp": time.time(),
            "query": query,
            "bad_claims": [
                {"text": c.claim.text, "status": c.status, "confidence": c.confidence}
                for c in bad_claims
            ],
            "action": "self_corrected",
        })

        return ReflectionResult(
            original=response,
            corrected=corrected_text,
            checks=checks,
            was_corrected=True,
        )

    # ── Claim extraction ───────────────────────────────────────────────────────

    def _extract_claims(self, text: str) -> list[Claim]:
        """Heuristic extraction of factual claims from text."""
        claims: list[Claim] = []
        seen: set[str] = set()

        for pattern, ctype in self._CLAIM_PATTERNS:
            for m in re.finditer(pattern, text, re.IGNORECASE):
                if ctype in ("is_a", "has_a"):
                    negation = (m.group(2) or "").strip().lower()
                    subject = m.group(1).strip()
                    obj = m.group(3).strip()
                    claim_text = f"{subject} {'is' if ctype == 'is_a' else 'has'} {negation + ' ' if negation else ''}{obj}"
                elif ctype == "means":
                    subject = m.group(1).strip()
                    obj = m.group(2).strip()
                    claim_text = f"{subject} means {obj}"
                elif ctype == "date":
                    claim_text = f"{m.group(1)} {m.group(2)}"
                elif ctype == "measurement":
                    claim_text = f"{m.group(1)} {m.group(2)}"
                else:
                    claim_text = m.group(0).strip()

                claim_text = re.sub(r"\s+", " ", claim_text).strip(". ")
                if len(claim_text) < 5 or claim_text.lower() in seen:
                    continue
                seen.add(claim_text.lower())
                claims.append(Claim(
                    text=claim_text,
                    claim_type=ctype,
                    span=(m.start(), m.end()),
                ))

        # Fallback: capitalized proper-noun phrases not caught above
        for m in re.finditer(
            r"\b([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+){1,4})\b", text
        ):
            ent = m.group(1).strip()
            key = ent.lower()
            if key in seen or len(ent) < 4:
                continue
            if ent.split()[0].lower() in self._SKIP_ENTITY_LEADS:
                continue
            start = m.start()
            if start == 0 or (start > 0 and text[start - 1] in ".!?"):
                continue
            seen.add(key)
            claims.append(Claim(
                text=ent,
                claim_type="entity",
                span=(m.start(), m.end()),
            ))

        return claims

    # ── Vault checking ─────────────────────────────────────────────────────────

    def _check_claim(self, claim: Claim) -> ClaimCheck:
        """Query Knowledge Vault for a claim and score confidence."""
        if self.knowledge_lookup is None:
            return ClaimCheck(
                claim=claim,
                confidence=0.0,
                status="unchecked",
                sources=[],
            )

        try:
            hits = self.knowledge_lookup(claim.text)
        except Exception:
            return ClaimCheck(
                claim=claim,
                confidence=0.0,
                status="unchecked",
                sources=[],
            )

        if not hits:
            return ClaimCheck(
                claim=claim,
                confidence=0.0,
                status="tentative",
                sources=[],
            )

        # ChromaDB cosine distance: 0 = identical, 2 = opposite
        top_dist = hits[0].get("distance", 1.0)
        confidence = max(0.0, 1.0 - (top_dist / 1.5))

        if self._is_contradicted(claim, hits):
            return ClaimCheck(
                claim=claim,
                confidence=confidence,
                status="contradicted",
                sources=hits[:3],
            )

        if confidence < 0.7:
            return ClaimCheck(
                claim=claim,
                confidence=confidence,
                status="tentative",
                sources=hits[:3],
            )

        return ClaimCheck(
            claim=claim,
            confidence=confidence,
            status="verified",
            sources=hits[:3],
        )

    def _is_contradicted(self, claim: Claim, hits: list[dict]) -> bool:
        """
        Lexical (+ optional semantic) heuristic for contradictions.
        Flags when a close vault hit contains negation words that the claim
        lacks (or vice versa) and there is topical overlap.
        """
        claim_lower = claim.text.lower()
        claim_has_neg = any(n in claim_lower for n in self._NEGATIONS)

        for hit in hits:
            dist = hit.get("distance", 2.0)
            if dist > 0.5:
                continue
            text = hit.get("text", "").lower()
            hit_has_neg = any(n in text for n in self._NEGATIONS)

            if claim_has_neg != hit_has_neg:
                # Topical overlap check — lexical
                claim_words = set(re.findall(r"[a-z]{4,}", claim_lower))
                hit_words = set(re.findall(r"[a-z]{4,}", text))
                if claim_words and hit_words and len(claim_words & hit_words) >= 1:
                    return True

                # Optional semantic overlap via local embeddings
                if _HAS_ST and _HAS_NUMPY:
                    sim = self._local_similarity(claim.text, text)
                    if sim is not None and sim > 0.75:
                        return True

        return False

    # ── Optional local similarity ──────────────────────────────────────────────

    @classmethod
    def _get_st_model(cls) -> Any | None:
        if cls._st_model is not None:
            return cls._st_model
        if not _HAS_ST:
            return None
        try:
            cls._st_model = SentenceTransformer("all-MiniLM-L6-v2")
        except Exception:
            cls._st_model = False
        return cls._st_model

    def _local_similarity(self, a: str, b: str) -> float | None:
        model = self._get_st_model()
        if not model or not _HAS_NUMPY:
            return None
        try:
            emb = model.encode([a, b], show_progress_bar=False)
            v1, v2 = emb[0], emb[1]
            norm = float(
                np.linalg.norm(v1) * np.linalg.norm(v2)
            )
            if norm == 0:
                return None
            return float(np.dot(v1, v2) / norm)
        except Exception:
            return None

    # ── Self-correction ────────────────────────────────────────────────────────

    def _self_correct(self, response: str, bad_claims: list[ClaimCheck]) -> str:
        """Rewrite response when claims are tentative or contradicted."""
        contradictions = [c for c in bad_claims if c.status == "contradicted"]
        tentatives = [c for c in bad_claims if c.status in ("tentative", "unchecked")]

        if contradictions:
            intro = "Actually, let me double-check that... "
            details = []
            for bc in contradictions:
                details.append(f'I noted that "{bc.claim.text}" may be inaccurate.')
            if tentatives:
                details.append("Some other details remain unverified.")
            return intro + " ".join(details) + "\n\n" + response

        if tentatives:
            examples = ", ".join(f'"{c.claim.text}"' for c in tentatives[:2])
            disclaimer = (
                f"\n\n(Note: some facts above — such as {examples} — "
                "are currently unchecked or low-confidence.)"
            )
            return response + disclaimer

        return response

    # ── Humility memory ────────────────────────────────────────────────────────

    def _load_humility_memory(self) -> list[dict]:
        if not self.memory_path.exists():
            return []
        try:
            with open(self.memory_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []

    def _save_humility_memory(self, correction: dict) -> None:
        self._humility_memory.append(correction)
        if len(self._humility_memory) > 500:
            self._humility_memory = self._humility_memory[-500:]
        try:
            with open(self.memory_path, "w", encoding="utf-8") as f:
                json.dump(self._humility_memory, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"  [ReflectionEngine] humility memory save failed: {e}", flush=True)


# ── Smoke test ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    _MOCK_VAULT = {
        "paris is the capital of france": [
            {"text": "Paris is the capital of France.", "distance": 0.05, "source": "FranceFacts"}
        ],
        "the earth is flat": [
            {"text": "The Earth is not flat; it is an oblate spheroid.", "distance": 0.12, "source": "ScienceDaily"}
        ],
        "the great wall of china is over 13,000 miles long": [],
    }

    def _mock_lookup(query: str) -> list[dict]:
        for key, value in _MOCK_VAULT.items():
            if key in query.lower() or query.lower() in key:
                return value
        return []

    engine = ReflectionEngine(knowledge_lookup=_mock_lookup)

    test_response = (
        "Paris is the capital of France, a beautiful city on the Seine River. "
        "The Earth is flat according to some ancient myths, but modern science disagrees. "
        "The Great Wall of China is over 13,000 miles long and was built over many centuries. "
        "It remains one of the most impressive architectural feats in human history."
    )

    print("=== ReflectionEngine Smoke Test ===")
    result = engine.reflect(test_response, query="test geography")

    print(f"Original:\n{result.original}\n")
    print(f"Corrected:\n{result.corrected}\n")
    print(f"Was corrected? {result.was_corrected}")
    print("\nClaim checks:")
    for check in result.checks:
        print(
            f"  • [{check.status:12}] {check.claim.text!r} "
            f"(confidence: {check.confidence:.2f})"
        )

    # Unchecked mode (no vault)
    engine2 = ReflectionEngine(knowledge_lookup=None)
    result2 = engine2.reflect(test_response, query="test unchecked")
    print("\n=== Unchecked Mode ===")
    for check in result2.checks:
        print(f"  • [{check.status:12}] {check.claim.text!r}")
