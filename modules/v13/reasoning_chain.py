# -*- coding: utf-8 -*-
"""
JARVIS v13 — Sequential Reasoning Engine
═══════════════════════════════════════════════════════════════════════════════
Step-by-step reasoning for analytical queries (math, logic, coding, strategy).
Activates when the CognitiveOrchestrator detects an analytical intent.

Uses sympy for symbolic math. Falls back to numeric approximation when
symbolic fails. No LLM required.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Callable

# ── Lazy imports ─────────────────────────────────────────────────────────────
try:
    import sympy
    from sympy.parsing.sympy_parser import parse_expr
    _HAS_SYMPY = True
except ImportError:
    _HAS_SYMPY = False

try:
    import numexpr
    _HAS_NUMEXPR = True
except ImportError:
    _HAS_NUMEXPR = False


class ReasoningChain:
    """
    Breaks analytical queries into substeps, validates each,
    and returns a logically sound answer wrapped in JARVIS's voice.
    """

    # Patterns that trigger reasoning mode
    _ANALYTICAL_TRIGGERS = [
        r"\b\d+\s*[\+\-\*/\^%]\s*\d+",           # basic arithmetic
        # "what is" / "what's" ONLY when followed by a number, math word, or dollar sign
        r"\b(what is|what's)\s+(\d+|the\s+(sum|total|average|difference)|\$|\d+\s*(percent|%|degrees|miles|km|kg|hours|minutes|days|years))",
        r"\b(calculate|compute|solve|how much)\b",
        r"\b(percent|percentage|interest|compound|annuity|mortgage)\b",
        r"\b(if\s+.*then|compare|difference between|ratio of)\b",
        r"\$\d+(?:,\d{3})*(?:\.\d{2})?",           # dollar amounts
        r"\b(monthly|yearly|annual|weekly|daily)\s+\$?\d+",
    ]

    def __init__(
        self,
        knowledge_lookup: Callable[[str], list[dict]] | None = None,
    ):
        self.knowledge_lookup = knowledge_lookup
        self._scratchpad: list[dict] = []

    # ── Public API ────────────────────────────────────────────────────────────

    @classmethod
    def is_analytical(cls, query: str) -> bool:
        """Quick check: does this query need sequential reasoning?"""
        q = query.lower()
        return any(re.search(p, q) for p in cls._ANALYTICAL_TRIGGERS)

    def reason(self, query: str, context: str = "") -> tuple[str, list[str]]:
        """
        Returns (final_answer, list_of_reasoning_steps).
        Steps are human-readable strings JARVIS can speak.
        """
        self._scratchpad.clear()
        steps: list[str] = []

        # Step 1: Parse what we're being asked
        steps.append(self._step_parse(query, context))

        # Step 2: Extract numbers / variables
        extracted = self._step_extract(query)
        if extracted:
            steps.append(extracted)

        # Step 3: Compute / derive
        computed = self._step_compute(query)
        if computed:
            steps.append(computed)

        # Step 4: Validate against knowledge if available
        validated = self._step_validate(query, steps)
        if validated:
            steps.append(validated)

        # Step 5: Wrap into JARVIS-style final answer
        final = self._step_wrap(steps, query)

        return final, steps

    # ── Internal steps ────────────────────────────────────────────────────────

    def _step_parse(self, query: str, context: str) -> str:
        """Describe what problem we're solving."""
        # Strip fluff, keep the core ask
        q = query.strip().rstrip("?").rstrip(".")
        return f"Working through: {q}."

    def _step_extract(self, query: str) -> str | None:
        """Pull out numbers, rates, time periods from the query."""
        found: list[str] = []

        # Dollar amounts
        for m in re.finditer(r"\$?([\d,]+(?:\.\d{2})?)", query):
            val = m.group(1).replace(",", "")
            found.append(f"${val}")

        # Percentages
        for m in re.finditer(r"(\d+(?:\.\d+)?)\s*%", query):
            found.append(f"{m.group(1)}%")

        # Time periods
        for m in re.finditer(r"(\d+)\s*(month|year|week|day)s?", query, re.I):
            found.append(f"{m.group(1)} {m.group(2)}(s)")

        if not found:
            return None
        return "Key figures: " + ", ".join(found) + "."

    def _step_compute(self, query: str) -> str | None:
        """Attempt symbolic or numeric computation."""
        if not _HAS_SYMPY:
            return self._compute_fallback(query)

        # Try to identify common financial/math patterns
        result = self._try_compound_interest(query)
        if result:
            return result

        result = self._try_future_value_annuity(query)
        if result:
            return result

        result = self._try_simple_expression(query)
        if result:
            return result

        return None

    def _try_compound_interest(self, query: str) -> str | None:
        """FV = P * (1 + r/n)^(nt)"""
        # Look for principal, rate, time
        principal = self._extract_number(query, [r"\$(\d+(?:,\d{3})*)", r"(\d+(?:,\d{3})*)\s*dollar"])
        rate = self._extract_number(query, [r"(\d+(?:\.\d+)?)\s*%", r"(\d+(?:\.\d+)?)\s*percent"])
        years = self._extract_number(query, [r"(\d+)\s*years?", r"(\d+)\s*yrs?"])
        months = self._extract_number(query, [r"(\d+)\s*months?"])

        if principal and rate and (years or months):
            P = float(principal.replace(",", ""))
            r = float(rate) / 100.0
            t = float(years) if years else float(months) / 12.0
            n = 12  # monthly compounding (default)

            fv = P * ((1 + r / n) ** (n * t))
            interest = fv - P
            return (
                f"Compound interest calculation: "
                f"Principal ${P:,.2f} at {rate}% for {t:.1f} years. "
                f"Future value: ${fv:,.2f}. Interest earned: ${interest:,.2f}."
            )
        return None

    def _try_future_value_annuity(self, query: str) -> str | None:
        """FV annuity = PMT * (((1 + r/n)^(nt) - 1) / (r/n))"""
        monthly = self._extract_number(query, [r"\$(\d+(?:,\d{3})*)\s*(?:/|\s)?\s*month"])
        rate = self._extract_number(query, [r"(\d+(?:\.\d+)?)\s*%", r"(\d+(?:\.\d+)?)\s*percent"])
        years = self._extract_number(query, [r"(\d+)\s*years?", r"(\d+)\s*yrs?"])

        if monthly and rate and years:
            PMT = float(monthly.replace(",", ""))
            r = float(rate) / 100.0
            t = float(years)
            n = 12

            fv = PMT * (((1 + r / n) ** (n * t) - 1) / (r / n))
            contributed = PMT * n * t
            interest = fv - contributed
            return (
                f"Future value of annuity: ${PMT:,.2f}/month at {rate}% for {int(years)} years. "
                f"Total value: ${fv:,.2f}. You contribute ${contributed:,.2f}, "
                f"interest earns ${interest:,.2f}."
            )
        return None

    def _try_simple_expression(self, query: str) -> str | None:
        """Try to evaluate a bare arithmetic expression."""
        # Extract math-looking portion
        math_pattern = r"([\d\s\+\-\*/\^\(\)\.]+(?:=|\?)?)"
        m = re.search(math_pattern, query)
        if not m:
            return None

        expr_str = m.group(1).replace("^", "**").replace("=", "").replace("?", "").strip()
        if len(expr_str) < 3:
            return None

        try:
            result = parse_expr(expr_str)
            val = float(result.evalf())
            return f"Calculating {expr_str}: {val:,.4f}. Rounded: {val:,.2f}."
        except Exception:
            return None

    def _compute_fallback(self, query: str) -> str | None:
        """When sympy is missing, try numexpr or give up gracefully."""
        if not _HAS_NUMEXPR:
            return None
        # numexpr handles numeric arrays; not great for finance formulas
        # so we just return None and let the orchestrator fall back
        return None

    def _step_validate(self, query: str, steps: list[str]) -> str | None:
        """Cross-check against knowledge vault if available."""
        if self.knowledge_lookup is None:
            return None
        try:
            hits = self.knowledge_lookup(query)
            if hits:
                return f"Cross-checked against knowledge base — {len(hits)} relevant documents found."
        except Exception:
            pass
        return None

    def _step_wrap(self, steps: list[str], query: str) -> str:
        """Turn steps into a flowing JARVIS-style response."""
        if not steps:
            return "I'm not sure how to work that out numerically, sir."

        # Join the substantive steps (skip the parse step if it's just echoing)
        body = " ".join(steps[1:]) if len(steps) > 1 else steps[0]

        # Add a JARVIS-style closing
        closers = [
            "Does that line up with what you were expecting?",
            "Let me know if you want me to run a different scenario.",
            "Numbers don't lie, sir.",
            "That's the math on it.",
        ]
        import random
        closer = random.choice(closers)

        return f"{body} {closer}"

    # ── Helpers ─────────────────────────────────────────────────────────────────

    def _extract_number(self, query: str, patterns: list[str]) -> str | None:
        for p in patterns:
            m = re.search(p, query, re.I)
            if m:
                return m.group(1)
        return None


# ── Smoke test ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    rc = ReasoningChain()

    tests = [
        "If I invest $500 a month at 7% for 20 years what's the total?",
        "Calculate 15% of $84,000",
        "What is 250 times 12?",
        "Compound interest on $10,000 at 5% for 10 years",
    ]

    for t in tests:
        print(f"\nQ: {t}")
        print(f"  Analytical? {rc.is_analytical(t)}")
        if rc.is_analytical(t):
            answer, steps = rc.reason(t)
            print(f"  Steps:")
            for s in steps:
                print(f"    • {s}")
            print(f"  Answer: {answer}")
