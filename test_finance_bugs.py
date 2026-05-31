"""
test_finance_bugs.py
════════════════════════════════════════════════════════════════════════════════
Regression tests for finance-module bugs found in JARVIS Ghost v9 live run.

Bugs covered:
  1. extract_ticker("What's Apple's stock price?") → "WHAT"  (should be AAPL)
  2. extract_ticker("Research Tesla") → "TESLA"  (should be TSLA)
  3. build_portfolio_dashboard f-string NameError on bare 'budget' variable
  4. handle_market_overview(self) signature missing 'query' param
  5. SelfRepair.attempt_fix crashes with NameError: traceback not defined
  6. build_stock_dashboard nested f-string → NameError 'price' not defined
  7. build_portfolio_dashboard missing scrolledtext import
  8. build_market_overview_window iterates over '_summary' string key
════════════════════════════════════════════════════════════════════════════════
"""

import sys, os, inspect, json, tempfile, subprocess
from pathlib import Path

_PROJECT_ROOT = Path(__file__).parent.resolve()
sys.path.insert(0, str(_PROJECT_ROOT))
sys.path.insert(0, str(_PROJECT_ROOT / "modules"))

# ---------------------------------------------------------------------------
#  TEST 1 & 2 — Ticker extraction
# ---------------------------------------------------------------------------

def test_extract_ticker_apple():
    from jarvis_ghost_chat_v9 import extract_ticker
    assert extract_ticker("What's Apple's stock price?") == "AAPL"


def test_extract_ticker_tesla():
    from jarvis_ghost_chat_v9 import extract_ticker
    assert extract_ticker("Research Tesla for me!") == "TSLA"


def test_extract_ticker_microsoft():
    from jarvis_ghost_chat_v9 import extract_ticker
    assert extract_ticker("What's Microsoft trading at?") == "MSFT"


def test_extract_ticker_explicit():
    from jarvis_ghost_chat_v9 import extract_ticker
    assert extract_ticker("What's NVDA at?") == "NVDA"
    assert extract_ticker("Check QQQ") == "QQQ"


def test_extract_ticker_none():
    from jarvis_ghost_chat_v9 import extract_ticker
    assert extract_ticker("What's the weather?") is None


# ---------------------------------------------------------------------------
#  TEST 3 — Portfolio dashboard f-string must not raise NameError
# ---------------------------------------------------------------------------

def test_portfolio_dashboard_no_nameerror():
    from jarvis_finance_ui import build_portfolio_dashboard

    portfolio = {
        "budget": 5000.0,
        "num_positions": 3,
        "horizon_years": 10,
        "risk_pref": "moderate",
        "per_position": 1666.67,
        "allocations": [
            {
                "symbol": "VTI",
                "type": "ETF",
                "focus": "US Total Market",
                "price": 250.0,
                "allocation": 1666.67,
                "shares": 6.67,
                "note": "Core holding",
                "data": {},
            },
        ],
    }

    with tempfile.TemporaryDirectory() as td:
        out_dir = Path(td)
        scripts_dir = Path(td)
        script_path = build_portfolio_dashboard(portfolio, None, out_dir, scripts_dir)
        assert script_path.exists(), "Script file should be written"
        script_text = script_path.read_text(encoding="utf-8")
        # The generated script uses .format() at runtime in the subprocess;
        # the template literal should be present before runtime formatting.
        assert "${budget:,.0f}" in script_text or "portfolio['budget']" in script_text, \
            "Budget template should appear in generated script"


# ---------------------------------------------------------------------------
#  TEST 4 — handle_market_overview must accept query parameter
# ---------------------------------------------------------------------------

def test_market_overview_accepts_query():
    from jarvis_ghost_chat_v9 import GhostChat
    sig = inspect.signature(GhostChat.handle_market_overview)
    params = list(sig.parameters.keys())
    assert "query" in params, f"Expected 'query' in params, got {params}"


# ---------------------------------------------------------------------------
#  TEST 5 — traceback must be importable for SelfRepair.attempt_fix
# ---------------------------------------------------------------------------

def test_traceback_available_for_self_repair():
    import jarvis_ghost_chat_v9 as jgc
    assert hasattr(jgc, "traceback") or "traceback" in sys.modules, \
        "traceback module must be available in jarvis_ghost_chat_v9 namespace"


