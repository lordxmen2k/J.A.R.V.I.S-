"""
test_v10_integration.py
═══════════════════════════════════════════════════════════════════════════════
Quick integration test: verify SessionContext integrates cleanly with
jarvis_ghost_chat_v9 imports and basic usage.
═══════════════════════════════════════════════════════════════════════════════
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent / "modules"))


def test_session_imports_from_v9():
    """GhostChat can instantiate SessionContext without error."""
    from jarvis_ghost_chat_v9 import GhostChat
    chat = GhostChat()
    assert hasattr(chat, "_session")
    assert chat._session is not None
    print("  [PASS] GhostChat._session exists")


def test_session_records_and_resolves():
    """Full cycle: record a turn, then resolve anaphora."""
    from jarvis_session_memory import SessionContext
    ctx = SessionContext()

    # Simulate: "What's AAPL at?"
    ctx.record("What's AAPL at?", "stock_price", entity="AAPL")
    assert ctx.last_entity() == "AAPL"

    # Next turn: "Research it"
    resolved = ctx.resolve("Research it")
    assert resolved == "Research AAPL", f"Got: {resolved}"

    # Record the resolved turn
    ctx.record(resolved, "stock_research", entity="AAPL")
    assert ctx.last_intent() == "stock_research"

    # Next turn: "How much?"
    resolved2 = ctx.resolve("How much?")
    assert "AAPL" in resolved2
    print("  [PASS] Full record-resolve cycle works")


def test_session_clear_on_farewell():
    """Farewell clears session context."""
    from jarvis_session_memory import SessionContext
    ctx = SessionContext()
    ctx.record("What's AAPL at?", "stock_price", entity="AAPL")
    assert ctx.last_entity() == "AAPL"
    ctx.clear()
    assert ctx.last_entity() is None
    print("  [PASS] Session clears correctly")


if __name__ == "__main__":
    import traceback
    tests = [
        test_session_imports_from_v9,
        test_session_records_and_resolves,
        test_session_clear_on_farewell,
    ]
    passed = 0
    failed = 0
    for t in tests:
        try:
            t()
            passed += 1
        except Exception as e:
            print(f"  [FAIL] {t.__name__}: {e}")
            traceback.print_exc()
            failed += 1
    print(f"\n{'='*60}")
    print(f"Integration: {passed} passed, {failed} failed")
    sys.exit(0 if failed == 0 else 1)
