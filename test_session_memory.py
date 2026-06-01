"""
test_session_memory.py
═══════════════════════════════════════════════════════════════════════════════
Tests for jarvis_session_memory.py — Working Memory & Session Context.
Run with: python test_session_memory.py
═══════════════════════════════════════════════════════════════════════════════
"""

import sys, traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "modules"))

from jarvis_session_memory import SessionContext


# ── 1. Basic recording ──────────────────────────────────────────────────

def test_record_turn():
    ctx = SessionContext()
    ctx.record("What's AAPL at?", "stock_price", entity="AAPL")
    assert ctx.last_intent() == "stock_price"
    assert ctx.last_entity() == "AAPL"


def test_record_without_entity():
    ctx = SessionContext()
    ctx.record("Hello", "greeting")
    assert ctx.last_intent() == "greeting"
    assert ctx.last_entity() is None


# ── 2. Anaphora resolution: pronouns ────────────────────────────────────

def test_resolve_it():
    ctx = SessionContext()
    ctx.record("What's AAPL at?", "stock_price", entity="AAPL")
    resolved = ctx.resolve("it")
    assert resolved == "AAPL", f"Expected 'AAPL', got '{resolved}'"


def test_resolve_that():
    ctx = SessionContext()
    ctx.record("Research Tesla", "stock_research", entity="TSLA")
    resolved = ctx.resolve("that")
    assert resolved == "TSLA", f"Expected 'TSLA', got '{resolved}'"


def test_resolve_them():
    ctx = SessionContext()
    ctx.record("How are my stocks?", "portfolio_advice", entity="portfolio")
    resolved = ctx.resolve("them")
    assert resolved == "portfolio"


def test_resolve_this():
    ctx = SessionContext()
    ctx.record("Draw a whale", "draw", entity="whale")
    resolved = ctx.resolve("this")
    assert resolved == "whale"


def test_resolve_pronoun_no_context():
    ctx = SessionContext()
    resolved = ctx.resolve("it")
    assert resolved == "it", "Should return original when no context"


# ── 3. Anaphora: "How much?" ────────────────────────────────────────────

def test_resolve_how_much():
    ctx = SessionContext()
    ctx.record("What's AAPL at?", "stock_price", entity="AAPL")
    resolved = ctx.resolve("How much?")
    assert "AAPL" in resolved, f"Expected AAPL in '{resolved}'"


def test_resolve_price_question():
    ctx = SessionContext()
    ctx.record("Check NVDA", "stock_price", entity="NVDA")
    resolved = ctx.resolve("what's the price?")
    assert "NVDA" in resolved


# ── 4. Anaphora: "Research it" / "Analyze that" ─────────────────────────

def test_resolve_research_it():
    ctx = SessionContext()
    ctx.record("What's AAPL at?", "stock_price", entity="AAPL")
    resolved = ctx.resolve("Research it")
    assert resolved == "Research AAPL", f"Got '{resolved}'"


def test_resolve_analyze_that():
    ctx = SessionContext()
    ctx.record("How's Tesla?", "stock_price", entity="TSLA")
    resolved = ctx.resolve("Analyze that")
    assert resolved == "Analyze TSLA", f"Got '{resolved}'"


def test_resolve_look_up_them():
    ctx = SessionContext()
    ctx.record("What about MSFT?", "stock_price", entity="MSFT")
    resolved = ctx.resolve("Look up them")
    assert resolved == "Look up MSFT", f"Got '{resolved}'"


def test_resolve_no_match_returns_original():
    ctx = SessionContext()
    ctx.record("What's AAPL at?", "stock_price", entity="AAPL")
    resolved = ctx.resolve("Tell me a joke")
    assert resolved == "Tell me a joke"


# ── 5. Anaphora: "What about?" ──────────────────────────────────────────

def test_resolve_what_about_blank():
    ctx = SessionContext()
    ctx.record("What's AAPL at?", "stock_price", entity="AAPL")
    resolved = ctx.resolve("What about")
    assert "AAPL" in resolved


def test_resolve_what_about_it():
    ctx = SessionContext()
    ctx.record("How's NVDA?", "stock_price", entity="NVDA")
    resolved = ctx.resolve("What about it")
    assert "NVDA" in resolved


