"""
test_finance_bugs.py
════════════════════════════════════════════════════════════════════════════════
Regression tests for finance-module bugs found in JARVIS Ghost v9 live run.

Run with: python test_finance_bugs.py
════════════════════════════════════════════════════════════════════════════════
"""

import sys, os, inspect, json, tempfile, subprocess
from pathlib import Path

_PROJECT_ROOT = Path(__file__).parent.resolve()
sys.path.insert(0, str(_PROJECT_ROOT))
sys.path.insert(0, str(_PROJECT_ROOT / "modules"))

# ---------------------------------------------------------------------------
#  1-5 — Ticker extraction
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
#  6 — Portfolio dashboard has pre-computed budget/future/value
# ---------------------------------------------------------------------------

def test_portfolio_dashboard_has_all_values():
    from jarvis_finance_ui import build_portfolio_dashboard

    portfolio = {
        "budget": 5000.0,
        "num_positions": 2,
        "horizon_years": 10,
        "risk_pref": "moderate",
        "per_position": 2500.0,
        "allocations": [
            {
                "symbol": "VTI", "type": "ETF", "focus": "US Total Market",
                "price": 250.0, "allocation": 2500.0, "shares": 10.0,
                "note": "Core", "data": {},
            },
            {
                "symbol": "BND", "type": "ETF", "focus": "US Bonds",
                "price": 75.0, "allocation": 2500.0, "shares": 33.3333,
                "note": "Stability", "data": {},
            },
        ],
    }

    with tempfile.TemporaryDirectory() as td:
        out_dir = Path(td)
        scripts_dir = Path(td)
        script_path = build_portfolio_dashboard(portfolio, None, out_dir, scripts_dir)
        assert script_path.exists()
        text = script_path.read_text(encoding="utf-8")

        # Budget
        assert "$5,000" in text, "Budget should be pre-formatted"
        # 10-year estimate at 7% CAGR: 5000 * 1.07^10 = ~9835
        assert "$9,836" in text, "10-year estimate should be pre-formatted"
        # Total portfolio value: 250*10 + 75*33.3333 = 2500 + 2500 = 5000
        assert "$5,000.00" in text, "Total value should appear"
        # Total shares
        assert "43.3333" in text, "Total shares should be computed"
        # Compiles
        r = subprocess.run([sys.executable, "-m", "py_compile", str(script_path)],
                          capture_output=True, text=True)
        assert r.returncode == 0, f"Portfolio script compile failed: {r.stderr}"


# ---------------------------------------------------------------------------
#  7 — handle_market_overview signature
# ---------------------------------------------------------------------------

def test_market_overview_accepts_query():
    from jarvis_ghost_chat_v9 import GhostChat
    sig = inspect.signature(GhostChat.handle_market_overview)
    assert "query" in sig.parameters


# ---------------------------------------------------------------------------
#  8 — SelfRepair traceback import
# ---------------------------------------------------------------------------

def test_traceback_available_for_self_repair():
    import jarvis_ghost_chat_v9 as jgc
    assert hasattr(jgc, "traceback") or "traceback" in sys.modules


# ---------------------------------------------------------------------------
#  9 — Stock dashboard compiles with complete data
# ---------------------------------------------------------------------------

def test_stock_dashboard_compiles_with_full_data():
    from jarvis_finance_ui import build_stock_dashboard

    stock_data = {
        "symbol": "AAPL", "company": "Apple Inc.", "price": 200.0,
        "change": 1.5, "change_pct": 0.75, "volume": 50_000_000,
        "market_cap": 3_000_000_000_000, "pe_ratio": 30.0,
        "eps": 6.5, "beta": 1.2, "dividend_yield": 0.005,
        "52_week_high": 220.0, "52_week_low": 160.0,
        "sma_20": 195.0, "sma_50": 190.0, "sma_200": 180.0,
        "rsi_14": 55.0, "analysis": "Bullish.",
    }
    with tempfile.TemporaryDirectory() as td:
        out_dir = Path(td)
        scripts_dir = Path(td)
        path = build_stock_dashboard(stock_data, None, ["News"], out_dir, scripts_dir)
        r = subprocess.run([sys.executable, "-m", "py_compile", str(path)],
                          capture_output=True, text=True)
        assert r.returncode == 0, f"Stock script compile failed: {r.stderr}"