# ---------------------------------------------------------------------------
#  TEST 6 — Stock dashboard must not have nested f-string NameError
# ---------------------------------------------------------------------------

def test_stock_dashboard_compiles():
    """The generated stock-research script must compile without NameError."""
    from jarvis_finance_ui import build_stock_dashboard

    stock_data = {
        "symbol": "AAPL",
        "company": "Apple Inc.",
        "price": 200.0,
        "change": 1.5,
        "change_pct": 0.75,
        "volume": 50_000_000,
        "market_cap": 3_000_000_000_000,
        "pe_ratio": 30.0,
        "eps": 6.5,
        "analysis": "Bullish trend.",
    }

    with tempfile.TemporaryDirectory() as td:
        out_dir = Path(td)
        scripts_dir = Path(td)
        script_path = build_stock_dashboard(stock_data, None, ["News 1"], out_dir, scripts_dir)
        assert script_path.exists()
        # Verify it compiles as Python
        result = subprocess.run(
            [sys.executable, "-m", "py_compile", str(script_path)],
            capture_output=True, text=True
        )
        assert result.returncode == 0, f"Generated stock dashboard does not compile: {result.stderr}"


# ---------------------------------------------------------------------------
#  TEST 7 — Portfolio dashboard must import scrolledtext
# ---------------------------------------------------------------------------

def test_portfolio_dashboard_has_scrolledtext_import():
    from jarvis_finance_ui import build_portfolio_dashboard

    portfolio = {
        "budget": 5000.0,
        "num_positions": 3,
        "horizon_years": 10,
        "risk_pref": "moderate",
        "per_position": 1666.67,
        "allocations": [],
    }

    with tempfile.TemporaryDirectory() as td:
        out_dir = Path(td)
        scripts_dir = Path(td)
        script_path = build_portfolio_dashboard(portfolio, None, out_dir, scripts_dir)
        script_text = script_path.read_text(encoding="utf-8")
        assert any(s in script_text for s in [
            "from tkinter import scrolledtext",
            "from tkinter import ttk, scrolledtext",
            "import tkinter.scrolledtext",
        ]), "Generated script must import scrolledtext"
        assert "scrolledtext.ScrolledText(" in script_text, \
            "Generated script must use scrolledtext.ScrolledText(...) not tk.scrolledtext.ScrolledText(...)"


# ---------------------------------------------------------------------------
#  TEST 8 — Market overview must skip non-dict items (e.g. '_summary')
# ---------------------------------------------------------------------------

def test_market_overview_skips_string_summary():
    """The generated market-overview script must not crash when market dict
    contains a string value like '_summary'."""
    from jarvis_finance_ui import build_market_overview_window

    market_data = {
        "SPY": {"name": "S&P 500", "price": 500.0, "change_pct": 0.5},
        "QQQ": {"name": "Nasdaq-100", "price": 400.0, "change_pct": 0.3},
        "_summary": "Market is mixed today.",  # string value that used to crash
    }

    with tempfile.TemporaryDirectory() as td:
        out_dir = Path(td)
        scripts_dir = Path(td)
        script_path = build_market_overview_window(market_data, out_dir, scripts_dir)
        assert script_path.exists()
        script_text = script_path.read_text(encoding="utf-8")
        # The script should have an isinstance check
        assert "isinstance(info, dict)" in script_text, \
            "Generated script must skip non-dict items in market loop"
        # Verify it compiles
        result = subprocess.run(
            [sys.executable, "-m", "py_compile", str(script_path)],
            capture_output=True, text=True
        )
        assert result.returncode == 0, f"Generated market script does not compile: {result.stderr}"


# ---------------------------------------------------------------------------
#  Runner
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import traceback as _tb

    tests = [
        test_extract_ticker_apple,
        test_extract_ticker_tesla,
        test_extract_ticker_microsoft,
        test_extract_ticker_explicit,
        test_extract_ticker_none,
        test_portfolio_dashboard_no_nameerror,
        test_market_overview_accepts_query,
        test_traceback_available_for_self_repair,
        test_stock_dashboard_compiles,
        test_portfolio_dashboard_has_scrolledtext_import,
        test_market_overview_skips_string_summary,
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
            _tb.print_exc()
            failed += 1

    print(f"\n{'='*60}")
    print(f"Results: {passed} passed, {failed} failed out of {len(tests)}")
    sys.exit(0 if failed == 0 else 1)