# ── 6. Anaphora: "Tell me more" ─────────────────────────────────────────

def test_resolve_tell_me_more():
    ctx = SessionContext()
    ctx.record("Research TSLA", "stock_research", entity="TSLA")
    resolved = ctx.resolve("Tell me more")
    assert resolved == "Research TSLA", f"Got '{resolved}'"


def test_resolve_details():
    ctx = SessionContext()
    ctx.record("What's the market doing?", "market_overview")
    resolved = ctx.resolve("Details")
    assert "market" in resolved.lower()


# ── 7. Topic tracking ───────────────────────────────────────────────────

def test_topic_tracks_intent():
    ctx = SessionContext()
    ctx.record("What's AAPL at?", "stock_price", entity="AAPL")
    assert ctx.last_topic() == "What's AAPL at?"


def test_topic_not_set_for_greeting():
    ctx = SessionContext()
    ctx.record("Hey Jarvis", "greeting")
    assert ctx.last_topic() is None


# ── 8. Decay & clearing ─────────────────────────────────────────────────

def test_max_turns_limit():
    ctx = SessionContext(max_turns=3)
    ctx.record("A", "stock_price", entity="A")
    ctx.record("B", "stock_price", entity="B")
    ctx.record("C", "stock_price", entity="C")
    ctx.record("D", "stock_price", entity="D")
    # After 4 records with max_turns=3, entity should be D
    assert ctx.last_entity() == "D"


def test_clear_session():
    ctx = SessionContext()
    ctx.record("What's AAPL at?", "stock_price", entity="AAPL")
    ctx.clear()
    assert ctx.last_entity() is None
    assert ctx.last_intent() is None


# ── 9. Context string ───────────────────────────────────────────────────

def test_context_string():
    ctx = SessionContext()
    ctx.record("What's AAPL at?", "stock_price", entity="AAPL")
    cs = ctx.get_context_string()
    assert "AAPL" in cs
    assert "stock_price" in cs


def test_context_string_empty():
    ctx = SessionContext()
    assert ctx.get_context_string() == "(empty)"


# ── 10. Serialization ───────────────────────────────────────────────────

def test_to_dict():
    ctx = SessionContext()
    ctx.record("What's AAPL at?", "stock_price", entity="AAPL")
    d = ctx.to_dict()
    assert d["last_entity"] == "AAPL"
    assert d["last_intent"] == "stock_price"
    assert d["turn_count"] == 1


# ── 11. Pending clarification ───────────────────────────────────────────

def test_pending_clarification():
    ctx = SessionContext()
    ctx.set_pending_clarification("Which stock?")
    assert ctx.pending_clarification() == "Which stock?"
    ctx.set_pending_clarification(None)
    assert ctx.pending_clarification() is None


# ── 12. Singleton helpers ───────────────────────────────────────────────

def test_singleton_get_session():
    from jarvis_session_memory import get_session, reset_session
    reset_session()
    s1 = get_session()
    s2 = get_session()
    assert s1 is s2


# ── Runner ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    tests = [
        test_record_turn,
        test_record_without_entity,
        test_resolve_it,
        test_resolve_that,
        test_resolve_them,
        test_resolve_this,
        test_resolve_pronoun_no_context,
        test_resolve_how_much,
        test_resolve_price_question,
        test_resolve_research_it,
        test_resolve_analyze_that,
        test_resolve_look_up_them,
        test_resolve_no_match_returns_original,
        test_resolve_what_about_blank,
        test_resolve_what_about_it,
        test_resolve_tell_me_more,
        test_resolve_details,
        test_topic_tracks_intent,
        test_topic_not_set_for_greeting,
        test_max_turns_limit,
        test_clear_session,
        test_context_string,
        test_context_string_empty,
        test_to_dict,
        test_pending_clarification,
        test_singleton_get_session,
    ]

    passed = 0
    failed = 0
    for t in tests:
        name = t.__name__
        try:
            t()
            print(f"  [PASS] {name}")
            passed += 1
        except Exception as e:
            print(f"  [FAIL] {name}: {e}")
            traceback.print_exc()
            failed += 1

    print(f"\n{'='*60}")
    print(f"Results: {passed} passed, {failed} failed out of {len(tests)}")
    sys.exit(0 if failed == 0 else 1)