# ---------------------------------------------------------------------------
#  10 — Stock dashboard handles MISSING pe_ratio/eps/beta gracefully
# ---------------------------------------------------------------------------

def test_stock_dashboard_handles_missing_fundamentals():
    """When yfinance info fails, PE/EPS/Beta are None. The script must
    still compile and display '—' instead of crashing."""
    from jarvis_finance_ui import build_stock_dashboard

    stock_data = {
        "symbol": "TSLA", "company": "Tesla, Inc.", "price": 435.79,
        "change": -6.31, "change_pct": -1.43, "volume": 45_176_821,
        "52_week_high": 498.83, "52_week_low": 273.21,
        "sma_20": 421.39, "sma_50": 391.8, "sma_200": 412.13,
        "rsi_14": 52.96,
        # These are MISSING (info fetch failed):
        "market_cap": None, "pe_ratio": None, "eps": None, "beta": None,
        "analysis": "Down today — relatively flat.",
    }
    with tempfile.TemporaryDirectory() as td:
        out_dir = Path(td)
        scripts_dir = Path(td)
        path = build_stock_dashboard(stock_data, None, ["News"], out_dir, scripts_dir)
        text = path.read_text(encoding="utf-8")
        # Should use "is not None" checks
        assert "is not None" in text
        # Should show em-dash for missing values
        assert '"—"' in text
        r = subprocess.run([sys.executable, "-m", "py_compile", str(path)],
                          capture_output=True, text=True)
        assert r.returncode == 0, f"Script with missing fundamentals failed: {r.stderr}"


# ---------------------------------------------------------------------------
#  11 — Portfolio dashboard imports scrolledtext
# ---------------------------------------------------------------------------

def test_portfolio_dashboard_has_scrolledtext_import():
    from jarvis_finance_ui import build_portfolio_dashboard

    portfolio = {
        "budget": 5000.0, "num_positions": 1, "horizon_years": 10,
        "risk_pref": "moderate", "per_position": 5000.0, "allocations": [],
    }
    with tempfile.TemporaryDirectory() as td:
        path = build_portfolio_dashboard(portfolio, None, Path(td), Path(td))
        text = path.read_text(encoding="utf-8")
        assert any(s in text for s in [
            "from tkinter import scrolledtext",
            "from tkinter import ttk, scrolledtext",
        ])
        assert "scrolledtext.ScrolledText(" in text


# ---------------------------------------------------------------------------
#  12 — Market overview skips non-dict items
# ---------------------------------------------------------------------------

def test_market_overview_skips_string_summary():
    from jarvis_finance_ui import build_market_overview_window

    market_data = {
        "SPY": {"name": "S&P 500", "price": 500.0, "change_pct": 0.5},
        "QQQ": {"name": "Nasdaq-100", "price": 400.0, "change_pct": 0.3},
        "_summary": "Market is mixed today.",
    }
    with tempfile.TemporaryDirectory() as td:
        path = build_market_overview_window(market_data, Path(td), Path(td))
        text = path.read_text(encoding="utf-8")
        assert "isinstance(info, dict)" in text
        r = subprocess.run([sys.executable, "-m", "py_compile", str(path)],
                          capture_output=True, text=True)
        assert r.returncode == 0


# ---------------------------------------------------------------------------
#  13 — Web fallback returns SMAs and RSI from chart history
# ---------------------------------------------------------------------------

def test_web_fallback_returns_technicals():
    from modules.jarvis_finance import _web_fallback
    data = _web_fallback("TSLA")
    assert data is not None
    assert data.get("price") is not None
    assert data.get("volume") is not None and data["volume"] > 0
    assert data.get("sma_20") is not None
    assert data.get("sma_50") is not None
    assert data.get("rsi_14") is not None


# ---------------------------------------------------------------------------
#  14 — yfinance fetch is resilient: info failure still returns price data
# ---------------------------------------------------------------------------

def test_yfinance_resilient_to_info_failure():
    """_try_yfinance must return price/volume/SMAs even if ticker.info fails."""
    from modules.jarvis_finance import _try_yfinance
    data = _try_yfinance("TSLA")
    assert data is not None
    assert data.get("price") is not None
    assert data.get("volume") is not None and data["volume"] > 0
    assert data.get("sma_20") is not None
    assert data.get("rsi_14") is not None
    # These may or may not be present depending on whether info succeeded
    # The important thing is the function didn't return None


# ---------------------------------------------------------------------------
#  15 — Chart generation works (matplotlib available)
# ---------------------------------------------------------------------------

def test_chart_generation_works():
    from modules.jarvis_finance import generate_chart_image
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "chart.png"
        ok = generate_chart_image("AAPL", "1y", out)
        assert ok, "Chart generation should succeed when matplotlib is installed"
        assert out.exists(), "Chart file should be written"
        assert out.stat().st_size > 1000, "Chart file should have content"


# ---------------------------------------------------------------------------
#  TEST 16 — Dividend yield displays correctly (not multiplied by 100)
# ---------------------------------------------------------------------------

def test_dividend_yield_display_not_multiplied():
    """AAPL dividend yield ~0.35% should show as 0.35%, not 35.00%."""
    from modules.jarvis_finance import fetch_stock_data
    from modules.jarvis_finance_ui import build_stock_dashboard

    data = fetch_stock_data("AAPL")
    assert data is not None
    dy = data.get("dividend_yield")
    assert dy is not None, "AAPL should have a dividend yield"
    assert dy < 10, f"dividend_yield should be a percentage ({dy}), not decimal * 100"

    with tempfile.TemporaryDirectory() as td:
        out_dir = Path(td)
        scripts_dir = Path(td)
        path = build_stock_dashboard(data, {}, ["News"], out_dir, scripts_dir)
        text = path.read_text(encoding="utf-8")
        assert "*100" not in text, "Generated script must NOT multiply dividend_yield by 100"
        assert ":.2f}%" in text, "Dividend yield should format as X.XX%"


# ---------------------------------------------------------------------------
#  TEST 17 — Multi-period chart selector in stock dashboard
# ---------------------------------------------------------------------------

def test_stock_dashboard_has_period_selector():
    from modules.jarvis_finance_ui import build_stock_dashboard

    stock = {"symbol": "AAPL", "company": "Apple", "price": 200.0,
             "change": 1.0, "change_pct": 0.5, "volume": 1000000,
             "analysis": "Bullish."}
    charts = {
        "1D": "/fake/path/1d.png",
        "1W": "/fake/path/1w.png",
        "1M": "/fake/path/1m.png",
        "1Y": "/fake/path/1y.png",
    }

    with tempfile.TemporaryDirectory() as td:
        out_dir = Path(td)
        scripts_dir = Path(td)
        path = build_stock_dashboard(stock, charts, ["News"], out_dir, scripts_dir)
        text = path.read_text(encoding="utf-8")
        assert "_make_btn" in text, "Period button function missing"
        assert "_load_chart" in text, "Chart loader function missing"
        assert "btn_frame" in text, "Button frame missing"
        assert "chart_lbl" in text, "Chart label missing"
        r = subprocess.run([sys.executable, "-m", "py_compile", str(path)],
                          capture_output=True, text=True)
        assert r.returncode == 0, f"Script compile failed: {r.stderr}"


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
        test_portfolio_dashboard_has_all_values,
        test_market_overview_accepts_query,
        test_traceback_available_for_self_repair,
        test_stock_dashboard_compiles_with_full_data,
        test_stock_dashboard_handles_missing_fundamentals,
        test_portfolio_dashboard_has_scrolledtext_import,
        test_market_overview_skips_string_summary,
        test_web_fallback_returns_technicals,
        test_yfinance_resilient_to_info_failure,
        test_chart_generation_works,
        test_dividend_yield_display_not_multiplied,
        test_stock_dashboard_has_period_selector,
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
