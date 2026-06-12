#!/usr/bin/env python3
"""
modules/jarvis_options_trading.py
═══════════════════════════════════════════════════════════════════════════════
JARVIS Options Trading Engine — Credit Spread Specialist (Simple Mode)

For: {name} index options via Fidelity
Strategy: Selling credit spreads (like selling insurance — get paid upfront)

The Big Idea (explain like I'm 5):
  • You SELL an options spread = someone pays YOU money today
  • You're betting the market stays ABOVE your short put (bullish)
  • Or stays BELOW your short call (bearish)
  • If you're right, you keep the money. If wrong, you lose the difference.

When to trade:
  🟢 GREEN LIGHT: VIX is high (people are scared, pay more for insurance)
  🔴 RED LIGHT: VIX is low (everyone is calm, insurance is cheap — not worth selling)

═══════════════════════════════════════════════════════════════════════════════
"""
from __future__ import annotations

import json, math, random, subprocess, threading, time
from collections import deque
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

# ── Market Data ──────────────────────────────────────────────────────────────

try:
    import yfinance as yf
    _HAS_YFINANCE = True
except ImportError:
    yf = None
    _HAS_YFINANCE = False


SPX_TICKER = "^GSPC"
VIX_TICKER = "^VIX"

# Shared zen-mode log file (main process writes, dashboard subprocess reads)
ZEN_LOG_DIR = Path(__file__).parent.parent / "outputs" / "zen_logs"
ZEN_LOG_DIR.mkdir(parents=True, exist_ok=True)

def _zen_log_path(name: str, date_str: str | None = None) -> Path:
    """Per-ticker, per-day zen log file."""
    if date_str is None:
        date_str = datetime.now().strftime("%Y%m%d")
    return ZEN_LOG_DIR / f"zen_{name.lower()}_{date_str}.txt"


# Shared file for dashboard subprocess → voice process stock ticker sync
_STOCK_SYNC_FILE = ZEN_LOG_DIR / "dashboard_stocks.json"


@dataclass
class MarketSnapshot:
    timestamp: float
    spx_price: float
    spx_change_pct: float
    vix: float
    vix_regime: str
    iv_rank: int
    trend: str
    nearest_support: float
    nearest_resistance: float
    recommendation: str
    time_to_entry: str


class OptionsEngine:
    """
    Core credit spread strategy engine.
    Speaks plain English. No Greek letters unless asked.
    """

    # ── Config ────────────────────────────────────────────────────────────────
    DTE_TARGET = (30, 45)
    SHORT_DELTA = (0.08, 0.18)
    SPREAD_WIDTH = (5, 25)
    PROFIT_TARGET_PCT = 0.50
    STOP_LOSS_PCT = 2.00
    MIN_VIX_FOR_ENTRY = 18.0
    COOLDOWN_SECONDS = 300

    VIX_LOW = 15.0
    VIX_NORMAL = 20.0
    VIX_ELEVATED = 25.0

    def __init__(self, say_func: Callable | None = None):
        self.say = say_func
        self._history: deque[MarketSnapshot] = deque(maxlen=100)
        self._zen_active = False
        self._monitor_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._last_alert = 0.0
        self._last_alert_msg = ""
        self._alert_counts: dict[str, int] = {}
        self._dashboard_proc: subprocess.Popen | None = None
        self._stock_tickers: dict[str, str] = {}  # name -> yfinance symbol

    # ════════════════════════════════════════════════════════════════════════════
    #  Public API
    # ════════════════════════════════════════════════════════════════════════════

    def activate_zen_mode(self):
        if self._zen_active:
            return "Options zen mode is already active."
        self._zen_active = True
        self._stop_event.clear()
        self._monitor_thread = threading.Thread(target=self._zen_loop, daemon=True)
        self._monitor_thread.start()
        return "Options zen mode activated. I'll watch the market and tell you when it's time to trade."

    def deactivate_zen_mode(self):
        if not self._zen_active:
            return "Options zen mode is not active."
        self._zen_active = False
        self._stop_event.set()
        if self._monitor_thread:
            self._monitor_thread.join(timeout=2.0)
        return "Options zen mode deactivated."

    def get_strategy_brief(self, ticker: str = "{name}") -> str:
        snap = self._fetch_snapshot()
        if snap is None:
            return "I can't reach the market right now. Check your internet."

        lines = [
            f"═══ Here's the deal on {ticker} ═══",
            f"",
            f"SPX is at {snap.spx_price:,.0f}.",
            f"VIX is {snap.vix:.1f} — that's the 'fear meter'.",
            f"",
            f"{self._explain_vix(snap.vix)}",
            f"",
            f"Trend: {snap.trend}.",
            f"Support (floor): {snap.nearest_support:,.0f}",
            f"Resistance (ceiling): {snap.nearest_resistance:,.0f}",
            f"",
            f"When to enter: {snap.time_to_entry}",
            f"",
            f"The Play:",
            f"  1. Sell a credit spread 30-45 days out",
            f"  2. Collect premium upfront (they pay YOU)",
            f"  3. Close at 50% profit or 21 days left",
            f"  4. Max loss = spread width minus what you collected",
            f"",
            f"Fidelity: Search 'SPX' → Options → Select expiration → Build spread",
        ]
        return "\n".join(lines)

    def get_fidelity_steps(self) -> str:
        return (
            "═══ How to Place the Trade in Fidelity ═══\n\n"
            "📱 MOBILE APP (Fidelity Investments):\n"
            "  1. Open app → tap 'Search' → type '{name}'\n"
            "  2. Tap 'Options' tab\n"
            "  3. Pick an expiration date (30-45 days away)\n"
            "  4. Tap 'Spread' at the bottom\n"
            "  5. Choose 'Vertical' (that's a credit spread)\n"
            "  6. Set your strikes:\n"
            "       • SHORT strike: closer to current price\n"
            "       • LONG strike: farther out (this is your insurance)\n"
            "  7. Enter quantity (usually 1 = $100 per point on {name})\n"
            "  8. Review: Max profit = credit. Max loss = width - credit.\n"
            "  9. Submit as LIMIT order at the MID price (between bid and ask)\n"
            "  10. After fill: set a GTC 'buy to close' at 50% of your credit\n\n"
            "💻 DESKTOP (Active Trader Pro):\n"
            "  1. Open ATP → Menu → 'Options' → 'Multi-Leg Option Ticket'\n"
            "  2. Symbol: {name}\n"
            "  3. Strategy: Vertical Spread\n"
            "  4. Same strike logic as mobile\n"
            "  5. ATP shows you the risk graph before you submit\n\n"
            "💡 {name} is special:\n"
            "  • European style — can't be assigned early\n"
            "  • Cash settled — no shares change hands\n"
            "  • Tax: 60% long-term, 40% short-term (Section 1256)\n"
            "  • Each point = $100 per contract\n"
        )

    def get_market_update(self) -> str:
        snap = self._fetch_snapshot()
        if snap is None:
            return "Market data is offline."
        return (
            f"{name} {snap.spx_price:,.0f}, {snap.spx_change_pct:+.1f}%. "
            f"VIX {snap.vix:.1f} — {snap.time_to_entry}"
        )

    def _explain_vix(self, vix: float) -> str:
        if vix >= 25:
            return (
                "🟢 FEAR IS HIGH — this is GOOD for us.\n"
                "People are scared and overpaying for insurance.\n"
                "We sell that insurance and collect fat premiums."
            )
        elif vix >= 18:
            return (
                "🟡 MODERATE FEAR — decent for selling spreads.\n"
                "Premiums are okay. Pick your spots carefully."
            )
        elif vix >= 15:
            return (
                "🟠 TOO CALM — premiums are skinny.\n"
                "Selling spreads here is like running a lemonade stand in winter.\n"
                "Wait for VIX to spike, or switch to buying spreads."
            )
        else:
            return (
                "🔴 EVERYONE IS ASLEEP — DO NOT SELL SPREADS.\n"
                "Premiums are garbage. The risk isn't worth the reward.\n"
                "Wait for a spike, or buy protective puts instead."
            )

    def _time_to_entry(self, vix: float, vix_trend: str) -> str:
        """Estimate when conditions will be right."""
        if vix >= 18:
            return "NOW — conditions are good."
        if vix_trend == "rising":
            return "Soon — VIX is climbing. Check back in a few hours."
        if vix >= 16:
            return "Maybe today — VIX is close to the threshold."
        return "Not today — wait for a market drop or news event to spike VIX."

    # ════════════════════════════════════════════════════════════════════════════
    #  Background Zen Loop
    # ════════════════════════════════════════════════════════════════════════════

    def add_stock_ticker(self, name: str, symbol: str):
        """Register a stock ticker for zen-mode monitoring."""
        self._stock_tickers[name] = symbol

    def remove_stock_ticker(self, name: str):
        """Unregister a stock ticker from zen-mode monitoring."""
        self._stock_tickers.pop(name, None)

    def _zen_loop(self):
        """Monitor ALL tickers every 60 seconds with per-ticker logs."""
        base_tickers = {
            "SPX": "^GSPC",
            "NDX": "^NDX",
            "RUT": "^RUT",
            "VIX": "^VIX",
            "XSP": "^XSP",
        }
        while not self._stop_event.is_set():
            # If dashboard was closed manually, stop zen mode automatically
            if self._dashboard_proc is not None:
                poll = self._dashboard_proc.poll()
                if poll is not None:
                    print("  [OptionsEngine] Dashboard closed — stopping zen mode.", flush=True)
                    self.deactivate_zen_mode()
                    if self.say:
                        self.say("Dashboard closed. Zen mode deactivated.")
                    return
            # Sync searched stocks from dashboard subprocess
            try:
                if _STOCK_SYNC_FILE.exists():
                    with open(_STOCK_SYNC_FILE, "r", encoding="utf-8") as f:
                        synced = json.load(f)
                    if isinstance(synced, dict):
                        for k, v in synced.items():
                            if k not in self._stock_tickers:
                                self._stock_tickers[k] = v
            except Exception:
                pass
            try:
                all_tickers = {**base_tickers, **self._stock_tickers}
                for name, ticker in all_tickers.items():
                    snap = self._fetch_snapshot_for_ticker(name, ticker)
                    if snap:
                        # History is only used for SPX alert logic
                        if name == "SPX":
                            self._history.append(snap)
                        self._maybe_alert_for_ticker(name, snap)
            except Exception as e:
                print(f"  [OptionsEngine] Zen loop error: {e}", flush=True)
            self._stop_event.wait(60.0)

    def _zen_log(self, name: str, entry: str):
            """Write a timestamped entry to the per-ticker, per-day zen log file."""
            try:
                path = _zen_log_path(name)
                path.parent.mkdir(parents=True, exist_ok=True)
                with open(path, "a", encoding="utf-8") as f:
                    f.write(f"[{datetime.now().strftime('%H:%M:%S')}] {entry}\n")
            except Exception:
                pass

    def _maybe_alert_for_ticker(self, name: str, snap: MarketSnapshot):
        now = time.time()

        # Always log the observation (even if we don't speak it)
        obs = (
            f"OBSERVATION — {snap.spx_price:,.0f} | VIX {snap.vix:.1f} | "
            f"Trend: {snap.trend} | Regime: {snap.vix_regime} | "
            f"Support: {snap.nearest_support:,.0f} | Resistance: {snap.nearest_resistance:,.0f}"
        )
        self._zen_log(name, obs)

        # Only speak alerts for SPX (primary index) to avoid TTS spam
        if name != "SPX":
            return

        if now - self._last_alert < self.COOLDOWN_SECONDS:
            return

        msg = None
        alert_type = ""

        if snap.vix >= self.MIN_VIX_FOR_ENTRY and len(self._history) >= 2:
            prev = list(self._history)[-2]
            if prev.vix < self.MIN_VIX_FOR_ENTRY:
                msg = (
                    f"VIX just crossed {self.MIN_VIX_FOR_ENTRY:.0f}. "
                    f"Fear is entering the market. Good time to scout credit spreads. "
                    f"{snap.time_to_entry}"
                )
                alert_type = "VIX CROSSING"

        if snap.vix >= self.MIN_VIX_FOR_ENTRY and msg is None:
            dist_to_support = abs(snap.spx_price - snap.nearest_support) / snap.spx_price * 100
            dist_to_resistance = abs(snap.spx_price - snap.nearest_resistance) / snap.spx_price * 100
            if dist_to_support < 0.5 or dist_to_resistance < 0.5:
                msg = (
                    f"{name} is at {snap.spx_price:,.0f}, near a key level. "
                    f"VIX is {snap.vix:.1f}. This is a high-probability zone. "
                    f"Consider entering a {snap.trend} spread."
                )
                alert_type = "KEY LEVEL"

        if msg and msg != self._last_alert_msg:
            self._last_alert = now
            self._last_alert_msg = msg
            self._zen_log(name, f"ALERT ({alert_type}) — {msg}")
            if self.say:
                self.say(msg)
            else:
                print(f"  [Options Alert] {msg}", flush=True)

    # ════════════════════════════════════════════════════════════════════════════
    #  Market Data Fetching
    # ════════════════════════════════════════════════════════════════════════════

    def _fetch_snapshot(self) -> MarketSnapshot | None:
        """Backward-compatible wrapper for SPX."""
        return self._fetch_snapshot_for_ticker("SPX", "^GSPC")

    def _fetch_hist_live(self, ticker: str, min_rows: int = 5):
        """Fetch the most recent live data. Tries 5m → 1h → 1d fallback."""
        t = yf.Ticker(ticker)
        # Try 5-minute first (updates every 5 min during market hours)
        try:
            hist = t.history(period="1d", interval="5m")
            if len(hist) >= min_rows:
                return hist, "5m"
        except Exception:
            pass
        # Try 1-hour next (updates every hour)
        try:
            hist = t.history(period="5d", interval="1h")
            if len(hist) >= min_rows:
                return hist, "1h"
        except Exception:
            pass
        # Fall back to daily (yesterday's close — stale during hours)
        hist = t.history(period="5d", interval="1d")
        return hist, "1d"

    def _fetch_snapshot_for_ticker(self, name: str, ticker: str) -> MarketSnapshot | None:
        if not _HAS_YFINANCE:
            return None
        try:
            t_hist, t_interval = self._fetch_hist_live(ticker)
            vix_hist, vix_interval = self._fetch_hist_live(VIX_TICKER)

            if t_hist.empty or vix_hist.empty:
                return None

            price = float(t_hist["Close"].iloc[-1])
            prev = float(t_hist["Close"].iloc[-2]) if len(t_hist) > 1 else price
            # For intraday, compute session change (open → current) for trend
            session_open = float(t_hist["Open"].iloc[0])
            session_change = (price - session_open) / session_open * 100
            # Also keep the interval change for display
            change = (price - prev) / prev * 100

            vix_val = float(vix_hist["Close"].iloc[-1])
            vix_prev = float(vix_hist["Close"].iloc[-2]) if len(vix_hist) > 1 else vix_val
            vix_change = vix_val - vix_prev
            vix_trend = "rising" if vix_change > 0.5 else "falling" if vix_change < -0.5 else "flat"

            if vix_val < self.VIX_LOW:
                regime = "low"
            elif vix_val < self.VIX_NORMAL:
                regime = "normal"
            elif vix_val < self.VIX_ELEVATED:
                regime = "elevated"
            else:
                regime = "extreme"

            if name == "VIX":
                if vix_change > 0.3:
                    trend = "bullish"
                elif vix_change < -0.3:
                    trend = "bearish"
                else:
                    trend = "neutral"
            else:
                # Use session change for trend — more meaningful than 5m tick change
                if session_change > 0.2:
                    trend = "bullish"
                elif session_change < -0.2:
                    trend = "bearish"
                else:
                    trend = "neutral"

            # Intraday support/resistance = today's actual range
            recent_low = float(t_hist["Low"].min())
            recent_high = float(t_hist["High"].max())
            sup = self._nearest_level(price, recent_low, "down")
            res = self._nearest_level(price, recent_high, "up")

            if regime in ("elevated", "extreme"):
                if trend == "bullish":
                    rec = "Sell Bull Put Spreads (market going up)"
                elif trend == "bearish":
                    rec = "Sell Bear Call Spreads (market going down)"
                else:
                    rec = "Sell Iron Condors (market going sideways)"
            elif regime == "normal":
                rec = "Be picky. Only trade with the trend."
            else:
                rec = "DO NOT TRADE. Wait for VIX to spike."

            # IV rank from VIX history (always use daily-ish for rank)
            vix_daily = yf.Ticker(VIX_TICKER).history(period="1mo", interval="1d")
            vix_20d = vix_daily["Close"].tail(20) if len(vix_daily) >= 20 else vix_daily["Close"]
            iv_rank = int(min(100, max(0, (vix_val - vix_20d.min()) / (vix_20d.max() - vix_20d.min() + 0.01) * 100)))

            tte = self._time_to_entry(vix_val, vix_trend)

            return MarketSnapshot(
                timestamp=time.time(),
                spx_price=price,
                spx_change_pct=session_change,
                vix=vix_val,
                vix_regime=regime,
                iv_rank=iv_rank,
                trend=trend,
                nearest_support=sup,
                nearest_resistance=res,
                recommendation=rec,
                time_to_entry=tte,
            )
        except Exception as e:
            print(f"  [OptionsEngine] Fetch error: {e}", flush=True)
            return None

    def _nearest_level(self, price: float, bound: float, direction: str) -> float:
        if direction == "down":
            return math.floor(bound / 5) * 5
        return math.ceil(bound / 5) * 5

    def _suggested_width(self, vix: float) -> int:
        if vix >= 30:
            return 25
        elif vix >= 22:
            return 10
        return 5

    def get_status(self) -> dict:
        return {
            "zen_active": self._zen_active,
            "history_count": len(self._history),
            "last_alert": self._last_alert_msg,
            "latest": asdict(self._history[-1]) if self._history else None,
        }


# ═══════════════════════════════════════════════════════════════════════════════
#  Dashboard Window
# ═══════════════════════════════════════════════════════════════════════════════

try:
    from PyQt6.QtWidgets import (
        QDialog, QVBoxLayout, QHBoxLayout, QWidget, QLabel,
        QPushButton, QGridLayout, QFrame, QScrollArea, QCheckBox,
        QProgressBar, QTextEdit, QComboBox, QLineEdit, QTabBar
    )
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtGui import QFont, QColor
    _HAS_QT = True
except ImportError:
    _HAS_QT = False


if _HAS_QT:
    class OptionsDashboard(QDialog):
        """
        Live-updating options trading dashboard — TABBED MODE.
        Explains everything like you're 5. No jargon.
        """

        TICKERS = {
            "SPX": "^GSPC",
            "NDX": "^NDX",
            "RUT": "^RUT",
            "VIX": "^VIX",
            "XSP": "^XSP",
        }

        def __init__(self, engine: OptionsEngine, parent=None):
            from PyQt6.QtWidgets import QTabWidget
            super().__init__(parent)
            self.engine = engine
            self.setWindowTitle("JARVIS — Options Trading Dashboard")
            self.setMinimumSize(900, 1100)
            self.setStyleSheet("""
                QDialog { background: #0a0a1a; }
                QLabel { color: #cccccc; font-family: Consolas; font-size: 13px; }
                QFrame { border: 1px solid #1a1a3a; }
                QTextEdit {
                    background: #0f0f24;
                    color: #cccccc;
                    border: 1px solid #1a1a3a;
                    font-family: Consolas;
                    font-size: 12px;
                }
                QTabWidget::pane { border: 1px solid #1a1a3a; }
                QTabBar::tab {
                    background: #0f0f24;
                    color: #8888aa;
                    padding: 8px 16px;
                    font-family: Consolas;
                    font-size: 13px;
                }
                QTabBar::tab:selected {
                    background: #1a1a3a;
                    color: #00ffcc;
                }
            """)

            self.tabs = QTabWidget()
            self.tab_widgets: dict[str, dict] = {}
            self._stock_tickers: dict[str, str] = {}

            for name in self.TICKERS:
                tab_widget = self._build_tab(name)
                self.tabs.addTab(tab_widget, name)

            # Search bar for adding stock tabs
            search_row = QHBoxLayout()
            search_label = QLabel("🔍 Search Stock:")
            search_label.setStyleSheet("color: #8888aa; font-size: 13px;")
            self.search_box = QLineEdit()
            self.search_box.setPlaceholderText("e.g. AAPL, NVDA, TSLA")
            self.search_box.setStyleSheet("color: #cccccc; background: #0f0f24; border: 1px solid #1a1a3a; padding: 6px; font-family: Consolas;")
            self.search_box.setMaximumWidth(200)
            self.search_box.returnPressed.connect(self._on_search_stock)
            search_btn = QPushButton("Add")
            search_btn.setStyleSheet("background: #1a1a3a; color: #00ffcc; border: 1px solid #1a1a3a; padding: 6px 12px; font-family: Consolas;")
            search_btn.clicked.connect(self._on_search_stock)
            search_row.addWidget(search_label)
            search_row.addWidget(self.search_box)
            search_row.addWidget(search_btn)

            # Market Overview button — opens the classic market dashboard
            market_btn = QPushButton("📊 Market Overview")
            market_btn.setStyleSheet(
                "background: #1a1a3a; color: #ffaa00; border: 1px solid #1a1a3a; "
                "padding: 6px 14px; font-family: Consolas; font-size: 12px;"
            )
            market_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            market_btn.clicked.connect(self._on_market_overview)
            search_row.addWidget(market_btn)

            entry_btn = QPushButton("➕ New Trade")
            entry_btn.setStyleSheet(
                "background: #1a1a3a; color: #00ff88; border: 1px solid #1a1a3a; "
                "padding: 6px 14px; font-family: Consolas; font-size: 12px;"
            )
            entry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            entry_btn.clicked.connect(self._on_trade_entry)
            search_row.addWidget(entry_btn)

            port_btn = QPushButton("📁 Portfolio")
            port_btn.setStyleSheet(
                "background: #1a1a3a; color: #00ccff; border: 1px solid #1a1a3a; "
                "padding: 6px 14px; font-family: Consolas; font-size: 12px;"
            )
            port_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            port_btn.clicked.connect(self._on_trade_portfolio)
            search_row.addWidget(port_btn)

            search_row.addStretch()

            outer = QVBoxLayout()
            outer.addLayout(search_row)
            outer.addWidget(self.tabs)
            self.setLayout(outer)

            self.timer = QTimer(self)
            self.timer.timeout.connect(self._refresh)
            self.timer.start(120000)
            self._last_refresh = 0.0
            self._refresh()

            # Tab close handler — only stock tabs can be closed
            self.tabs.setTabsClosable(True)
            self.tabs.tabCloseRequested.connect(self._on_tab_close_requested)

        def _on_market_overview(self):
            """Open the classic Market Overview window (SPY, QQQ, DIA, VIX)."""
            try:
                from modules.jarvis_finance import fetch_market_overview, format_market_overview
                from modules.jarvis_finance_ui import build_market_overview_window
                from pathlib import Path
                import sys, subprocess

                market = fetch_market_overview()
                if not market:
                    return
                summary = format_market_overview(market)
                market["_summary"] = summary

                out_dir = Path("outputs") / "finance"
                scripts_dir = Path(".jarvis_tools")
                out_dir.mkdir(parents=True, exist_ok=True)
                scripts_dir.mkdir(parents=True, exist_ok=True)

                script_path = build_market_overview_window(market, out_dir, scripts_dir)
                subprocess.Popen([sys.executable, str(script_path)])
            except Exception as e:
                print(f"  [OptionsDashboard] Market Overview error: {e}", flush=True)

        def _on_tab_close_requested(self, index: int):
            name = self.tabs.tabText(index)
            if name in self.TICKERS:
                return  # Fixed tabs cannot be closed
            self.tabs.removeTab(index)
            self._stock_tickers.pop(name, None)
            self.tab_widgets.pop(name, None)
            self.engine.remove_stock_ticker(name)
            self._write_stock_sync()

        def _write_stock_sync(self):
            """Write searched stocks to shared file so voice-process zen loop can monitor them."""
            try:
                with open(_STOCK_SYNC_FILE, "w", encoding="utf-8") as f:
                    json.dump(self._stock_tickers, f)
            except Exception:
                pass

        def _on_search_stock(self):
            ticker = self.search_box.text().strip().upper()
            if not ticker:
                return
            all_tabs = [self.tabs.tabText(i) for i in range(self.tabs.count())]
            if ticker in all_tabs:
                self.tabs.setCurrentIndex(all_tabs.index(ticker))
                self.search_box.clear()
                return
            if not _HAS_YFINANCE:
                self.search_box.setText("yfinance unavailable")
                return
            try:
                df = yf.Ticker(ticker).history(period="5d", interval="1d")
                if df.empty:
                    self.search_box.setText(f"{ticker} — no data")
                    return
            except Exception:
                self.search_box.setText(f"{ticker} — invalid")
                return
            self._stock_tickers[ticker] = ticker
            self.engine.add_stock_ticker(ticker, ticker)
            self._write_stock_sync()
            tab_widget = self._build_tab(ticker, is_stock=True)
            idx = self.tabs.addTab(tab_widget, ticker)
            self.tabs.setCurrentIndex(idx)
            self.search_box.clear()
            self._refresh()

        def _remove_stock_tab(self, ticker: str):
            for i in range(self.tabs.count()):
                if self.tabs.tabText(i) == ticker:
                    self.tabs.removeTab(i)
                    break
            self._stock_tickers.pop(ticker, None)
            self.tab_widgets.pop(ticker, None)
            self.engine.remove_stock_ticker(ticker)

        def _copy_btn(self, text_edit: "QTextEdit") -> "QPushButton":
            """Create a small copy button that copies the text edit's content to clipboard."""
            btn = QPushButton("📋 Copy")
            btn.setStyleSheet(
                "background: #1a1a3a; color: #00ffcc; border: 1px solid #1a1a3a; "
                "padding: 2px 8px; font-size: 11px; font-family: Consolas;"
            )
            btn.setCursor(Qt.CursorShape.PointingHandCursor)

            def _on_click():
                text = text_edit.toPlainText()
                from PyQt6.QtWidgets import QApplication
                QApplication.clipboard().setText(text)
                btn.setText("✓ Copied")
                # Reset text after 1.5 seconds
                from PyQt6.QtCore import QTimer
                QTimer.singleShot(1500, lambda: btn.setText("📋 Copy"))

            btn.clicked.connect(_on_click)
            return btn

        def _title_row(self, title_text: str, text_edit: "QTextEdit") -> "QHBoxLayout":
            """Return a horizontal layout with title on left, copy button on right."""
            row = QHBoxLayout()
            title = QLabel(title_text)
            title.setStyleSheet("color: #00ffcc; font-weight: bold; font-size: 15px;")
            row.addWidget(title, alignment=Qt.AlignmentFlag.AlignLeft)
            row.addStretch()
            row.addWidget(self._copy_btn(text_edit), alignment=Qt.AlignmentFlag.AlignRight)
            return row

        def _build_tab(self, name: str, is_stock: bool = False) -> QWidget:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            inner = QWidget()
            main = QVBoxLayout(inner)
            main.setSpacing(14)
            main.setContentsMargins(20, 20, 20, 20)

            hdr = QLabel(f"📊  {name} OPTIONS DASHBOARD")
            hdr.setStyleSheet("color: #00ffcc; font-size: 22px; font-weight: bold;")
            main.addWidget(hdr)

            header_row = QHBoxLayout()
            sub = QLabel(f"Options Analysis for {name}")
            sub.setStyleSheet("color: #8888aa; font-size: 13px;")
            header_row.addWidget(sub, alignment=Qt.AlignmentFlag.AlignLeft)
            lbl_market_status = QLabel("Markets: —")
            lbl_market_status.setStyleSheet("color: #ffaa00; font-size: 13px; font-weight: bold;")
            header_row.addWidget(lbl_market_status, alignment=Qt.AlignmentFlag.AlignRight)
            main.addLayout(header_row)

            if is_stock:
                company_frame = self._section()
                cgrid = QVBoxLayout()
                lbl_company = QTextEdit()
                lbl_company.setReadOnly(True)
                lbl_company.setMaximumHeight(120)
                lbl_company.setText(self._company_info(name))
                cgrid.addWidget(lbl_company)
                company_frame.setLayout(cgrid)
                main.addWidget(company_frame)

            light_frame = self._section()
            lgrid = QGridLayout()
            lbl_light = QLabel("🔴 RED LIGHT")
            lbl_light.setStyleSheet("color: #ff4444; font-size: 32px; font-weight: bold;")
            lgrid.addWidget(lbl_light, 0, 0, 2, 1)
            lbl_why = QLabel("Don't trade right now.")
            lbl_why.setStyleSheet("color: #cccccc; font-size: 14px;")
            lbl_why.setWordWrap(True)
            lgrid.addWidget(lbl_why, 0, 1, 1, 2)
            lbl_when = QLabel("When to trade: —")
            lbl_when.setStyleSheet("color: #ffaa00; font-size: 14px; font-weight: bold;")
            lbl_when.setWordWrap(True)
            lgrid.addWidget(lbl_when, 1, 1, 1, 2)
            light_frame.setLayout(lgrid)
            main.addWidget(light_frame)

            market_frame = self._section()
            mgrid = QGridLayout()
            mgrid.setSpacing(10)

            lbl_price = self._big_label("Price: —")
            mgrid.addWidget(self._small_label("Market Price:"), 0, 0)
            mgrid.addWidget(lbl_price, 0, 1)

            lbl_vix = self._big_label("VIX: —")
            mgrid.addWidget(self._small_label("Fear Meter:"), 1, 0)
            mgrid.addWidget(lbl_vix, 1, 1)

            lbl_trend = self._big_label("Trend: —")
            mgrid.addWidget(self._small_label("Direction:"), 2, 0)
            mgrid.addWidget(lbl_trend, 2, 1)

            lbl_support = self._big_label("Floor: —")
            mgrid.addWidget(self._small_label("Support (don't break below):"), 0, 2)
            mgrid.addWidget(lbl_support, 0, 3)

            lbl_resistance = self._big_label("Ceiling: —")
            mgrid.addWidget(self._small_label("Resistance (don't break above):"), 1, 2)
            mgrid.addWidget(lbl_resistance, 1, 3)

            lbl_ivrank = self._big_label("IV: —")
            mgrid.addWidget(self._small_label("Insurance Price Level:"), 2, 2)
            mgrid.addWidget(lbl_ivrank, 2, 3)

            market_frame.setLayout(mgrid)
            main.addWidget(market_frame)

            # ═══ INTELLIGENT TRADER ═══
            intel_frame = self._section()
            igrid = QVBoxLayout()
            lbl_intel = QTextEdit()
            lbl_intel.setReadOnly(True)
            lbl_intel.setMaximumHeight(300)
            lbl_intel.setText("Analyzing market patterns across all indices...")
            igrid.addLayout(self._title_row("🧠  Intelligent Trader — Top Picks for Today", lbl_intel))
            igrid.addWidget(lbl_intel)
            intel_frame.setLayout(igrid)
            main.addWidget(intel_frame)

            # ═══ ZEN MODE LOG ═══
            zen_frame = self._section()
            zgrid = QVBoxLayout()
            lbl_zen = QTextEdit()
            lbl_zen.setReadOnly(True)
            lbl_zen.setMaximumHeight(250)
            lbl_zen.setText("Zen mode not active yet. Say 'options zen mode' to start monitoring.")
            zgrid.addLayout(self._title_row("📜  Zen Mode Log — What JARVIS Observed", lbl_zen))
            zgrid.addWidget(lbl_zen)
            zen_frame.setLayout(zgrid)
            main.addWidget(zen_frame)

            chart_frame = self._section()
            cgrid = QVBoxLayout()
            lbl_chart = QTextEdit()
            lbl_chart.setReadOnly(True)
            lbl_chart.setMaximumHeight(400)
            lbl_chart.setText("Waiting for market data...")
            cgrid.addLayout(self._title_row("📈  What the Chart Should Look Like", lbl_chart))
            cgrid.addWidget(lbl_chart)
            chart_frame.setLayout(cgrid)
            main.addWidget(chart_frame)

            play_frame = self._section()
            pgrid = QVBoxLayout()
            lbl_play = QTextEdit()
            lbl_play.setReadOnly(True)
            lbl_play.setMaximumHeight(450)
            lbl_play.setText("Waiting for market data...")
            pgrid.addLayout(self._title_row("🎯  The Trade Setup", lbl_play))
            pgrid.addWidget(lbl_play)
            play_frame.setLayout(pgrid)
            main.addWidget(play_frame)

            straight_frame = self._section()
            sgrid = QVBoxLayout()
            lbl_straight = QTextEdit()
            lbl_straight.setReadOnly(True)
            lbl_straight.setMaximumHeight(350)
            lbl_straight.setText("Waiting for market data...")
            sgrid.addLayout(self._title_row("📈  Straight Call and Put Strategies", lbl_straight))
            sgrid.addWidget(lbl_straight)
            straight_frame.setLayout(sgrid)
            main.addWidget(straight_frame)

            fidelity_frame = self._section()
            fgrid = QVBoxLayout()
            lbl_fidelity = QTextEdit()
            lbl_fidelity.setReadOnly(True)
            lbl_fidelity.setMaximumHeight(350)
            lbl_fidelity.setText(self._fidelity_text(name, is_stock))
            fgrid.addLayout(self._title_row("📱  How to Place the Trade in Fidelity", lbl_fidelity))
            fgrid.addWidget(lbl_fidelity)
            fidelity_frame.setLayout(fgrid)
            main.addWidget(fidelity_frame)

            if is_stock:
                risk_text = (
                    f"⚠️  REMEMBER: You can lose money. Never risk more than 2% of your account on one trade.\n"
                    f"   {name} options = 100 shares per contract. A $5 spread = $500 max risk per contract."
                )
            else:
                risk_text = (
                    f"⚠️  REMEMBER: You can lose money. Never risk more than 2% of your account on one trade.\n"
                    f"   {name} options are $100 per point. A 25-point spread = $2,500 max risk per contract."
                )
            risk = QLabel(risk_text)
            risk.setStyleSheet("color: #ff4444; font-size: 12px; padding: 8px;")
            risk.setWordWrap(True)
            main.addWidget(risk)

            lbl_updated = QLabel("Last updated: —")
            lbl_updated.setStyleSheet("color: #555577; font-size: 11px;")
            main.addWidget(lbl_updated)

            footer = QLabel("Auto-refreshes every 2 minutes  •  Say 'options zen mode' for voice alerts")
            footer.setStyleSheet("color: #555577; font-size: 11px;")
            main.addWidget(footer)

            scroll.setWidget(inner)
            container = QVBoxLayout()
            container.addWidget(scroll)
            tab = QWidget()
            tab.setLayout(container)

            self.tab_widgets[name] = {
                "lbl_light": lbl_light,
                "lbl_why": lbl_why,
                "lbl_when": lbl_when,
                "lbl_price": lbl_price,
                "lbl_vix": lbl_vix,
                "lbl_trend": lbl_trend,
                "lbl_support": lbl_support,
                "lbl_resistance": lbl_resistance,
                "lbl_ivrank": lbl_ivrank,
                "lbl_chart": lbl_chart,
                "lbl_play": lbl_play,
                "lbl_straight": lbl_straight,
                "lbl_fidelity": lbl_fidelity,
                "lbl_updated": lbl_updated,
                "lbl_market_status": lbl_market_status,
                "lbl_intel": lbl_intel,
                "lbl_zen": lbl_zen,
                "is_stock": is_stock,
            }
            return tab

        def _section(self) -> QFrame:
            f = QFrame()
            f.setStyleSheet("QFrame { background: #0f0f24; border: 1px solid #1a1a3a; border-radius: 8px; padding: 12px; }")
            return f

        def _small_label(self, text: str) -> QLabel:
            lbl = QLabel(text)
            lbl.setStyleSheet("color: #8888aa; font-size: 12px;")
            return lbl

        def _big_label(self, text: str) -> QLabel:
            lbl = QLabel(text)
            lbl.setStyleSheet("color: #ffffff; font-size: 16px; font-weight: bold;")
            return lbl

        def _company_info(self, ticker: str) -> str:
            if not _HAS_YFINANCE:
                return "Company data unavailable."
            try:
                t = yf.Ticker(ticker)
                info = t.info
                name = info.get("shortName", ticker)
                sector = info.get("sector", "Unknown")
                mkt_cap = info.get("marketCap", 0)
                pe = info.get("trailingPE", 0)
                div_yield = info.get("dividendYield", 0) or 0
                div_yield = div_yield * 100
                low52 = info.get("fiftyTwoWeekLow", 0)
                high52 = info.get("fiftyTwoWeekHigh", 0)
                if mkt_cap >= 1e12:
                    cap_str = f"${mkt_cap/1e12:.1f}T"
                elif mkt_cap >= 1e9:
                    cap_str = f"${mkt_cap/1e9:.1f}B"
                else:
                    cap_str = f"${mkt_cap/1e6:.1f}M"
                lines = [
                    f"🏢  {name} ({ticker})  •  {sector}  •  Market Cap: {cap_str}",
                    f"📊  52-Week: ${low52:,.2f} - ${high52:,.2f}" + (f"  •  P/E: {pe:.1f}" if pe else ""),
                ]
                if div_yield > 0:
                    lines.append(f"💰  Dividend: {div_yield:.2f}%  •  ⚠️  Early assignment risk on short calls near ex-div")
                else:
                    lines.append("💰  No dividend  •  Lower assignment risk")
                lines.append("")
                lines.append("⚠️  AMERICAN-STYLE OPTIONS: You or buyer can exercise early.")
                lines.append("    Short put assigned = you BUY 100 shares per contract.")
                lines.append("    Short call assigned = you SELL 100 shares per contract.")
                return "\n".join(lines)
            except Exception:
                return f"Company info for {ticker} unavailable."

        def _fidelity_text(self, symbol: str, is_stock: bool = False) -> str:
            if is_stock:
                return (
                    f"═══ MOBILE APP (easiest) ═══\n\n"
                    f"1. Open Fidelity app → tap Search → type '{symbol}'\n"
                    f"2. Tap the 'Options' tab\n"
                    f"3. Pick an expiration date (30-45 days from now)\n"
                    f"4. Tap 'Spread' at the bottom\n"
                    f"5. Choose 'Vertical'\n"
                    f"6. Set two prices (strikes):\n"
                    f"     SHORT = closer to current {symbol} price\n"
                    f"     LONG = farther away (your safety net)\n"
                    f"7. Enter quantity (1 contract = 100 shares)\n"
                    f"8. Review the numbers:\n"
                    f"     Max Profit = credit received\n"
                    f"     Max Loss = (width × 100) - credit\n"
                    f"9. Submit as LIMIT order at the middle price\n"
                    f"10. After it fills: set a 'buy to close' order at 50% profit\n\n"
                    f"═══ DESKTOP (Active Trader Pro) ═══\n\n"
                    f"1. Menu → Options → Multi-Leg Option Ticket\n"
                    f"2. Symbol: {symbol}\n"
                    f"3. Strategy: Vertical Spread\n"
                    f"4. Same strike logic as mobile\n"
                    f"5. ATP shows a risk graph — green = profit zone, red = loss zone\n"
                    f"6. Submit and monitor\n\n"
                    f"═══ {symbol} STOCK OPTIONS — IMPORTANT ═══\n\n"
                    f"• American style — CAN be exercised early (especially before ex-dividend)\n"
                    f"• Physical delivery — if assigned, you buy/sell 100 shares per contract\n"
                    f"• Each contract = 100 shares. {symbol} at $200 = $20,000 notional\n"
                    f"• Tax: short-term gains unless held >1 year (NOT Section 1256)\n"
                    f"• Close short options before expiration to avoid assignment\n\n"
                    f"⚠️  ASSIGNMENT RISK:\n"
                    f"If short put and {symbol} drops below strike at expiry → you BUY 100 shares.\n"
                    f"If short call and {symbol} rises above strike at expiry → you SELL 100 shares."
                )
            return (
                f"═══ MOBILE APP (easiest) ═══\n\n"
                f"1. Open Fidelity app → tap Search → type '{symbol}'\n"
                f"2. Tap the 'Options' tab\n"
                f"3. Pick an expiration date (30-45 days from now)\n"
                f"4. Tap 'Spread' at the bottom\n"
                f"5. Choose 'Vertical'\n"
                f"6. Set two prices (strikes):\n"
                f"     SHORT = closer to current {symbol} price\n"
                f"     LONG = farther away (your safety net)\n"
                f"7. Enter quantity (1 contract = $100 per point)\n"
                f"8. Review the numbers:\n"
                f"     Max Profit = money they pay you NOW\n"
                f"     Max Loss = (width between strikes × $100) - profit\n"
                f"9. Submit as LIMIT order at the middle price\n"
                f"10. After it fills: set a 'buy to close' order at 50% of your profit\n\n"
                f"═══ DESKTOP (Active Trader Pro) ═══\n\n"
                f"1. Menu → Options → Multi-Leg Option Ticket\n"
                f"2. Symbol: {symbol}\n"
                f"3. Strategy: Vertical Spread\n"
                f"4. Same strike logic as mobile\n"
                f"5. ATP shows a risk graph — green = profit zone, red = loss zone\n"
                f"6. Submit and monitor\n\n"
                f"═══ {symbol} SPECIAL RULES ═══\n\n"
                f"• European style — nobody can force you out early\n"
                f"• Cash settled — no shares, just money moves\n"
                f"• Tax: 60% long-term, 40% short-term (Section 1256)\n"
                f"• Each point = $100 per contract"
            )

        def _refresh(self):
            self._last_refresh = time.time()
            all_tickers = dict(self.TICKERS)
            all_tickers.update(self._stock_tickers)
            for name, ticker in all_tickers.items():
                data = self._fetch_for_ticker(name, ticker)
                if data is None:
                    self._set_no_data(name)
                    continue
                self._update_tab(name, data)

        def _fetch_for_ticker(self, name: str, ticker: str):
            if not _HAS_YFINANCE:
                return None
            try:
                t_hist, t_interval = self.engine._fetch_hist_live(ticker)
                vix_hist, vix_interval = self.engine._fetch_hist_live("^VIX")

                if t_hist.empty or vix_hist.empty:
                    return None

                price = float(t_hist["Close"].iloc[-1])
                prev = float(t_hist["Close"].iloc[-2]) if len(t_hist) > 1 else price
                # Session change for trend (open → current)
                session_open = float(t_hist["Open"].iloc[0])
                session_change = (price - session_open) / session_open * 100
                # Raw tick change for display
                change = (price - prev) / prev * 100

                vix_val = float(vix_hist["Close"].iloc[-1])
                vix_prev = float(vix_hist["Close"].iloc[-2]) if len(vix_hist) > 1 else vix_val
                vix_change = vix_val - vix_prev

                if vix_val < 15.0:
                    regime = "low"
                elif vix_val < 20.0:
                    regime = "normal"
                elif vix_val < 25.0:
                    regime = "elevated"
                else:
                    regime = "extreme"

                if name == "VIX":
                    if vix_change > 0.3:
                        trend = "bullish"
                    elif vix_change < -0.3:
                        trend = "bearish"
                    else:
                        trend = "neutral"
                else:
                    # Use session change for trend — more meaningful than 5m tick
                    if session_change > 0.2:
                        trend = "bullish"
                    elif session_change < -0.2:
                        trend = "bearish"
                    else:
                        trend = "neutral"

                # Intraday support/resistance = today's actual range
                recent_low = float(t_hist["Low"].min())
                recent_high = float(t_hist["High"].max())
                support = math.floor(recent_low / 5) * 5
                resistance = math.ceil(recent_high / 5) * 5

                # IV rank from daily VIX history for consistency
                vix_daily = yf.Ticker("^VIX").history(period="1mo", interval="1d")
                vix_20d = vix_daily["Close"].tail(20) if len(vix_daily) >= 20 else vix_daily["Close"]
                iv_rank = int(min(100, max(0, (vix_val - vix_20d.min()) / (vix_20d.max() - vix_20d.min() + 0.01) * 100)))

                if vix_val >= 18.0:
                    tte = "NOW — conditions are good."
                elif vix_change > 0.5:
                    tte = "Soon — VIX is climbing. Check back in a few hours."
                elif vix_val >= 16.0:
                    tte = "Maybe today — VIX is close to the threshold."
                else:
                    tte = "Not today — wait for a market drop or news event to spike VIX."

                return {
                    "price": price,
                    "change_pct": session_change,
                    "vix": vix_val,
                    "trend": trend,
                    "support": support,
                    "resistance": resistance,
                    "iv_rank": iv_rank,
                    "time_to_entry": tte,
                    "regime": regime,
                }
            except Exception as e:
                print(f"  [OptionsDashboard] Fetch error for {ticker}: {e}", flush=True)
                return None

        def _market_status(self) -> str:
            from datetime import datetime, time as dt_time
            import pytz
            try:
                et = pytz.timezone("US/Eastern")
                now = datetime.now(et)
                weekday = now.weekday()
                t = now.time()
                open_t = dt_time(9, 30)
                close_t = dt_time(16, 0)
                if weekday >= 5:
                    return "Markets: CLOSED  •  Weekends: Closed  •  Hours: 9:30–4:00 ET"
                if open_t <= t <= close_t:
                    return "Markets: OPEN  •  Hours: 9:30–4:00 ET"
                return "Markets: CLOSED  •  Hours: 9:30–4:00 ET"
            except Exception:
                return "Markets: 9:30–4:00 ET"

        def _set_no_data(self, name: str):
            w = self.tab_widgets[name]
            w["lbl_light"].setText("⚪ CHECKING...")
            w["lbl_light"].setStyleSheet("color: #888888; font-size: 32px; font-weight: bold;")
            w["lbl_why"].setText("Waiting for market data...")
            w["lbl_when"].setText("When to enter: —")
            w["lbl_market_status"].setText(self._market_status())

        def _update_tab(self, name: str, data: dict):
            w = self.tab_widgets[name]
            price = data["price"]
            vix = data["vix"]
            trend = data["trend"]
            support = data["support"]
            resistance = data["resistance"]
            width = self.engine._suggested_width(vix)

            if vix >= 25:
                w["lbl_light"].setText("🟢 GREEN LIGHT")
                w["lbl_light"].setStyleSheet("color: #00ff88; font-size: 32px; font-weight: bold;")
                w["lbl_why"].setText(
                    "People are SCARED. They're overpaying for insurance.\n"
                    "We sell that insurance and collect big premiums.\n"
                    "This is our payday."
                )
            elif vix >= 18:
                w["lbl_light"].setText("🟡 YELLOW LIGHT")
                w["lbl_light"].setStyleSheet("color: #ffaa00; font-size: 32px; font-weight: bold;")
                w["lbl_why"].setText(
                    "Some fear in the market. Premiums are decent.\n"
                    "Be picky. Only trade if the setup is clean."
                )
            else:
                w["lbl_light"].setText("🔴 RED LIGHT")
                w["lbl_light"].setStyleSheet("color: #ff4444; font-size: 32px; font-weight: bold;")
                w["lbl_why"].setText(
                    "Everyone is too calm. Insurance is cheap.\n"
                    "Selling spreads now is like selling umbrellas in the desert.\n"
                    "Wait for a storm (market drop) to spike VIX."
                )

            w["lbl_when"].setText(f"When to enter: {data['time_to_entry']}")
            w["lbl_updated"].setText(f"Last updated: {datetime.now().strftime('%H:%M:%S')}")
            w["lbl_market_status"].setText(self._market_status())

            w["lbl_price"].setText(f"{price:,.0f} ({data['change_pct']:+.2f}%)")
            w["lbl_price"].setStyleSheet(
                "color: #00ff88; font-size: 16px; font-weight: bold;"
                if data["change_pct"] >= 0 else "color: #ff4444; font-size: 16px; font-weight: bold;"
            )
            w["lbl_vix"].setText(f"{vix:.1f}")
            w["lbl_trend"].setText(trend.upper())
            w["lbl_trend"].setStyleSheet(
                "color: #00ff88; font-size: 16px; font-weight: bold;"
                if trend == "bullish"
                else "color: #ff4444; font-size: 16px; font-weight: bold;"
                if trend == "bearish"
                else "color: #ffaa00; font-size: 16px; font-weight: bold;"
            )
            w["lbl_support"].setText(f"{support:,.0f}")
            w["lbl_resistance"].setText(f"{resistance:,.0f}")
            w["lbl_ivrank"].setText(f"{data['iv_rank']}%")

            ticker = self.TICKERS.get(name) or self._stock_tickers.get(name, "^GSPC")
            intel_text = self._intelligent_trader_text(name, ticker, price, support, resistance, vix, width, data)
            w["lbl_intel"].setText(intel_text)
            w["lbl_chart"].setText(self._all_chart_texts(name, price, support, resistance, vix, width))
            w["lbl_play"].setText(self._all_trade_setups(name, price, support, resistance, vix, width))
            w["lbl_straight"].setText(self._all_straight_strategies(name, price, vix, width))
            w["lbl_zen"].setText(self._read_zen_log(name))

        def _read_zen_log(self, name: str) -> str:
            """Read today's per-ticker zen-mode log file. Previous days are ignored."""
            try:
                path = _zen_log_path(name)
                today = datetime.now().strftime("%B %d, %Y")
                if not path.exists():
                    # Zen may be active but first observation hasn't been written yet
                    if self.engine and self.engine._zen_active:
                        return (
                            f"📜  ZEN MODE LOG — {name}  —  {today}\n"
                            f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                            f"Zen mode is active — first observation will appear within 60 seconds.\n"
                        )
                    return (
                        f"📜  ZEN MODE LOG — {name}  —  {today}\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                        f"Zen mode not active. Say 'options zen mode' to start monitoring.\n"
                    )
                with open(path, "r", encoding="utf-8") as f:
                    lines = f.readlines()
                if not lines:
                    return (
                        f"📜  ZEN MODE LOG — {name}  —  {today}  —  No entries yet\n"
                        f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                        f"Zen mode active — waiting for first observation...\n"
                    )
                recent = lines[-30:]
                return (
                    f"📜  ZEN MODE LOG — {name}  —  {today}  —  Last {len(recent)} entry(ies)\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    + "".join(recent)
                )
            except Exception:
                return "Zen log unavailable."

        def _intelligent_trader_text(self, name, ticker, price, support, resistance, vix, width, data) -> str:
            """Pattern recognition engine — 3-tier confidence scoring."""
            if not _HAS_YFINANCE:
                return "Market data unavailable."

            try:
                df = yf.Ticker(ticker).history(period="5d", interval="1h")
                if df.empty or len(df) < 20:
                    return "Collecting pattern data... check back in a few minutes."
            except Exception:
                return "Pattern analysis temporarily unavailable."

            closes = df["Close"].values
            highs = df["High"].values
            lows = df["Low"].values
            opens = df["Open"].values
            volumes = df["Volume"].values

            # ── Technical Indicators ──
            def sma(period):
                return sum(closes[-period:]) / period

            sma5 = sma(5)
            sma10 = sma(10)
            sma20 = sma(20)
            sma50 = sma(min(50, len(closes)))

            # RSI
            deltas = [closes[i] - closes[i-1] for i in range(1, len(closes))]
            gains = [d if d > 0 else 0 for d in deltas[-14:]]
            losses = [-d if d < 0 else 0 for d in deltas[-14:]]
            avg_gain = sum(gains) / len(gains) if gains else 0
            avg_loss = sum(losses) / len(losses) if losses else 0
            rsi = 100 - (100 / (1 + avg_gain / (avg_loss + 1e-9)))

            # MACD
            ema12 = sum(closes[-12:]) / 12
            ema26 = sum(closes[-26:]) / 26 if len(closes) >= 26 else ema12
            macd = ema12 - ema26

            # Bollinger Bands
            bb_window = min(20, len(closes))
            bb_mean = sum(closes[-bb_window:]) / bb_window
            bb_std = (sum((c - bb_mean) ** 2 for c in closes[-bb_window:]) / bb_window) ** 0.5
            bb_upper = bb_mean + 2 * bb_std
            bb_lower = bb_mean - 2 * bb_std
            bb_pct = (price - bb_lower) / (bb_upper - bb_lower + 1e-9)

            # ADX (simplified)
            trs = [max(highs[-i] - lows[-i], abs(highs[-i] - closes[-i-1]), abs(lows[-i] - closes[-i-1])) for i in range(1, min(15, len(closes)))]
            atr = sum(trs) / len(trs) if trs else 0
            adx = min(100, (atr / (price + 1e-9)) * 1000)

            # Volume trend
            vol_now = volumes[-1]
            vol_avg = sum(volumes[-10:]) / 10
            vol_ratio = vol_now / (vol_avg + 1e-9)

            # ── Candlestick Patterns ──
            o, h, l, c = opens[-1], highs[-1], lows[-1], closes[-1]
            prev_c = closes[-2]
            body = abs(c - o)
            upper_shadow = h - max(c, o)
            lower_shadow = min(c, o) - l
            total_range = h - l

            patterns = []
            if body < total_range * 0.1:
                patterns.append("DOJI — indecision, reversal likely")
            elif lower_shadow > body * 2 and upper_shadow < body * 0.5 and c > o:
                patterns.append("HAMMER — bullish reversal at support")
            elif upper_shadow > body * 2 and lower_shadow < body * 0.5 and c < o:
                patterns.append("SHOOTING STAR — bearish reversal at resistance")
            elif c > o and prev_c < opens[-2] and c > opens[-2] and o < prev_c:
                patterns.append("BULLISH ENGULFING — strong upward momentum")
            elif c < o and prev_c > opens[-2] and c < opens[-2] and o > prev_c:
                patterns.append("BEARISH ENGULFING — strong downward momentum")

            # ── Signal Scoring (0-100 total) ──
            trend_score = 0
            if price > sma5 > sma10 > sma20:
                trend_score = 30
            elif price < sma5 < sma10 < sma20:
                trend_score = 30
            elif abs(sma5 - sma20) / price < 0.005:
                trend_score = 25
            elif price > sma20:
                trend_score = 15
            else:
                trend_score = 10

            pattern_score = 0
            if "ENGULFING" in str(patterns):
                pattern_score = 25
            elif "HAMMER" in str(patterns) or "SHOOTING STAR" in str(patterns):
                pattern_score = 20
            elif "DOJI" in str(patterns):
                pattern_score = 15

            sr_score = 0
            dist_to_sup = abs(price - support) / price * 100
            dist_to_res = abs(price - resistance) / price * 100
            if dist_to_sup < 0.3 and "HAMMER" in str(patterns):
                sr_score = 20
            elif dist_to_res < 0.3 and "SHOOTING STAR" in str(patterns):
                sr_score = 20
            elif dist_to_sup < 0.5:
                sr_score = 12
            elif dist_to_res < 0.5:
                sr_score = 12
            elif bb_pct < 0.1:
                sr_score = 15
            elif bb_pct > 0.9:
                sr_score = 15

            vol_score = min(10, int(vol_ratio * 5))

            vix_score = 0
            if vix >= 25:
                vix_score = 15
            elif vix >= 18:
                vix_score = 10
            else:
                vix_score = 5

            total_score = trend_score + pattern_score + sr_score + vol_score + vix_score
            confidence = min(99, int(total_score))

            # ── Helper ──
            rounded_price = round(price / 5) * 5
            def strike(delta):
                return round((rounded_price + delta) / 5) * 5

            def _tier_label(conf):
                if conf >= 80:
                    return ("🟢 SNIPER", "#00ff88")
                if conf >= 70:
                    return ("🟡 ACTIVE TRADER", "#ffaa00")
                if conf >= 55:
                    return ("🟠 AGGRESSIVE", "#ff8800")
                return ("🔴 WATCH", "#ff4444")

            # ── Build ALL Trade Candidates (threshold = 55) ──
            candidates = []

            # 1. Credit spreads (directional)
            if confidence >= 55 and vix >= 15:
                if price > sma20 and macd > 0:
                    short_strike = strike(-width * 2)
                    long_strike = strike(-width * 3)
                    credit = width * 0.20
                    max_risk = (abs(long_strike - short_strike) * 100) - (credit * 100)
                    candidates.append({
                        "strategy": f"BULL PUT SPREAD on {name}",
                        "confidence": confidence,
                        "action": f"SELL {name} Put @ {short_strike:,.0f}  +  BUY Put @ {long_strike:,.0f}",
                        "credit": f"${credit * 100:.0f}",
                        "risk": f"${max_risk:.0f}",
                        "expires": "~35 days",
                        "why": f"Strong uptrend (price > SMA20), MACD positive, VIX {vix:.1f} = good premium. Close at 50% profit.",
                        "close_rule": f"Buy back at 50% of credit = ~${credit * 50:.0f} profit. Or let expire if {name} stays above {short_strike:,.0f}.",
                        "stop_rule": f"If {name} breaks below {long_strike:,.0f}, exit immediately. Max loss capped at ${max_risk:.0f}.",
                    })
                elif price < sma20 and macd < 0:
                    short_strike = strike(width * 2)
                    long_strike = strike(width * 3)
                    credit = width * 0.20
                    max_risk = (abs(long_strike - short_strike) * 100) - (credit * 100)
                    candidates.append({
                        "strategy": f"BEAR CALL SPREAD on {name}",
                        "confidence": confidence,
                        "action": f"SELL {name} Call @ {short_strike:,.0f}  +  BUY Call @ {long_strike:,.0f}",
                        "credit": f"${credit * 100:.0f}",
                        "risk": f"${max_risk:.0f}",
                        "expires": "~35 days",
                        "why": f"Downtrend confirmed (price < SMA20), MACD negative, VIX {vix:.1f} = elevated fear premium. Close at 50% profit.",
                        "close_rule": f"Buy back at 50% of credit = ~${credit * 50:.0f} profit. Or let expire if {name} stays below {short_strike:,.0f}.",
                        "stop_rule": f"If {name} breaks above {long_strike:,.0f}, exit immediately. Max loss capped at ${max_risk:.0f}.",
                    })
                elif abs(sma5 - sma20) / price < 0.015:
                    sp = strike(-width * 2)
                    lp = strike(-width * 3)
                    sc = strike(width * 2)
                    lc = strike(width * 3)
                    credit = width * 0.30
                    max_risk = (width * 100) - (credit * 100)
                    candidates.append({
                        "strategy": f"IRON CONDOR on {name}",
                        "confidence": confidence,
                        "action": f"SELL Put @ {sp:,.0f} + BUY Put @ {lp:,.0f} + SELL Call @ {sc:,.0f} + BUY Call @ {lc:,.0f}",
                        "credit": f"${credit * 100:.0f}",
                        "risk": f"${max_risk:.0f}",
                        "expires": "~35 days",
                        "why": f"Market range-bound (SMA5 within 1.5% of SMA20), VIX {vix:.1f} = collecting premium both sides. Close at 50% profit.",
                        "close_rule": f"Buy back entire position at 50% of total credit = ~${credit * 50:.0f} profit. Or let expire if {name} stays between {sp:,.0f} and {sc:,.0f}.",
                        "stop_rule": f"If {name} breaks below {lp:,.0f} OR above {lc:,.0f}, exit immediately. Max loss capped at ${max_risk:.0f}.",
                    })

            # 2. Straight directional (55+)
            if confidence >= 55:
                if rsi < 30 and price > sma50:
                    debit = width * 0.25
                    candidates.append({
                        "strategy": f"LONG CALL on {name}",
                        "confidence": min(99, confidence + 2),
                        "action": f"BUY {name} Call @ {rounded_price:,.0f} (at-the-money)",
                        "debit": f"${debit * 100:.0f}",
                        "risk": f"${debit * 100:.0f}",
                        "expires": "~60 days",
                        "why": f"RSI {rsi:.1f} = deeply oversold in uptrend. Mean reversion play. Price above SMA50 = long-term trend intact.",
                        "close_rule": f"Sell at 100% profit. If up 50%, consider selling half.",
                        "stop_rule": f"Cut at 50% loss = ${debit * 50:.0f}. If {name} breaks below {support:,.0f}, exit immediately.",
                    })
                elif rsi > 70 and price < sma50:
                    debit = width * 0.25
                    candidates.append({
                        "strategy": f"LONG PUT on {name}",
                        "confidence": min(99, confidence + 2),
                        "action": f"BUY {name} Put @ {rounded_price:,.0f} (at-the-money)",
                        "debit": f"${debit * 100:.0f}",
                        "risk": f"${debit * 100:.0f}",
                        "expires": "~60 days",
                        "why": f"RSI {rsi:.1f} = overbought in downtrend. Reversal play. Price below SMA50 = long-term trend down.",
                        "close_rule": f"Sell at 100% profit. If down 50%, consider selling half.",
                        "stop_rule": f"Cut at 50% loss = ${debit * 50:.0f}. If {name} breaks above {resistance:,.0f}, exit immediately.",
                    })
                elif "ENGULFING" in str(patterns):
                    if "BULLISH" in str(patterns):
                        debit = width * 0.18
                        candidates.append({
                            "strategy": f"LONG STRANGLE on {name}",
                            "confidence": min(99, confidence + 3),
                            "action": f"BUY Put @ {strike(-width//2):,.0f} + BUY Call @ {strike(width//2):,.0f}",
                            "debit": f"${debit * 100:.0f}",
                            "risk": f"${debit * 100:.0f}",
                            "expires": "~60 days",
                            "why": f"Bullish Engulfing + volume spike (ratio {vol_ratio:.1f}x). Big move incoming. Strangle captures EITHER direction.",
                            "close_rule": f"Sell at 50-100% profit. Close if move fizzles within 2 weeks.",
                            "stop_rule": f"Cut at 50% loss = ${debit * 50:.0f}. If volatility collapses, exit.",
                        })

            # 3. Income / theta play (55+)
            if vix >= 15 and adx < 30 and confidence >= 55:
                debit = width * 0.05
                candidates.append({
                    "strategy": f"CALENDAR SPREAD on {name}",
                    "confidence": min(99, int(vix * 3.5) if int(vix * 3.5) >= 70 else confidence),
                    "action": f"SELL Call @ {rounded_price:,.0f} (30-day) + BUY Call @ {rounded_price:,.0f} (60-day)",
                    "debit": f"${debit * 100:.0f}",
                    "risk": f"${debit * 100:.0f}",
                    "expires": "Short leg: 30 days",
                    "why": f"Low ADX ({adx:.1f}) = no trend. VIX {vix:.1f} = time decay pays. Calendar profits if {name} sits near {rounded_price:,.0f}.",
                    "close_rule": f"Close short leg at 50% profit. Then sell another 30-day call against the long.",
                    "stop_rule": f"If {name} moves >2% away from {rounded_price:,.0f}, close entire position. Cut at 50% loss.",
                })

            # ── Format Output ──
            if not candidates:
                mkt_status = ""
                try:
                    from datetime import datetime, time as dt_time
                    import pytz
                    et = pytz.timezone("US/Eastern")
                    now_et = datetime.now(et)
                    weekday = now_et.weekday()
                    t = now_et.time()
                    is_open = weekday < 5 and dt_time(9, 30) <= t <= dt_time(16, 0)
                    if not is_open:
                        mkt_status = "\n⚠️  MARKETS ARE CLOSED. No live price action, volume, or pattern formation. Scores will be low until 9:30 AM ET.\n"
                except Exception:
                    pass
                return (
                    f"🧠  INTELLIGENT TRADER — Pattern Analysis\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    f"No trades meet the 55% confidence threshold right now.{mkt_status}\n"
                    f"Current signals for {name}:\n"
                    f"  • RSI: {rsi:.1f} {'(oversold)' if rsi < 30 else '(overbought)' if rsi > 70 else '(neutral)'}\n"
                    f"  • MACD: {macd:+.2f}\n"
                    f"  • Trend Score: {trend_score}/30\n"
                    f"  • Pattern Score: {pattern_score}/25\n"
                    f"  • Support/Resistance Score: {sr_score}/20\n"
                    f"  • Volume Score: {vol_score}/10\n"
                    f"  • VIX Score: {vix_score}/15\n"
                    f"  • Total Confidence: {confidence}%\n\n"
                    f"Patterns detected: {', '.join(patterns) if patterns else 'None'}\n\n"
                    f"55% requires 2+ signals to align. "
                    f"During active market hours with live volume, scores typically jump 15-30 points."
                )

            lines = [
                f"🧠  INTELLIGENT TRADER — {len(candidates)} Trade(s) Detected  •  Sorted by Confidence",
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n",
            ]
            for i, c in enumerate(sorted(candidates, key=lambda x: x["confidence"], reverse=True), 1):
                tier_name, tier_color = _tier_label(c["confidence"])
                lines.append(
                    f"#{i}  {tier_name}  |  {c['strategy']}  |  CONFIDENCE: {c['confidence']}%\n"
                    f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                    f"ACTION: {c['action']}\n"
                    f"{(c.get('credit') or c.get('debit'))} per contract\n"
                    f"Max Risk: {c['risk']}\n"
                    f"Expiration: {c['expires']}\n\n"
                    f"WHY: {c['why']}\n\n"
                    f"✅ CLOSE: {c['close_rule']}\n"
                    f"🛑 STOP: {c['stop_rule']}\n"
                )
            lines.append(
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"Raw signals: RSI={rsi:.1f}  MACD={macd:+.2f}  ADX={adx:.1f}  "
                f"Vol={vol_ratio:.1f}x avg  BB%={bb_pct*100:.0f}%  Patterns: {', '.join(patterns) if patterns else 'None'}"
            )
            return "\n".join(lines)

        def _all_chart_texts(self, name, price, support, resistance, vix, width) -> str:
            spx_price = price
            short_put = spx_price - width * 2
            long_put = spx_price - width * 3
            short_call = spx_price + width * 2
            long_call = spx_price + width * 3
            left_slope = spx_price - width
            right_slope = spx_price + width
            bottom_wall = spx_price - width // 2
            top_wall = spx_price + width // 2
            bottom_step = spx_price - width // 2
            top_step = spx_price + width // 2
            left_hill = spx_price - width // 2
            right_hill = spx_price + width // 2
            near_term = spx_price - width // 2
            long_term = spx_price + width // 2

            texts = []
            texts.append(
                f"IMAGINE THE CHART AS A STAIRCASE GOING UP\n"
                f"{name} is at {spx_price:,.0f}.\n"
                f"The 'floor' (support) is at {support:,.0f}.\n"
                f"Your trade:\n"
                f"  • Sell a put BELOW the floor (around {short_put:,.0f})\n"
                f"  • Buy a put even lower (around {long_put:,.0f})\n"
                f"  • You're betting the market stays above the floor\n"
                f"If the chart keeps climbing stairs, you win.\n"
                f"If it falls through the floor, you lose."
            )
            texts.append(
                f"IMAGINE THE CHART AS A STAIRCASE GOING DOWN\n"
                f"{name} is at {spx_price:,.0f}.\n"
                f"The 'ceiling' (resistance) is at {resistance:,.0f}.\n"
                f"Your trade:\n"
                f"  • Sell a call ABOVE the ceiling (around {short_call:,.0f})\n"
                f"  • Buy a call even higher (around {long_call:,.0f})\n"
                f"  • You're betting the market stays below the ceiling\n"
                f"If the chart keeps falling, you win.\n"
                f"If it breaks through the ceiling, you lose."
            )
            texts.append(
                f"IMAGINE THE CHART AS A PING-PONG BALL BOUNCING BETWEEN TWO WALLS\n"
                f"{name} is at {spx_price:,.0f}.\n"
                f"Bottom wall: {support:,.0f}\n"
                f"Top wall: {resistance:,.0f}\n"
                f"Your trade (Iron Condor):\n"
                f"  • Sell a put above the bottom wall (~{short_put:,.0f})\n"
                f"  • Sell a call below the top wall (~{short_call:,.0f})\n"
                f"  • Buy a put even lower (safety net)\n"
                f"  • Buy a call even higher (safety net)\n"
                f"You're betting the ball stays between the walls.\n"
                f"If it stays in the middle, you collect from BOTH sides."
            )
            texts.append(
                f"IMAGINE THE CHART AS A MOUNTAIN PEAK\n"
                f"{name} is at {spx_price:,.0f}.\n"
                f"Left slope: {left_slope:,.0f}\n"
                f"Peak: {spx_price:,.0f}\n"
                f"Right slope: {right_slope:,.0f}\n"
                f"Your trade (Long Butterfly):\n"
                f"• Buy 1 call at the left slope (~{left_slope:,.0f})\n"
                f"• Sell 2 calls at the peak (~{spx_price:,.0f})\n"
                f"• Buy 1 call at the right slope (~{right_slope:,.0f})\n"
                f"You're betting the ball lands exactly on the peak.\n"
                f"Maximum profit if {name} closes exactly at {spx_price:,.0f} at expiration.\n"
                f"You lose a little if it lands on the slopes, lose everything if it goes past them."
            )
            texts.append(
                f"IMAGINE THE CHART AS A VALLEY BETWEEN TWO MOUNTAINS\n"
                f"{name} is at {spx_price:,.0f}.\n"
                f"Left mountain: {left_slope:,.0f}\n"
                f"Valley floor: {spx_price:,.0f}\n"
                f"Right mountain: {right_slope:,.0f}\n"
                f"Your trade (Short Butterfly):\n"
                f"• Sell 1 call at the left mountain (~{left_slope:,.0f})\n"
                f"• Buy 2 calls at the valley floor (~{spx_price:,.0f})\n"
                f"• Sell 1 call at the right mountain (~{right_slope:,.0f})\n"
                f"You're betting the ball does NOT land in the valley.\n"
                f"Maximum profit if {name} goes past either mountain.\n"
                f"You lose if it settles in the valley."
            )
            texts.append(
                f"IMAGINE THE CHART AS A PING-PONG BALL BOUNCING BETWEEN TWO WALLS WITH A TIGHTROPE IN THE MIDDLE\n"
                f"{name} is at {spx_price:,.0f}.\n"
                f"Bottom wall: {bottom_wall:,.0f}\n"
                f"Top wall: {top_wall:,.0f}\n"
                f"Tightrope: exactly {spx_price:,.0f}\n"
                f"Your trade (Short Iron Butterfly):\n"
                f"• Sell a put at the bottom wall (~{bottom_wall:,.0f})\n"
                f"• Sell a call at the top wall (~{top_wall:,.0f})\n"
                f"• Buy a put even lower (safety net)\n"
                f"• Buy a call even higher (safety net)\n"
                f"• Both short strikes are the SAME — the tightrope\n"
                f"You're betting the ball lands exactly on the tightrope.\n"
                f"Maximum profit if {name} closes at exactly {spx_price:,.0f}.\n"
                f"If it hits either wall, you still profit but less.\n"
                f"If it breaks through the safety nets, you lose."
            )
            texts.append(
                f"IMAGINE THE CHART AS A STAIRCASE GOING UP\n"
                f"{name} is at {spx_price:,.0f}.\n"
                f"Bottom step: {bottom_step:,.0f}\n"
                f"Top step: {top_step:,.0f}\n"
                f"Your trade (Bull Call Spread):\n"
                f"• Buy a call at the bottom step (~{bottom_step:,.0f})\n"
                f"• Sell a call at the top step (~{top_step:,.0f})\n"
                f"You're betting the ball climbs at least to the bottom step.\n"
                f"You make more as it climbs toward the top step.\n"
                f"Maximum profit if it reaches or passes the top step.\n"
                f"You lose what you paid if it stays below the bottom step."
            )
            texts.append(
                f"IMAGINE THE CHART AS A STAIRCASE GOING DOWN\n"
                f"{name} is at {spx_price:,.0f}.\n"
                f"Top step: {top_step:,.0f}\n"
                f"Bottom step: {bottom_step:,.0f}\n"
                f"Your trade (Bear Put Spread):\n"
                f"• Buy a put at the top step (~{top_step:,.0f})\n"
                f"• Sell a put at the bottom step (~{bottom_step:,.0f})\n"
                f"You're betting the ball falls at least to the top step.\n"
                f"You make more as it drops toward the bottom step.\n"
                f"Maximum profit if it reaches or passes the bottom step.\n"
                f"You lose what you paid if it stays above the top step."
            )
            texts.append(
                f"IMAGINE THE CHART AS A V-SHAPED VALLEY\n"
                f"{name} is at {spx_price:,.0f}.\n"
                f"Valley floor: exactly {spx_price:,.0f}\n"
                f"Your trade (Long Straddle):\n"
                f"• Buy a call at the valley floor (~{spx_price:,.0f})\n"
                f"• Buy a put at the valley floor (~{spx_price:,.0f})\n"
                f"You're betting the ball runs hard in EITHER direction.\n"
                f"You lose if it sits still at the valley floor.\n"
                f"You make more the further it runs from the floor.\n"
                f"Unlimited upside if it runs up, big profit if it crashes down."
            )
            texts.append(
                f"IMAGINE THE CHART AS A FLAT VALLEY BETWEEN TWO GENTLE HILLS\n"
                f"{name} is at {spx_price:,.0f}.\n"
                f"Left hill: {left_hill:,.0f}\n"
                f"Right hill: {right_hill:,.0f}\n"
                f"Flat valley: everything in between\n"
                f"Your trade (Long Strangle):\n"
                f"• Buy a put at the left hill (~{left_hill:,.0f})\n"
                f"• Buy a call at the right hill (~{right_hill:,.0f})\n"
                f"You're betting the ball runs past either hill.\n"
                f"Cheaper than the straddle because the valley is wider.\n"
                f"You lose if it stays in the flat valley.\n"
                f"You make more the further it runs past either hill."
            )
            texts.append(
                f"IMAGINE THE CHART AS A HILL THAT GROWS OVER TIME\n"
                f"{name} is at {spx_price:,.0f}.\n"
                f"Hilltop: {spx_price:,.0f}\n"
                f"Your trade (Calendar Spread):\n"
                f"• Sell a call at the hilltop, expires soon (~{spx_price:,.0f}, near-term)\n"
                f"• Buy a call at the hilltop, expires later (~{spx_price:,.0f}, longer-term)\n"
                f"You're betting the ball stays near the hilltop while the near-term option decays.\n"
                f"The near-term option dies faster than the long-term one.\n"
                f"Maximum profit if {name} sits exactly at {spx_price:,.0f} when the short expires.\n"
                f"You lose if {name} makes a big move before the short expires."
            )
            texts.append(
                f"IMAGINE THE CHART AS A SLANTED HILL THAT SHIFTS OVER TIME\n"
                f"{name} is at {spx_price:,.0f}.\n"
                f"Near-term hill: {near_term:,.0f}\n"
                f"Long-term hill: {long_term:,.0f}\n"
                f"Your trade (Diagonal Spread):\n"
                f"• Sell a call at the near-term hill (~{near_term:,.0f}, expires soon)\n"
                f"• Buy a call at the long-term hill (~{long_term:,.0f}, expires later)\n"
                f"You're betting the ball drifts from the near-term hill toward the long-term hill.\n"
                f"Profits from time decay on the short AND directional movement.\n"
                f"More flexible than a calendar — you get paid for both time AND direction.\n"
                f"Risk is defined by the difference in strikes and time values."
            )
            return "\n\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n".join(texts)

        def _all_trade_setups(self, name, price, support, resistance, vix, width) -> str:
            spx_price = price
            short_put = spx_price - width * 2
            long_put = spx_price - width * 3
            short_call = spx_price + width * 2
            long_call = spx_price + width * 3
            left_slope = spx_price - width
            right_slope = spx_price + width
            bottom_wall = spx_price - width // 2
            top_wall = spx_price + width // 2
            bottom_step = spx_price - width // 2
            top_step = spx_price + width // 2
            left_hill = spx_price - width // 2
            right_hill = spx_price + width // 2
            near_term = spx_price - width // 2
            long_term = spx_price + width // 2

            bull_put_credit = width * 0.20
            bull_put_max_risk = (width * 100) - (bull_put_credit * 100)
            bear_call_credit = width * 0.20
            bear_call_max_risk = (width * 100) - (bear_call_credit * 100)
            iron_condor_credit = width * 0.30
            iron_condor_max_risk = (width * 100) - (iron_condor_credit * 100)
            long_bfly_debit = width * 0.015
            long_bfly_max_profit = width * 0.40 * 100
            short_bfly_credit = width * 0.015
            short_bfly_max_risk = width * 0.40 * 100
            short_iron_bfly_credit = width * 0.08
            short_iron_bfly_max_risk = (width * 0.5 * 100) - (short_iron_bfly_credit * 100)
            bull_call_debit = width * 0.08
            bull_call_max_profit = (width * 100) - (bull_call_debit * 100)
            bear_put_debit = width * 0.08
            bear_put_max_profit = (width * 100) - (bear_put_debit * 100)
            long_straddle_debit = width * 0.25
            long_strangle_debit = width * 0.18
            calendar_debit = width * 0.05
            calendar_max_profit = width * 0.08 * 100
            diagonal_debit = width * 0.03

            texts = []
            texts.append(
                f"🎯 BULL PUT SPREAD — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: {name} stays above your short put.\n"
                f"In Fidelity, search '{name}' → Options\n"
                f"Pick expiration: ~35 days out\n"
                f"Find the strike around {short_put:,.0f}\n"
                f"   (this is your SHORT put — the one you SELL)\n"
                f"Find the strike around {long_put:,.0f}\n"
                f"   (this is your LONG put — the one you BUY for safety)\n"
                f"You collect roughly ${bull_put_credit:.0f} × 100 = ${bull_put_credit*100:.0f} per contract\n"
                f"Your max risk: ${bull_put_max_risk:.0f} per contract\n"
                f"Close the trade when you've kept 50% (${bull_put_credit*50:.0f})\n"
                f"Think of it like this:\n"
                f"You're selling flood insurance to someone who lives on a hill.\n"
                f"If it doesn't flood, you keep the premium.\n"
                f"If it DOES flood ({name} drops through your strike),\n"
                f"your own insurance (the long put) kicks in and caps your loss."
            )
            texts.append(
                f"🎯 BEAR CALL SPREAD — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: {name} stays below your short call.\n"
                f"In Fidelity, search '{name}' → Options\n"
                f"Pick expiration: ~35 days out\n"
                f"Find the strike around {short_call:,.0f}\n"
                f"   (this is your SHORT call — the one you SELL)\n"
                f"Find the strike around {long_call:,.0f}\n"
                f"   (this is your LONG call — the one you BUY for safety)\n"
                f"You collect roughly ${bear_call_credit:.0f} × 100 = ${bear_call_credit*100:.0f} per contract\n"
                f"Your max risk: ${bear_call_max_risk:.0f} per contract\n"
                f"Close at 50% profit\n"
                f"Think of it like this:\n"
                f"You're selling rocket insurance to someone on the ground.\n"
                f"If they don't blast off ({name} stays below your strike),\n"
                f"you keep the money. If they DO blast off, your safety net saves you."
            )
            texts.append(
                f"🎯 IRON CONDOR — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: {name} stays in the middle. You collect from BOTH sides.\n"
                f"In Fidelity, search '{name}' → Options\n"
                f"Pick expiration: ~35 days out\n"
                f"SELL a put around {short_put:,.0f}\n"
                f"BUY a put around {long_put:,.0f} (safety net)\n"
                f"SELL a call around {short_call:,.0f}\n"
                f"BUY a call around {long_call:,.0f} (safety net)\n"
                f"You collect roughly ${iron_condor_credit:.0f} × 100 = ${iron_condor_credit*100:.0f} per contract\n"
                f"Your max risk: ~${iron_condor_max_risk:.0f} per contract\n"
                f"Close at 50% profit\n"
                f"Think of it like this:\n"
                f"You're the house at a casino.\n"
                f"You win if the ball ({name}) lands in the middle of the table.\n"
                f"You lose only if it lands on 0 or 00 (breaks your outer strikes)."
            )
            texts.append(
                f"🎯 LONG BUTTERFLY SPREAD WITH CALLS — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: {name} lands exactly at the middle strike. Pinpoint precision.\n"
                f"In Fidelity, search '{name}' → Options\n"
                f"Pick expiration: ~30 days out\n"
                f"BUY a call at {left_slope:,.0f} (lower wing)\n"
                f"SELL 2 calls at {spx_price:,.0f} (body — the peak)\n"
                f"BUY a call at {right_slope:,.0f} (upper wing)\n"
                f"You pay roughly ${long_bfly_debit:.2f} × 100 = ${long_bfly_debit*100:.0f} per butterfly\n"
                f"Your max profit: ~${long_bfly_max_profit:.0f} if {name} closes exactly at {spx_price:,.0f}\n"
                f"Your max risk: the ${long_bfly_debit*100:.0f} you paid\n"
                f"Close at 25-50% of max profit or let expire if near the peak\n"
                f"Think of it like this:\n"
                f"You're betting the roulette ball lands on a single number.\n"
                f"Cheap to play, huge payout if you're right.\n"
                f"Wrong by even a little and you lose your bet."
            )
            texts.append(
                f"🎯 SHORT BUTTERFLY SPREAD WITH CALLS — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: {name} does NOT land in the middle. You want chaos.\n"
                f"In Fidelity, search '{name}' → Options\n"
                f"Pick expiration: ~30 days out\n"
                f"SELL a call at {left_slope:,.0f} (lower mountain)\n"
                f"BUY 2 calls at {spx_price:,.0f} (valley floor)\n"
                f"SELL a call at {right_slope:,.0f} (upper mountain)\n"
                f"You collect roughly ${short_bfly_credit:.2f} × 100 = ${short_bfly_credit*100:.0f} per butterfly\n"
                f"Your max profit: the ${short_bfly_credit*100:.0f} credit received\n"
                f"Your max risk: ~${short_bfly_max_risk:.0f} if {name} closes exactly at {spx_price:,.0f}\n"
                f"Close at 50% profit or if {name} drifts toward the valley\n"
                f"Think of it like this:\n"
                f"You're the insurance company selling lottery tickets.\n"
                f"You win small most of the time.\n"
                f"You lose big if someone hits the jackpot ({name} lands in the middle)."
            )
            texts.append(
                f"🎯 SHORT IRON BUTTERFLY — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: {name} lands exactly at the center. Tighter range than Iron Condor.\n"
                f"In Fidelity, search '{name}' → Options\n"
                f"Pick expiration: ~30 days out\n"
                f"SELL a put at {spx_price:,.0f} (center strike)\n"
                f"BUY a put at {bottom_wall:,.0f} (lower safety net)\n"
                f"SELL a call at {spx_price:,.0f} (same center strike)\n"
                f"BUY a call at {top_wall:,.0f} (upper safety net)\n"
                f"You collect roughly ${short_iron_bfly_credit:.2f} × 100 = ${short_iron_bfly_credit*100:.0f} per contract\n"
                f"Your max profit: ${short_iron_bfly_credit*100:.0f} if {name} closes exactly at {spx_price:,.0f}\n"
                f"Your max risk: ~${short_iron_bfly_max_risk:.0f} per contract\n"
                f"Close at 25-50% profit or day before expiration\n"
                f"Think of it like this:\n"
                f"You're the house at a casino with a single winning slot.\n"
                f"The ball must land EXACTLY in the middle.\n"
                f"Higher payout than Iron Condor, but much narrower target."
            )
            texts.append(
                f"🎯 BULL CALL SPREAD — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: {name} goes up, but not too far. Moderate bullish.\n"
                f"In Fidelity, search '{name}' → Options\n"
                f"Pick expiration: ~45 days out\n"
                f"BUY a call at {bottom_step:,.0f} (lower strike — where you start making money)\n"
                f"SELL a call at {top_step:,.0f} (upper strike — where profit caps out)\n"
                f"You pay roughly ${bull_call_debit:.2f} × 100 = ${bull_call_debit*100:.0f} per spread\n"
                f"Your max profit: ${bull_call_max_profit:.0f} (width minus debit)\n"
                f"Your max risk: the ${bull_call_debit*100:.0f} you paid\n"
                f"Close at 50% profit or if {name} nears the upper strike\n"
                f"Think of it like this:\n"
                f"You're betting on a horse to finish in the money, but not win by a mile.\n"
                f"You get paid for a modest rally.\n"
                f"You lose if the horse doesn't run at all."
            )
            texts.append(
                f"🎯 BEAR PUT SPREAD — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: {name} goes down, but not too far. Moderate bearish.\n"
                f"In Fidelity, search '{name}' → Options\n"
                f"Pick expiration: ~45 days out\n"
                f"BUY a put at {top_step:,.0f} (upper strike — where you start making money)\n"
                f"SELL a put at {bottom_step:,.0f} (lower strike — where profit caps out)\n"
                f"You pay roughly ${bear_put_debit:.2f} × 100 = ${bear_put_debit*100:.0f} per spread\n"
                f"Your max profit: ${bear_put_max_profit:.0f} (width minus debit)\n"
                f"Your max risk: the ${bear_put_debit*100:.0f} you paid\n"
                f"Close at 50% profit or if {name} nears the lower strike\n"
                f"Think of it like this:\n"
                f"You're betting on a storm, but not a hurricane.\n"
                f"You get paid for a moderate drop.\n"
                f"You lose if the sun keeps shining."
            )
            texts.append(
                f"🎯 LONG STRADDLE — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: {name} makes a BIG move in EITHER direction. Volatility explosion.\n"
                f"In Fidelity, search '{name}' → Options\n"
                f"Pick expiration: ~60 days out (gives time for the move)\n"
                f"BUY a call at {spx_price:,.0f} (at-the-money)\n"
                f"BUY a put at {spx_price:,.0f} (same at-the-money strike)\n"
                f"You pay roughly ${long_straddle_debit:.2f} × 100 = ${long_straddle_debit*100:.0f} per straddle\n"
                f"Your max profit: unlimited to the upside, huge to the downside\n"
                f"Your max risk: the ${long_straddle_debit*100:.0f} you paid\n"
                f"Close at 25-50% profit or if volatility collapses\n"
                f"Think of it like this:\n"
                f"You're buying a ticket to BOTH the rocket launch AND the demolition derby.\n"
                f"You don't care which way it goes — you just need it to go HARD.\n"
                f"You lose if the market falls asleep."
            )
            texts.append(
                f"🎯 LONG STRANGLE — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: {name} makes a BIG move in EITHER direction, but cheaper than straddle.\n"
                f"In Fidelity, search '{name}' → Options\n"
                f"Pick expiration: ~60 days out\n"
                f"BUY a put at {left_hill:,.0f} (slightly out-of-the-money)\n"
                f"BUY a call at {right_hill:,.0f} (slightly out-of-the-money)\n"
                f"You pay roughly ${long_strangle_debit:.2f} × 100 = ${long_strangle_debit*100:.0f} per strangle\n"
                f"Your max profit: unlimited to the upside, huge to the downside\n"
                f"Your max risk: the ${long_strangle_debit*100:.0f} you paid\n"
                f"Close at 25-50% profit or if the move fizzles\n"
                f"Think of it like this:\n"
                f"Same bet as the straddle, but you bought cheap seats further from the action.\n"
                f"You need a BIGGER move to profit, but the ticket costs less.\n"
                f"The market needs to really run for you to win."
            )
            texts.append(
                f"🎯 CALENDAR SPREAD — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: {name} stays still while time kills the short option.\n"
                f"In Fidelity, search '{name}' → Options\n"
                f"Pick expiration for SHORT leg: ~30 days out\n"
                f"Pick expiration for LONG leg: ~60 days out\n"
                f"SELL a call at {spx_price:,.0f} (30-day expiration)\n"
                f"BUY a call at {spx_price:,.0f} (60-day expiration — same strike)\n"
                f"You pay roughly ${calendar_debit:.2f} × 100 = ${calendar_debit*100:.0f} per calendar\n"
                f"Your max profit: ~${calendar_max_profit:.0f} if {name} sits at {spx_price:,.0f} when short expires\n"
                f"Your max risk: the ${calendar_debit*100:.0f} you paid\n"
                f"Close the short at 50% profit or let it expire worthless, then sell another\n"
                f"Think of it like this:\n"
                f"You're selling ice in winter and buying ice in summer.\n"
                f"The near-term ice melts faster than the long-term ice.\n"
                f"You win if the temperature (price) stays exactly the same."
            )
            texts.append(
                f"🎯 DIAGONAL SPREAD — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: {name} drifts slowly in one direction while time kills the short.\n"
                f"In Fidelity, search '{name}' → Options\n"
                f"Pick expiration for SHORT leg: ~30 days out\n"
                f"Pick expiration for LONG leg: ~60 days out\n"
                f"SELL a call at {near_term:,.0f} (30-day, lower strike)\n"
                f"BUY a call at {long_term:,.0f} (60-day, higher strike)\n"
                f"You pay roughly ${diagonal_debit:.2f} × 100 = ${diagonal_debit*100:.0f} per diagonal\n"
                f"Your max profit: varies — directional gain + time decay\n"
                f"Your max risk: the ${diagonal_debit*100:.0f} you paid\n"
                f"Roll the short leg if {name} moves significantly\n"
                f"Think of it like this:\n"
                f"You're renting out a fixer-upper while owning the mansion next door.\n"
                f"You collect rent AND hope the neighborhood improves.\n"
                f"More moving parts, but more ways to get paid."
            )
            return "\n\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n".join(texts)

        def _all_straight_strategies(self, name, price, vix, width) -> str:
            spx_price = price
            long_call_debit = width * 0.25
            long_put_debit = width * 0.25
            otm_call = spx_price + width
            otm_call_debit = width * 0.08
            otm_put = spx_price - width
            otm_put_debit = width * 0.08
            leaps_call = spx_price + width
            leaps_call_debit = width * 4.0
            leaps_put = spx_price - width * 2
            leaps_put_debit = width * 1.5

            texts = []
            texts.append(
                f"🎯 LONG CALL — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: {name} rockets UP. Fast and far.\n"
                f"In Fidelity, search '{name}' → Options\n"
                f"Pick expiration: ~60 days out (buy time)\n"
                f"BUY a call at {spx_price:,.0f} (at-the-money)\n"
                f"You pay roughly ${long_call_debit:.0f} × 100 = ${long_call_debit*100:.0f} per call\n"
                f"Your max profit: unlimited to the upside\n"
                f"Your max risk: the ${long_call_debit*100:.0f} you paid\n"
                f"Break-even at expiration: {spx_price:,.0f} + {long_call_debit:.0f} = {spx_price + long_call_debit:,.0f}\n"
                f"Close at 50-100% profit or cut at 50% loss\n"
                f"Think of it like this:\n"
                f"You're buying a lottery ticket that pays more the higher the rocket flies.\n"
                f"The rocket needs to launch SOON or the fuel (time) runs out.\n"
                f"If it sits on the pad, your ticket expires worthless."
            )
            texts.append(
                f"🎯 LONG PUT — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: {name} crashes DOWN. Fast and far.\n"
                f"In Fidelity, search '{name}' → Options\n"
                f"Pick expiration: ~60 days out (buy time)\n"
                f"BUY a put at {spx_price:,.0f} (at-the-money)\n"
                f"You pay roughly ${long_put_debit:.0f} × 100 = ${long_put_debit*100:.0f} per put\n"
                f"Your max profit: ~${spx_price:,.0f} × 100 = ${spx_price*100:.0f} (if {name} goes to zero)\n"
                f"Your max risk: the ${long_put_debit*100:.0f} you paid\n"
                f"Break-even at expiration: {spx_price:,.0f} - {long_put_debit:.0f} = {spx_price - long_put_debit:,.0f}\n"
                f"Close at 50-100% profit or cut at 50% loss\n"
                f"Think of it like this:\n"
                f"You're buying insurance on a house you don't own.\n"
                f"The house needs to burn down SOON or the policy expires.\n"
                f"If nothing happens, you paid premiums for nothing."
            )
            texts.append(
                f"🎯 OUT-OF-THE-MONEY LONG CALL — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: {name} goes on a moonshot. Cheaper ticket, bigger move needed.\n"
                f"In Fidelity, search '{name}' → Options\n"
                f"Pick expiration: ~90 days out (buy LOTS of time)\n"
                f"BUY a call at {otm_call:,.0f} (out-of-the-money)\n"
                f"You pay roughly ${otm_call_debit:.0f} × 100 = ${otm_call_debit*100:.0f} per call\n"
                f"Your max profit: unlimited to the upside\n"
                f"Your max risk: the ${otm_call_debit*100:.0f} you paid\n"
                f"Break-even at expiration: {otm_call:,.0f} + {otm_call_debit:.0f} = {otm_call + otm_call_debit:,.0f}\n"
                f"Close at 100%+ profit or cut at 50% loss\n"
                f"Think of it like this:\n"
                f"You bought a cheap ticket to the nosebleed seats.\n"
                f"The rocket needs to go MUCH higher than expected.\n"
                f"Most rockets don't make it — but when they do, you get rich."
            )
            texts.append(
                f"🎯 OUT-OF-THE-MONEY LONG PUT — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: {name} collapses. Cheaper ticket, bigger crash needed.\n"
                f"In Fidelity, search '{name}' → Options\n"
                f"Pick expiration: ~90 days out (buy LOTS of time)\n"
                f"BUY a put at {otm_put:,.0f} (out-of-the-money)\n"
                f"You pay roughly ${otm_put_debit:.0f} × 100 = ${otm_put_debit*100:.0f} per put\n"
                f"Your max profit: ~${otm_put:,.0f} × 100 = ${otm_put*100:.0f} (if {name} goes to zero)\n"
                f"Your max risk: the ${otm_put_debit*100:.0f} you paid\n"
                f"Break-even at expiration: {otm_put:,.0f} - {otm_put_debit:.0f} = {otm_put - otm_put_debit:,.0f}\n"
                f"Close at 100%+ profit or cut at 50% loss\n"
                f"Think of it like this:\n"
                f"You bought a cheap lottery ticket for the apocalypse.\n"
                f"The world needs to end SOON and HARD.\n"
                f"Most days the sun rises — but one dark morning, you cash in."
            )
            texts.append(
                f"🎯 LEAPS CALL — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: {name} goes up over the next 1-2 years. Time is on your side.\n"
                f"In Fidelity, search '{name}' → Options\n"
                f"Pick expiration: ~18 months out (LEAPS)\n"
                f"BUY a call at {leaps_call:,.0f} (slightly out-of-the-money)\n"
                f"You pay roughly ${leaps_call_debit:.0f} × 100 = ${leaps_call_debit*100:.0f} per LEAPS\n"
                f"Your max profit: unlimited to the upside\n"
                f"Your max risk: the ${leaps_call_debit*100:.0f} you paid\n"
                f"Break-even at expiration: {leaps_call:,.0f} + {leaps_call_debit:.0f} = {leaps_call + leaps_call_debit:,.0f}\n"
                f"Roll to new LEAPS at 12 months if profitable, cut at 50% loss\n"
                f"Think of it like this:\n"
                f"You bought a season pass instead of a single ticket.\n"
                f"The rocket has 18 months to launch instead of 60 days.\n"
                f"Time decay is slow, but the ticket costs more upfront."
            )
            texts.append(
                f"🎯 LEAPS PUT — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: {name} crashes over the next 1-2 years. Long-term portfolio insurance.\n"
                f"In Fidelity, search '{name}' → Options\n"
                f"Pick expiration: ~18 months out (LEAPS)\n"
                f"BUY a put at {leaps_put:,.0f} (deep out-of-the-money)\n"
                f"You pay roughly ${leaps_put_debit:.0f} × 100 = ${leaps_put_debit*100:.0f} per LEAPS\n"
                f"Your max profit: ~${leaps_put:,.0f} × 100 = ${leaps_put*100:.0f} (if {name} goes to zero)\n"
                f"Your max risk: the ${leaps_put_debit*100:.0f} you paid\n"
                f"Break-even at expiration: {leaps_put:,.0f} - {leaps_put_debit:.0f} = {leaps_put - leaps_put_debit:,.0f}\n"
                f"Treat as insurance — let expire worthless if market rallies\n"
                f"Think of it like this:\n"
                f"You bought fire insurance on the entire neighborhood.\n"
                f"You HOPE it expires worthless — that means no fire.\n"
                f"But if the neighborhood burns, you're the only one with a payout."
            )
            return "\n\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n".join(texts)

        def closeEvent(self, event):
            self.timer.stop()
            event.accept()

        # ═════════════════════════════════════════════════════════════════════════
        #  Trade Entry & Portfolio — Fidelity-Style Simulator
        # ═════════════════════════════════════════════════════════════════════════

        def _on_trade_entry(self):
            """Open the guided trade entry window."""
            dlg = TradeEntryDialog(self)
            dlg.show()

        def _on_trade_portfolio(self):
            """Open the live trade portfolio window."""
            dlg = TradePortfolioDialog(self)
            dlg.show()

    # ───────────────────────────────────────────────────────────────────────────
    #  Trade Entry Dialog (Fidelity-Style Guided Mode)
    # ───────────────────────────────────────────────────────────────────────────

    class TradeEntryDialog(QDialog):
        """5-step Robinhood-style trade entry wizard."""

        STRATEGIES = [
            "Bull Put Spread",
            "Bear Call Spread",
            "Iron Condor",
            "Long Call",
            "Long Put",
            "Calendar Spread",
            "Long Strangle",
        ]

        STRATEGY_META = {
            "Bull Put Spread": {
                "desc": "Sell a put spread. Get paid if stock stays above short put.",
                "color": "#1a3a1a",
                "side": "CREDIT",
                "fields": [("short_put", "Short Put Strike"), ("long_put", "Long Put Strike")],
            },
            "Bear Call Spread": {
                "desc": "Sell a call spread. Get paid if stock stays below short call.",
                "color": "#3a1a1a",
                "side": "CREDIT",
                "fields": [("short_call", "Short Call Strike"), ("long_call", "Long Call Strike")],
            },
            "Iron Condor": {
                "desc": "Sell both sides. Profit if stock stays in the middle.",
                "color": "#2a1a3a",
                "side": "CREDIT",
                "fields": [
                    ("short_put", "Short Put"),
                    ("long_put", "Long Put"),
                    ("short_call", "Short Call"),
                    ("long_call", "Long Call"),
                ],
            },
            "Long Call": {
                "desc": "Buy a call. Profit if stock goes up.",
                "color": "#1a2a3a",
                "side": "DEBIT",
                "fields": [("long_call", "Strike to Buy")],
            },
            "Long Put": {
                "desc": "Buy a put. Profit if stock goes down.",
                "color": "#3a2a1a",
                "side": "DEBIT",
                "fields": [("long_put", "Strike to Buy")],
            },
            "Calendar Spread": {
                "desc": "Sell short-term, buy long-term at same strike.",
                "color": "#3a3a1a",
                "side": "DEBIT",
                "fields": [("short_call", "Strike")],
            },
            "Long Strangle": {
                "desc": "Buy a put and call. Profit from big moves either way.",
                "color": "#3a1a3a",
                "side": "DEBIT",
                "fields": [("short_put", "Put Strike"), ("short_call", "Call Strike")],
            },
        }

        class _StrategyCard(QFrame):
            from PyQt6.QtCore import pyqtSignal
            clicked = pyqtSignal()

            def __init__(self, name, desc, color, parent=None):
                from PyQt6.QtWidgets import QVBoxLayout, QLabel
                super().__init__(parent)
                self._base = f"background: {color}; border: {{width}} solid {{border}}; border-radius: 8px;"
                self.setStyleSheet(self._base.format(width="2px", border="#1a1a3a"))
                v = QVBoxLayout(self)
                v.setContentsMargins(10, 10, 10, 10)
                n = QLabel(f"<b>{name}</b>")
                n.setStyleSheet("color: #ffffff; font-size: 14px; background: transparent; border: none;")
                d = QLabel(desc)
                d.setStyleSheet("color: #8888aa; font-size: 11px; background: transparent; border: none;")
                d.setWordWrap(True)
                v.addWidget(n)
                v.addWidget(d)

            def set_selected(self, selected):
                w = "3px" if selected else "2px"
                b = "#00ffcc" if selected else "#1a1a3a"
                self.setStyleSheet(self._base.format(width=w, border=b))

            def mousePressEvent(self, event):
                self.clicked.emit()

        def __init__(self, parent=None):
            super().__init__(parent)
            self.setWindowTitle("JARVIS — Trade Entry (Simulated)")
            self.setMinimumSize(650, 900)
            self.setStyleSheet("""
                QDialog { background: #0a0a1a; }
                QLabel { color: #cccccc; font-family: Consolas; font-size: 13px; }
                QLineEdit, QSpinBox, QDateEdit {
                    background: #0f0f24; color: #cccccc; border: 1px solid #1a1a3a;
                    padding: 6px; font-family: Consolas;
                }
                QSpinBox::up-button, QSpinBox::down-button {
                    background: #1a1a3a; width: 18px; border: 1px solid #1a1a3a;
                }
                QSpinBox::up-button:hover, QSpinBox::down-button:hover {
                    background: #2a2a4a;
                }
                QSpinBox::up-arrow { image: none; border-left: 4px solid transparent; border-right: 4px solid transparent; border-bottom: 6px solid #00ffcc; }
                QSpinBox::down-arrow { image: none; border-left: 4px solid transparent; border-right: 4px solid transparent; border-top: 6px solid #00ffcc; }
                QTextEdit {
                    background: #0f0f24; color: #cccccc; border: 1px solid #1a1a3a;
                    font-family: Consolas; font-size: 12px;
                }
                QPushButton {
                    background: #1a1a3a; color: #00ffcc; border: 1px solid #1a1a3a;
                    padding: 8px 16px; font-family: Consolas;
                }
                QPushButton:hover { background: #2a2a4a; }
                QPushButton:disabled { color: #555577; background: #0f0f24; }
            """)

            from PyQt6.QtWidgets import (
                QVBoxLayout, QHBoxLayout, QGridLayout, QFormLayout, QStackedWidget,
                QLineEdit, QSpinBox, QDateEdit, QTextEdit, QPushButton,
                QLabel, QFrame, QWidget, QMessageBox, QGroupBox
            )
            from PyQt6.QtCore import Qt, QDate

            self._data = {}
            self.sim = None
            self._validate_trade_inputs = None
            try:
                from modules.jarvis_options_trade_simulator import TradeSimulator, validate_trade_inputs
                self.sim = TradeSimulator()
                self._validate_trade_inputs = validate_trade_inputs
            except Exception:
                pass

            main = QVBoxLayout(self)
            main.setSpacing(14)
            main.setContentsMargins(20, 20, 20, 20)

            self.stack = QStackedWidget()
            self.step1 = self._create_step1()
            self.step2 = self._create_step2()
            self.step3 = self._create_step3()
            self.step4 = self._create_step4()
            self.step5 = self._create_step5()
            self.stack.addWidget(self.step1)
            self.stack.addWidget(self.step2)
            self.stack.addWidget(self.step3)
            self.stack.addWidget(self.step4)
            self.stack.addWidget(self.step5)
            main.addWidget(self.stack)

            self._show_step(0)

        def _title_lbl(self, text):
            lbl = QLabel(text)
            lbl.setStyleSheet("color: #00ffcc; font-size: 22px; font-weight: bold;")
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            return lbl

        def _create_step1(self):
            from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton, QLabel
            from PyQt6.QtCore import Qt

            w = QWidget()
            v = QVBoxLayout(w)
            v.setSpacing(16)
            v.setContentsMargins(20, 20, 20, 20)

            v.addWidget(self._title_lbl("Step 1 of 5 — Symbol"))

            self.sym_input = QLineEdit()
            self.sym_input.setPlaceholderText("SPX, AAPL, NVDA...")
            self.sym_input.setStyleSheet("font-size: 16px; padding: 8px;")
            v.addWidget(QLabel("Ticker Symbol"))
            v.addWidget(self.sym_input)

            fetch_row = QHBoxLayout()
            self.fetch_btn = QPushButton("↻ Fetch Price")
            self.fetch_btn.setStyleSheet("font-size: 14px; padding: 10px 20px;")
            self.fetch_btn.clicked.connect(self._on_fetch_price)
            fetch_row.addWidget(self.fetch_btn)
            fetch_row.addStretch()
            v.addLayout(fetch_row)

            self.price_lbl = QLabel("Enter a symbol and fetch price to continue")
            self.price_lbl.setStyleSheet("color: #555577; font-size: 13px;")
            v.addWidget(self.price_lbl)

            v.addStretch()

            nav = QHBoxLayout()
            self.s1_back = QPushButton("Back")
            self.s1_back.setVisible(False)
            nav.addWidget(self.s1_back)
            nav.addStretch()
            self.s1_next = QPushButton("Next →")
            self.s1_next.setEnabled(False)
            self.s1_next.clicked.connect(lambda: self._show_step(1))
            nav.addWidget(self.s1_next)
            v.addLayout(nav)

            return w

        def _on_fetch_price(self):
            sym = self.sym_input.text().strip().upper()
            if not sym:
                self.price_lbl.setText("Please enter a symbol first.")
                self.price_lbl.setStyleSheet("color: #ff4444; font-size: 13px;")
                return
            try:
                import yfinance as yf
                hist = yf.Ticker(sym).history(period="1d", interval="5m")
                if not hist.empty:
                    price = float(hist["Close"].iloc[-1])
                    self._data["ticker"] = sym
                    self._data["entry_underlying"] = price
                    self.price_lbl.setText(f"Last Close: ${price:.2f}")
                    self.price_lbl.setStyleSheet("color: #00ff88; font-size: 18px; font-weight: bold;")
                    self.s1_next.setEnabled(True)
                else:
                    self.price_lbl.setText("No price data found.")
                    self.price_lbl.setStyleSheet("color: #ff4444; font-size: 13px;")
            except Exception as e:
                self.price_lbl.setText(f"Error: {e}")
                self.price_lbl.setStyleSheet("color: #ff4444; font-size: 13px;")

        def _create_step2(self):
            from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QGridLayout, QPushButton
            from PyQt6.QtCore import Qt

            w = QWidget()
            v = QVBoxLayout(w)
            v.setSpacing(16)
            v.setContentsMargins(20, 20, 20, 20)

            v.addWidget(self._title_lbl("Step 2 of 5 — Strategy"))

            grid = QGridLayout()
            grid.setSpacing(12)
            self._strategy_cards = {}

            for i, name in enumerate(self.STRATEGIES):
                meta = self.STRATEGY_META[name]
                card = self._StrategyCard(name, meta["desc"], meta["color"])
                card.setProperty("strategy_name", name)
                card.clicked.connect(self._on_strategy_selected)
                self._strategy_cards[name] = card
                grid.addWidget(card, i // 2, i % 2)

            v.addLayout(grid)
            v.addStretch()

            nav = QHBoxLayout()
            self.s2_back = QPushButton("← Back")
            self.s2_back.clicked.connect(lambda: self._show_step(0))
            nav.addWidget(self.s2_back)
            nav.addStretch()
            self.s2_next = QPushButton("Next →")
            self.s2_next.setEnabled(False)
            self.s2_next.clicked.connect(lambda: self._show_step(2))
            nav.addWidget(self.s2_next)
            v.addLayout(nav)

            return w

        def _on_strategy_selected(self):
            sender = self.sender()
            name = sender.property("strategy_name")
            for card in self._strategy_cards.values():
                card.set_selected(card == sender)
            self._data["strategy"] = name
            self._data["side"] = self.STRATEGY_META[name]["side"]
            self.s2_next.setEnabled(True)

        def _create_step3(self):
            from PyQt6.QtWidgets import (
                QVBoxLayout, QHBoxLayout, QFormLayout, QLineEdit,
                QSpinBox, QDateEdit, QPushButton, QLabel, QGroupBox
            )
            from PyQt6.QtCore import Qt, QDate

            w = QWidget()
            v = QVBoxLayout(w)
            v.setSpacing(14)
            v.setContentsMargins(20, 20, 20, 20)

            v.addWidget(self._title_lbl("Step 3 of 5 — Configure"))

            self.config_form = QFormLayout()
            self.config_form.setSpacing(10)

            self.fld_short_put = QLineEdit()
            self.fld_short_put.setPlaceholderText("e.g. 180")
            self.fld_short_put.setToolTip("The put you SELL (closer to current price)")
            self.fld_long_put = QLineEdit()
            self.fld_long_put.setPlaceholderText("e.g. 175")
            self.fld_long_put.setToolTip("The put you BUY (further away, your insurance)")
            self.fld_short_call = QLineEdit()
            self.fld_short_call.setPlaceholderText("e.g. 190")
            self.fld_short_call.setToolTip("The call you SELL (closer to current price)")
            self.fld_long_call = QLineEdit()
            self.fld_long_call.setPlaceholderText("e.g. 195")
            self.fld_long_call.setToolTip("The call you BUY (further away, your insurance)")

            self.fld_credit = QLineEdit()
            self.fld_credit.setPlaceholderText("1.25")
            self.fld_credit.setToolTip("Credit received per contract (spreads) or Debit paid per contract (longs)")
            self.fld_qty = QSpinBox()
            self.fld_qty.setRange(1, 100)
            self.fld_qty.setValue(1)
            self.fld_qty.setToolTip("Number of contracts")

            self.fld_exp = QDateEdit()
            self.fld_exp.setCalendarPopup(True)
            self.fld_exp.setDate(QDate.currentDate().addDays(35))
            self.fld_exp.setToolTip("Expiration date (30-45 DTE ideal for credit spreads)")

            self.config_widgets = {
                "short_put": ("Short Put Strike", self.fld_short_put),
                "long_put": ("Long Put Strike", self.fld_long_put),
                "short_call": ("Short Call Strike", self.fld_short_call),
                "long_call": ("Long Call Strike", self.fld_long_call),
                "credit": ("Credit / Debit ($)", self.fld_credit),
                "qty": ("Quantity", self.fld_qty),
                "exp": ("Expiration", self.fld_exp),
            }

            for key, (label, widget) in self.config_widgets.items():
                self.config_form.addRow(label, widget)

            v.addLayout(self.config_form)

            self.pl_box = QGroupBox("Live P&L Calculation")
            self.pl_box.setStyleSheet("QGroupBox { color: #00ff88; border: 1px solid #1a1a3a; }")
            pl_layout = QVBoxLayout()
            self.pl_labels = {
                "max_profit": QLabel("Max Profit: —"),
                "max_loss": QLabel("Max Loss: —"),
                "breakeven": QLabel("Breakeven: —"),
                "profit_target": QLabel("Profit Target (50%): —"),
                "stop_loss": QLabel("Stop Loss: —"),
            }
            for lbl in self.pl_labels.values():
                lbl.setStyleSheet("color: #cccccc; font-size: 12px;")
                pl_layout.addWidget(lbl)
            self.pl_box.setLayout(pl_layout)
            v.addWidget(self.pl_box)

            for widget in [self.fld_short_put, self.fld_long_put, self.fld_short_call, self.fld_long_call, self.fld_credit]:
                widget.textChanged.connect(self._update_step3)
            self.fld_qty.valueChanged.connect(self._update_step3)
            self.fld_exp.dateChanged.connect(self._update_step3)

            v.addStretch()

            nav = QHBoxLayout()
            self.s3_back = QPushButton("← Back")
            self.s3_back.clicked.connect(lambda: self._show_step(1))
            nav.addWidget(self.s3_back)
            nav.addStretch()
            self.s3_next = QPushButton("Next →")
            self.s3_next.setEnabled(False)
            self.s3_next.clicked.connect(self._on_step3_next)
            nav.addWidget(self.s3_next)
            v.addLayout(nav)

            return w

        def _update_step3(self):
            strategy = self._data.get("strategy", "")
            meta = self.STRATEGY_META.get(strategy, {})
            fields = [f[0] for f in meta.get("fields", [])]

            for key, (label, widget) in self.config_widgets.items():
                row_visible = key in fields or key in ("credit", "qty", "exp")
                lbl_widget = self.config_form.labelForField(widget)
                if lbl_widget:
                    lbl_widget.setVisible(row_visible)
                widget.setVisible(row_visible)
                if key in fields:
                    for fk, fl in meta["fields"]:
                        if fk == key and lbl_widget:
                            lbl_widget.setText(fl)
                if key == "credit":
                    is_debit = meta.get("side") == "DEBIT"
                    if lbl_widget:
                        lbl_widget.setText("Debit ($)" if is_debit else "Credit ($)")

            try:
                credit = float(self.fld_credit.text()) if self.fld_credit.text() else 0.0
                qty = self.fld_qty.value()
                sp = float(self.fld_short_put.text()) if self.fld_short_put.isVisible() and self.fld_short_put.text() else None
                lp = float(self.fld_long_put.text()) if self.fld_long_put.isVisible() and self.fld_long_put.text() else None
                sc = float(self.fld_short_call.text()) if self.fld_short_call.isVisible() and self.fld_short_call.text() else None
                lc = float(self.fld_long_call.text()) if self.fld_long_call.isVisible() and self.fld_long_call.text() else None

                if strategy in ("Bull Put Spread", "Bear Call Spread", "Iron Condor"):
                    width = 0
                    if strategy == "Bull Put Spread" and sp is not None and lp is not None:
                        width = abs(sp - lp)
                        be = f"{sp - credit:.2f}"
                    elif strategy == "Bear Call Spread" and sc is not None and lc is not None:
                        width = abs(lc - sc)
                        be = f"{sc + credit:.2f}"
                    elif strategy == "Iron Condor" and all(x is not None for x in (sp, lp, sc, lc)):
                        put_width = abs(sp - lp)
                        call_width = abs(lc - sc)
                        width = min(put_width, call_width)
                        be = f"{sp - credit:.2f} / {sc + credit:.2f}"
                    else:
                        be = "N/A"
                    max_profit = credit * 100 * qty
                    max_loss = (width * 100 - credit * 100) * qty if width else 0
                    self.pl_labels["max_profit"].setText(f"Max Profit: ${max_profit:.2f}")
                    self.pl_labels["max_loss"].setText(f"Max Loss: ${max_loss:.2f}")
                    self.pl_labels["breakeven"].setText(f"Breakeven: {be}")
                    self.pl_labels["profit_target"].setText(f"Profit Target (50%): ${max_profit * 0.5:.2f}")
                    self.pl_labels["stop_loss"].setText(f"Stop Loss: ${max_loss:.2f} (2× credit)")

                elif strategy == "Long Call":
                    strike = lc
                    cost = credit * 100 * qty
                    be = f"{(strike + credit):.2f}" if strike is not None else "N/A"
                    self.pl_labels["max_profit"].setText("Max Profit: Unlimited")
                    self.pl_labels["max_loss"].setText(f"Max Loss: ${cost:.2f}")
                    self.pl_labels["breakeven"].setText(f"Breakeven: {be}")
                    self.pl_labels["profit_target"].setText("Profit Target (50%): —")
                    self.pl_labels["stop_loss"].setText("Stop Loss: —")

                elif strategy == "Long Put":
                    strike = lp
                    cost = credit * 100 * qty
                    be = f"{(strike - credit):.2f}" if strike is not None else "N/A"
                    self.pl_labels["max_profit"].setText("Max Profit: Unlimited")
                    self.pl_labels["max_loss"].setText(f"Max Loss: ${cost:.2f}")
                    self.pl_labels["breakeven"].setText(f"Breakeven: {be}")
                    self.pl_labels["profit_target"].setText("Profit Target (50%): —")
                    self.pl_labels["stop_loss"].setText("Stop Loss: —")

                elif strategy == "Calendar Spread":
                    cost = credit * 100 * qty
                    self.pl_labels["max_profit"].setText("Max Profit: Varies (time decay)")
                    self.pl_labels["max_loss"].setText(f"Max Loss: ${cost:.2f}")
                    self.pl_labels["breakeven"].setText("Breakeven: Varies")
                    self.pl_labels["profit_target"].setText("Profit Target (50%): —")
                    self.pl_labels["stop_loss"].setText("Stop Loss: —")

                elif strategy == "Long Strangle":
                    cost = credit * 100 * qty
                    be_low = f"{sp - credit:.2f}" if sp is not None else "N/A"
                    be_high = f"{sc + credit:.2f}" if sc is not None else "N/A"
                    self.pl_labels["max_profit"].setText("Max Profit: Unlimited")
                    self.pl_labels["max_loss"].setText(f"Max Loss: ${cost:.2f}")
                    self.pl_labels["breakeven"].setText(f"Breakeven: {be_low} / {be_high}")
                    self.pl_labels["profit_target"].setText("Profit Target (50%): —")
                    self.pl_labels["stop_loss"].setText("Stop Loss: —")

            except Exception:
                for lbl in self.pl_labels.values():
                    prefix = lbl.text().split(":")[0]
                    lbl.setText(f"{prefix}: —")

            valid = self._step3_is_valid()
            self.s3_next.setEnabled(valid)

        def _step3_is_valid(self):
            strategy = self._data.get("strategy", "")
            meta = self.STRATEGY_META.get(strategy, {})
            fields = [f[0] for f in meta.get("fields", [])]

            for key in fields:
                if key in self.config_widgets:
                    widget = self.config_widgets[key][1]
                    val = widget.text().strip()
                    if not val:
                        return False
                    try:
                        if float(val) <= 0:
                            return False
                    except ValueError:
                        return False

            credit = self.fld_credit.text().strip()
            if not credit:
                return False
            try:
                if float(credit) <= 0:
                    return False
            except ValueError:
                return False

            exp = self.fld_exp.date().toString("yyyy-MM-dd")
            dte = (datetime.strptime(exp, "%Y-%m-%d") - datetime.now()).days
            if dte < 1:
                return False

            return True

        def _on_step3_next(self):
            strategy = self._data.get("strategy", "")
            meta = self.STRATEGY_META.get(strategy, {})
            fields = [f[0] for f in meta.get("fields", [])]

            for key in fields:
                if key in self.config_widgets:
                    val = self.config_widgets[key][1].text().strip()
                    self._data[key] = float(val) if val else None

            self._data["entry_credit"] = float(self.fld_credit.text()) if self.fld_credit.text() else 0.0
            self._data["quantity"] = self.fld_qty.value()
            exp = self.fld_exp.date().toString("yyyy-MM-dd")
            self._data["expiration_date"] = exp
            dte = (datetime.strptime(exp, "%Y-%m-%d") - datetime.now()).days
            self._data["dte_at_entry"] = max(1, dte)

            if strategy == "Long Strangle":
                ok, err = self._validate_long_strangle()
            else:
                vdata = dict(self._data)
                vdata["entry_underlying"] = self._data.get("entry_underlying", 0.0)
                if self._validate_trade_inputs:
                    ok, err = self._validate_trade_inputs(vdata)
                else:
                    ok, err = True, ""

            if not ok:
                QMessageBox.warning(self, "Validation Error", err)
                return

            self._update_step4()
            self._show_step(3)

        def _validate_long_strangle(self):
            ticker = self._data.get("ticker", "")
            if not ticker:
                return False, "Ticker is required."
            sp = self._data.get("short_put")
            sc = self._data.get("short_call")
            if sp is None or sc is None:
                return False, "Long Strangle requires both a put strike and a call strike."
            if sp <= 0 or sc <= 0:
                return False, "Strikes must be positive."
            credit = self._data.get("entry_credit", 0.0)
            if credit <= 0:
                return False, "Debit must be greater than 0."
            qty = self._data.get("quantity", 0)
            if qty < 1:
                return False, "Quantity must be at least 1."
            exp = self._data.get("expiration_date", "")
            try:
                exp_dt = datetime.strptime(exp, "%Y-%m-%d")
                if exp_dt.date() < datetime.now().date():
                    return False, "Expiration must be in the future."
            except Exception:
                return False, "Invalid expiration date."
            dte = (exp_dt - datetime.now()).days
            if dte < 1 or dte > 90:
                return False, "DTE must be between 1 and 90 days."
            return True, ""

        def _create_step4(self):
            from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QTextEdit, QPushButton

            w = QWidget()
            v = QVBoxLayout(w)
            v.setSpacing(16)
            v.setContentsMargins(20, 20, 20, 20)

            v.addWidget(self._title_lbl("Step 4 of 5 — Review Order"))

            self.review_text = QTextEdit()
            self.review_text.setReadOnly(True)
            self.review_text.setStyleSheet("""
                QTextEdit {
                    background: #0f0f24; color: #cccccc; border: 2px dashed #1a1a3a;
                    font-family: Consolas; font-size: 13px; padding: 12px;
                }
            """)
            v.addWidget(self.review_text)

            submit_row = QHBoxLayout()
            submit_row.addStretch()
            self.submit_btn = QPushButton("✅ SUBMIT TRADE")
            self.submit_btn.setStyleSheet(
                "background: #1a3a1a; color: #00ff88; border: 2px solid #00ff88; padding: 14px 28px; font-size: 16px; font-weight: bold;"
            )
            self.submit_btn.clicked.connect(self._submit_trade)
            submit_row.addWidget(self.submit_btn)
            v.addLayout(submit_row)

            v.addStretch()

            nav = QHBoxLayout()
            self.s4_back = QPushButton("← Back")
            self.s4_back.clicked.connect(lambda: self._show_step(2))
            nav.addWidget(self.s4_back)
            nav.addStretch()
            v.addLayout(nav)

            return w

        def _update_step4(self):
            d = self._data
            strategy = d.get("strategy", "")
            ticker = d.get("ticker", "")
            credit = d.get("entry_credit", 0.0)
            qty = d.get("quantity", 1)
            exp = d.get("expiration_date", "")
            dte = d.get("dte_at_entry", 0)
            sp = d.get("short_put")
            lp = d.get("long_put")
            sc = d.get("short_call")
            lc = d.get("long_call")

            lines = [
                "═══════════════════════════════════════",
                "  JARVIS SIMULATED TRADE TICKET",
                "═══════════════════════════════════════",
                f"Symbol:        {ticker}",
                f"Strategy:      {strategy}",
                f"Side:          {d.get('side', '')}",
            ]

            if strategy == "Bull Put Spread" and sp is not None and lp is not None:
                lines.append(f"Short Put:     {sp:.2f}")
                lines.append(f"Long Put:      {lp:.2f}")
            elif strategy == "Bear Call Spread" and sc is not None and lc is not None:
                lines.append(f"Short Call:    {sc:.2f}")
                lines.append(f"Long Call:     {lc:.2f}")
            elif strategy == "Iron Condor":
                if sp is not None:
                    lines.append(f"Short Put:     {sp:.2f}")
                if lp is not None:
                    lines.append(f"Long Put:      {lp:.2f}")
                if sc is not None:
                    lines.append(f"Short Call:    {sc:.2f}")
                if lc is not None:
                    lines.append(f"Long Call:     {lc:.2f}")
            elif strategy == "Long Call" and lc is not None:
                lines.append(f"Long Call:     {lc:.2f}")
            elif strategy == "Long Put" and lp is not None:
                lines.append(f"Long Put:      {lp:.2f}")
            elif strategy == "Calendar Spread" and sc is not None:
                lines.append(f"Strike:        {sc:.2f}")
            elif strategy == "Long Strangle":
                if sp is not None:
                    lines.append(f"Put Strike:    {sp:.2f}")
                if sc is not None:
                    lines.append(f"Call Strike:   {sc:.2f}")

            is_credit = d.get("side") == "CREDIT"
            lines.append(f"{'Credit' if is_credit else 'Debit'}:        ${credit:.2f} per contract")
            lines.append(f"Quantity:      {qty} contract{'s' if qty != 1 else ''}")
            lines.append(f"Expiration:    {exp} ({dte} DTE)")
            lines.append("───────────────────────────────────────")

            if strategy in ("Bull Put Spread", "Bear Call Spread", "Iron Condor"):
                width = 0
                if strategy == "Bull Put Spread" and sp is not None and lp is not None:
                    width = abs(sp - lp)
                    be = f"{sp - credit:.2f}"
                elif strategy == "Bear Call Spread" and sc is not None and lc is not None:
                    width = abs(lc - sc)
                    be = f"{sc + credit:.2f}"
                elif strategy == "Iron Condor" and all(x is not None for x in (sp, lp, sc, lc)):
                    put_width = abs(sp - lp)
                    call_width = abs(lc - sc)
                    width = min(put_width, call_width)
                    be = f"{sp - credit:.2f} / {sc + credit:.2f}"
                else:
                    be = "N/A"
                max_profit = credit * 100 * qty
                max_loss = (width * 100 - credit * 100) * qty if width else 0
                lines.append(f"Max Profit:    ${max_profit:.2f}")
                lines.append(f"Max Loss:      ${max_loss:.2f}")
                lines.append(f"Breakeven:     {be}")
                lines.append(f"Profit Target: ${max_profit * 0.5:.2f} (50%)")
                lines.append(f"Stop Loss:     ${max_loss:.2f} (2× credit)")

            elif strategy in ("Long Call", "Long Put"):
                strike = lc if strategy == "Long Call" else lp
                cost = credit * 100 * qty
                be = f"{(strike + credit):.2f}" if (strategy == "Long Call" and strike is not None) else (f"{(strike - credit):.2f}" if strike is not None else "N/A")
                lines.append(f"Max Profit:    Unlimited")
                lines.append(f"Max Loss:      ${cost:.2f}")
                lines.append(f"Breakeven:     {be}")

            elif strategy == "Calendar Spread":
                cost = credit * 100 * qty
                lines.append(f"Max Profit:    Varies")
                lines.append(f"Max Loss:      ${cost:.2f}")
                lines.append(f"Breakeven:     Varies")

            elif strategy == "Long Strangle":
                cost = credit * 100 * qty
                be_low = f"{sp - credit:.2f}" if sp is not None else "N/A"
                be_high = f"{sc + credit:.2f}" if sc is not None else "N/A"
                lines.append(f"Max Profit:    Unlimited")
                lines.append(f"Max Loss:      ${cost:.2f}")
                lines.append(f"Breakeven:     {be_low} / {be_high}")

            lines.append("───────────────────────────────────────")
            lines.append("⚠️  This is a SIMULATED trade. No real money.")
            lines.append("═══════════════════════════════════════")

            self.review_text.setText("\n".join(lines))

        def _create_step5(self):
            from PyQt6.QtWidgets import QVBoxLayout, QHBoxLayout, QPushButton, QLabel

            w = QWidget()
            v = QVBoxLayout(w)
            v.setSpacing(20)
            v.setContentsMargins(20, 20, 20, 20)

            v.addWidget(self._title_lbl("Step 5 of 5 — Confirmed"))

            self.confirm_icon = QLabel("✅")
            self.confirm_icon.setStyleSheet("font-size: 64px;")
            self.confirm_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            v.addWidget(self.confirm_icon)

            self.confirm_title = QLabel("Trade Submitted!")
            self.confirm_title.setStyleSheet("color: #00ff88; font-size: 24px; font-weight: bold;")
            self.confirm_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            v.addWidget(self.confirm_title)

            self.confirm_id = QLabel("Trade ID: —")
            self.confirm_id.setStyleSheet("color: #8888aa; font-size: 14px;")
            self.confirm_id.setAlignment(Qt.AlignmentFlag.AlignCenter)
            v.addWidget(self.confirm_id)

            self.confirm_summary = QLabel("")
            self.confirm_summary.setStyleSheet("color: #cccccc; font-size: 14px;")
            self.confirm_summary.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.confirm_summary.setWordWrap(True)
            v.addWidget(self.confirm_summary)

            v.addStretch()

            btn_row = QHBoxLayout()
            self.portfolio_btn = QPushButton("📁 Open Portfolio")
            self.portfolio_btn.clicked.connect(self._open_portfolio)
            btn_row.addWidget(self.portfolio_btn)

            self.another_btn = QPushButton("➕ Enter Another Trade")
            self.another_btn.clicked.connect(self._reset_wizard)
            btn_row.addWidget(self.another_btn)
            v.addLayout(btn_row)

            close_row = QHBoxLayout()
            close_row.addStretch()
            self.close_btn = QPushButton("Close")
            self.close_btn.clicked.connect(self.accept)
            close_row.addWidget(self.close_btn)
            v.addLayout(close_row)

            return w

        def _show_step(self, index):
            self.stack.setCurrentIndex(index)
            if index == 2:
                self._update_step3_fields()

        def _update_step3_fields(self):
            strategy = self._data.get("strategy", "")
            meta = self.STRATEGY_META.get(strategy, {})
            fields = [f[0] for f in meta.get("fields", [])]
            for key, (label, widget) in self.config_widgets.items():
                row_visible = key in fields or key in ("credit", "qty", "exp")
                lbl_widget = self.config_form.labelForField(widget)
                if lbl_widget:
                    lbl_widget.setVisible(row_visible)
                widget.setVisible(row_visible)
                if key in fields:
                    for fk, fl in meta["fields"]:
                        if fk == key and lbl_widget:
                            lbl_widget.setText(fl)
                if key == "credit":
                    is_debit = meta.get("side") == "DEBIT"
                    if lbl_widget:
                        lbl_widget.setText("Debit ($)" if is_debit else "Credit ($)")
            self._update_step3()

        def _submit_trade(self):
            try:
                from modules.jarvis_options_trade_simulator import SimulatedTrade
                from PyQt6.QtWidgets import QMessageBox

                if not self.sim:
                    QMessageBox.critical(self, "Error", "Trade simulator not loaded.")
                    return

                d = self._data
                trade = SimulatedTrade(
                    id="",
                    ticker=d["ticker"],
                    strategy=d["strategy"],
                    side=d.get("side", "CREDIT"),
                    short_put=d.get("short_put"),
                    long_put=d.get("long_put"),
                    short_call=d.get("short_call"),
                    long_call=d.get("long_call"),
                    entry_credit=d["entry_credit"],
                    quantity=d["quantity"],
                    entry_date=datetime.now().isoformat(),
                    expiration_date=d["expiration_date"],
                    entry_underlying=d.get("entry_underlying", 0.0),
                    dte_at_entry=d["dte_at_entry"],
                    status="OPEN",
                    close_date=None,
                    close_credit=None,
                    profit_loss=None,
                    profit_loss_pct=None,
                    notes="",
                    is_stock=d["ticker"] not in ("SPX", "NDX", "RUT", "VIX", "XSP"),
                )
                tid = self.sim.add_trade(trade)
                self._data["trade_id"] = tid

                self.confirm_id.setText(f"Trade ID: {tid}")
                mp = 0
                strategy = d["strategy"]
                credit = d["entry_credit"]
                qty = d["quantity"]
                sp = d.get("short_put")
                lp = d.get("long_put")
                sc = d.get("short_call")
                lc = d.get("long_call")
                if strategy in ("Bull Put Spread", "Bear Call Spread", "Iron Condor"):
                    width = 0
                    if strategy == "Bull Put Spread" and sp and lp:
                        width = abs(sp - lp)
                    elif strategy == "Bear Call Spread" and sc and lc:
                        width = abs(lc - sc)
                    elif strategy == "Iron Condor" and sp and lp and sc and lc:
                        width = min(abs(sp - lp), abs(lc - sc))
                    mp = credit * 100 * qty
                    ml = (width * 100 - credit * 100) * qty if width else 0
                    summary = f"{d['ticker']} {strategy}\nMax Profit: ${mp:.2f}  |  Max Loss: ${ml:.2f}"
                elif strategy in ("Long Call", "Long Put", "Long Strangle"):
                    cost = credit * 100 * qty
                    summary = f"{d['ticker']} {strategy}\nMax Loss: ${cost:.2f}  |  Max Profit: Unlimited"
                else:
                    cost = credit * 100 * qty
                    summary = f"{d['ticker']} {strategy}\nMax Loss: ${cost:.2f}"
                self.confirm_summary.setText(summary)

                self._show_step(4)
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to submit trade:\n{e}")

        def _open_portfolio(self):
            dlg = TradePortfolioDialog(self.parent())
            dlg.show()
            self.accept()

        def _reset_wizard(self):
            from PyQt6.QtCore import QDate
            self._data = {}
            self.sym_input.clear()
            self.price_lbl.setText("Enter a symbol and fetch price to continue")
            self.price_lbl.setStyleSheet("color: #555577; font-size: 13px;")
            self.s1_next.setEnabled(False)
            for card in self._strategy_cards.values():
                card.set_selected(False)
            self.s2_next.setEnabled(False)
            for widget in [self.fld_short_put, self.fld_long_put, self.fld_short_call, self.fld_long_call, self.fld_credit]:
                widget.clear()
            self.fld_qty.setValue(1)
            self.fld_exp.setDate(QDate.currentDate().addDays(35))
            self._show_step(0)

    class _RiskGauge(QWidget):
        """Visual price-to-strike gauge for training."""

        def __init__(self, trade, parent=None):
            super().__init__(parent)
            self.trade = trade
            self.current_price = trade.entry_underlying
            self.setMinimumHeight(70)
            self.setMaximumHeight(70)

        def set_price(self, price: float):
            self.current_price = price
            self.update()

        def paintEvent(self, event):
            from PyQt6.QtGui import QPainter, QColor, QPen, QFont
            from PyQt6.QtCore import Qt

            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            w, h = self.width(), self.height()
            margin = 10
            bar_y = h // 2
            bar_h = 16

            # Determine range
            prices = [self.trade.entry_underlying]
            for s in (self.trade.short_put, self.trade.long_put, self.trade.short_call, self.trade.long_call):
                if s is not None and s > 0:
                    prices.append(s)
            if not prices:
                prices = [self.current_price * 0.9, self.current_price * 1.1]
            min_p, max_p = min(prices), max(prices)
            pad = (max_p - min_p) * 0.15 if max_p != min_p else max_p * 0.1
            min_p -= pad
            max_p += pad
            if max_p == min_p:
                max_p = min_p + 1

            def _x(val: float) -> int:
                return margin + int((val - min_p) / (max_p - min_p) * (w - 2 * margin))

            # Draw zones
            if self.trade.strategy == "Bull Put Spread" and self.trade.short_put and self.trade.long_put:
                sp, lp = self.trade.short_put, self.trade.long_put
                # Safe (above sp)
                painter.fillRect(_x(sp), bar_y - bar_h // 2, w - margin - _x(sp), bar_h, QColor("#1a4a1a"))
                # Danger (between)
                painter.fillRect(_x(lp), bar_y - bar_h // 2, _x(sp) - _x(lp), bar_h, QColor("#4a3a1a"))
                # Loss (below lp)
                painter.fillRect(margin, bar_y - bar_h // 2, _x(lp) - margin, bar_h, QColor("#4a1a1a"))
                # Strike labels
                painter.setPen(QPen(QColor("#cccccc")))
                painter.setFont(QFont("Consolas", 8))
                painter.drawText(_x(lp) - 20, bar_y + bar_h + 14, f"LP {lp:.1f}")
                painter.drawText(_x(sp) - 20, bar_y + bar_h + 14, f"SP {sp:.1f}")

            elif self.trade.strategy == "Bear Call Spread" and self.trade.short_call and self.trade.long_call:
                sc, lc = self.trade.short_call, self.trade.long_call
                painter.fillRect(margin, bar_y - bar_h // 2, _x(sc) - margin, bar_h, QColor("#1a4a1a"))
                painter.fillRect(_x(sc), bar_y - bar_h // 2, _x(lc) - _x(sc), bar_h, QColor("#4a3a1a"))
                painter.fillRect(_x(lc), bar_y - bar_h // 2, w - margin - _x(lc), bar_h, QColor("#4a1a1a"))
                painter.setPen(QPen(QColor("#cccccc")))
                painter.setFont(QFont("Consolas", 8))
                painter.drawText(_x(sc) - 20, bar_y + bar_h + 14, f"SC {sc:.1f}")
                painter.drawText(_x(lc) - 20, bar_y + bar_h + 14, f"LC {lc:.1f}")

            elif self.trade.strategy == "Iron Condor":
                sp, lp, sc, lc = self.trade.short_put, self.trade.long_put, self.trade.short_call, self.trade.long_call
                if sp and lp:
                    painter.fillRect(margin, bar_y - bar_h // 2, _x(lp) - margin, bar_h, QColor("#4a1a1a"))
                    painter.fillRect(_x(lp), bar_y - bar_h // 2, _x(sp) - _x(lp), bar_h, QColor("#4a3a1a"))
                if sc and lc:
                    painter.fillRect(_x(sc), bar_y - bar_h // 2, _x(lc) - _x(sc), bar_h, QColor("#4a3a1a"))
                    painter.fillRect(_x(lc), bar_y - bar_h // 2, w - margin - _x(lc), bar_h, QColor("#4a1a1a"))
                safe_left = _x(sp) if sp else margin
                safe_right = _x(sc) if sc else w - margin
                painter.fillRect(safe_left, bar_y - bar_h // 2, safe_right - safe_left, bar_h, QColor("#1a4a1a"))
                painter.setPen(QPen(QColor("#cccccc")))
                painter.setFont(QFont("Consolas", 8))
                if lp: painter.drawText(_x(lp) - 20, bar_y + bar_h + 14, f"LP {lp:.1f}")
                if sp: painter.drawText(_x(sp) - 20, bar_y + bar_h + 14, f"SP {sp:.1f}")
                if sc: painter.drawText(_x(sc) - 20, bar_y + bar_h + 14, f"SC {sc:.1f}")
                if lc: painter.drawText(_x(lc) - 20, bar_y + bar_h + 14, f"LC {lc:.1f}")

            elif self.trade.strategy in ("Long Call", "Long Put"):
                strike = self.trade.long_call or self.trade.long_put or 0.0
                if self.trade.strategy == "Long Call":
                    painter.fillRect(margin, bar_y - bar_h // 2, _x(strike) - margin, bar_h, QColor("#4a1a1a"))
                    painter.fillRect(_x(strike), bar_y - bar_h // 2, w - margin - _x(strike), bar_h, QColor("#1a4a1a"))
                else:
                    painter.fillRect(margin, bar_y - bar_h // 2, _x(strike) - margin, bar_h, QColor("#1a4a1a"))
                    painter.fillRect(_x(strike), bar_y - bar_h // 2, w - margin - _x(strike), bar_h, QColor("#4a1a1a"))
                painter.setPen(QPen(QColor("#cccccc")))
                painter.setFont(QFont("Consolas", 8))
                painter.drawText(_x(strike) - 20, bar_y + bar_h + 14, f"Strike {strike:.1f}")

            else:
                painter.fillRect(margin, bar_y - bar_h // 2, w - 2 * margin, bar_h, QColor("#1a1a3a"))

            # Draw border
            painter.setPen(QPen(QColor("#555577"), 1))
            painter.drawRect(margin, bar_y - bar_h // 2, w - 2 * margin, bar_h)

            # Draw current price marker
            cx = _x(self.current_price)
            cx = max(margin, min(w - margin, cx))
            painter.setPen(QPen(QColor("#00ffcc"), 2))
            painter.drawLine(cx, bar_y - bar_h // 2 - 8, cx, bar_y + bar_h // 2 + 8)
            painter.setPen(QPen(QColor("#00ffcc")))
            painter.setFont(QFont("Consolas", 9, QFont.Weight.Bold))
            painter.drawText(cx - 30, bar_y - bar_h // 2 - 10, 60, 12, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, f"${self.current_price:.2f}")

            painter.end()


    class TradeDetailDialog(QDialog):
        """Detailed real-time / simulated trade view for training."""

        def __init__(self, trade, simulator, price_source_func, parent=None):
            super().__init__(parent)
            self.trade = trade
            self.sim = simulator
            self._price_source = price_source_func  # callable -> (price, is_simulated)
            self.setWindowTitle(f"JARVIS — Trade Detail: {trade.ticker}")
            self.setMinimumSize(650, 580)
            self.setStyleSheet("""
                QDialog { background: #0a0a1a; }
                QLabel { color: #cccccc; font-family: Consolas; font-size: 12px; }
                QPushButton {
                    background: #1a1a3a; color: #ff4444; border: 1px solid #1a1a3a;
                    padding: 6px 14px; font-family: Consolas; font-size: 12px;
                }
                QPushButton:hover { background: #3a1a1a; }
                QTextEdit {
                    background: #0f0f24; color: #aaaaaa; border: 1px solid #1a1a3a;
                    font-family: Consolas; font-size: 12px; padding: 8px;
                }
            """)

            from PyQt6.QtWidgets import (
                QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
                QTextEdit, QFrame, QMessageBox
            )
            from PyQt6.QtCore import Qt, QTimer

            main = QVBoxLayout(self)
            main.setSpacing(12)
            main.setContentsMargins(20, 20, 20, 20)

            # Header
            hdr = QLabel(f"📊 {trade.ticker} — {trade.strategy} ({trade.side})")
            hdr.setStyleSheet("color: #00ffcc; font-size: 18px; font-weight: bold;")
            main.addWidget(hdr)

            # Sub header
            self.sub_hdr = QLabel(f"Qty: {trade.quantity}  |  Entry: ${trade.entry_credit:.2f}  |  Entry Price: ${trade.entry_underlying:.2f}")
            self.sub_hdr.setStyleSheet("color: #8888aa; font-size: 12px;")
            main.addWidget(self.sub_hdr)

            # Metrics grid
            grid = QGridLayout()
            grid.setSpacing(10)

            def _make_lbl(text, color="#cccccc"):
                lbl = QLabel(text)
                lbl.setStyleSheet(f"color: {color}; font-family: Consolas; font-size: 13px; padding: 4px; background: #0f0f24; border: 1px solid #1a1a3a;")
                return lbl

            self.lbl_current_price = _make_lbl("—")
            self.lbl_pl = _make_lbl("—")
            self.lbl_pl_pct = _make_lbl("—")
            self.lbl_dte = _make_lbl("—")
            self.lbl_max_profit = _make_lbl("—")
            self.lbl_max_loss = _make_lbl("—")
            self.lbl_breakeven = _make_lbl("—")
            self.lbl_status = _make_lbl("—")

            grid.addWidget(QLabel("Current Price:"), 0, 0)
            grid.addWidget(self.lbl_current_price, 0, 1)
            grid.addWidget(QLabel("P&L:"), 0, 2)
            grid.addWidget(self.lbl_pl, 0, 3)
            grid.addWidget(QLabel("P&L %:"), 1, 0)
            grid.addWidget(self.lbl_pl_pct, 1, 1)
            grid.addWidget(QLabel("DTE Remaining:"), 1, 2)
            grid.addWidget(self.lbl_dte, 1, 3)
            grid.addWidget(QLabel("Max Profit:"), 2, 0)
            grid.addWidget(self.lbl_max_profit, 2, 1)
            grid.addWidget(QLabel("Max Loss:"), 2, 2)
            grid.addWidget(self.lbl_max_loss, 2, 3)
            grid.addWidget(QLabel("Breakeven:"), 3, 0)
            grid.addWidget(self.lbl_breakeven, 3, 1)
            grid.addWidget(QLabel("Status:"), 3, 2)
            grid.addWidget(self.lbl_status, 3, 3)

            main.addLayout(grid)

            # Risk gauge
            self.gauge = _RiskGauge(trade)
            main.addWidget(self.gauge)

            # Explanation box
            main.addWidget(QLabel("🧠 What's happening:"))
            self.explain_box = QTextEdit()
            self.explain_box.setReadOnly(True)
            self.explain_box.setMaximumHeight(120)
            main.addWidget(self.explain_box)

            # Buttons
            btn_row = QHBoxLayout()
            self.close_btn = QPushButton("💰 Close This Trade")
            self.close_btn.setStyleSheet("color: #ffaa00;")
            self.close_btn.clicked.connect(self._close_trade)

            self.refresh_btn = QPushButton("🔄 Refresh")
            self.refresh_btn.setStyleSheet("color: #00ffcc;")
            self.refresh_btn.clicked.connect(self._refresh)

            ok_btn = QPushButton("OK")
            ok_btn.setStyleSheet("color: #00ffcc;")
            ok_btn.clicked.connect(self.accept)

            btn_row.addWidget(self.close_btn)
            btn_row.addWidget(self.refresh_btn)
            btn_row.addStretch()
            btn_row.addWidget(ok_btn)
            main.addLayout(btn_row)

            self._refresh()

            # Auto-refresh every 2 seconds
            self.timer = QTimer(self)
            self.timer.timeout.connect(self._refresh)
            self.timer.start(2000)

        def _refresh(self):
            from PyQt6.QtCore import Qt
            try:
                from modules.jarvis_options_trade_simulator import calculate_current_pl, explain_trade_status
            except Exception:
                return

            price, is_sim = self._price_source()
            if price is None:
                price = self.trade.entry_underlying

            # Check if parent portfolio is simulating
            sim_day = 0
            simulating = False
            try:
                sim_day = getattr(self.parent(), '_sim_day', 0)
                simulating = getattr(self.parent(), '_simulating', False)
            except Exception:
                pass

            if simulating and sim_day > 0:
                from modules.jarvis_options_trade_simulator import _today
                from datetime import timedelta
                ref_date = _today() + timedelta(days=sim_day)
                pl_data = calculate_current_pl(self.trade, price, reference_date=ref_date)
            else:
                pl_data = calculate_current_pl(self.trade, price)
            pl_data["current_underlying"] = price  # inject for explain

            self.gauge.set_price(price)

            self.lbl_current_price.setText(f"${price:.2f}{' (SIM)' if is_sim else ''}")
            self.lbl_current_price.setStyleSheet("color: #00ffcc; font-family: Consolas; font-size: 13px; padding: 4px; background: #0f0f24; border: 1px solid #1a1a3a;")

            pl = pl_data.get("unrealized_pl", 0)
            pl_pct = pl_data.get("unrealized_pl_pct", 0)
            color = "#00ff88" if pl >= 0 else "#ff4444"
            self.lbl_pl.setText(f"${pl:+.0f}")
            self.lbl_pl.setStyleSheet(f"color: {color}; font-family: Consolas; font-size: 13px; padding: 4px; background: #0f0f24; border: 1px solid #1a1a3a;")
            self.lbl_pl_pct.setText(f"{pl_pct:+.1f}%")
            self.lbl_pl_pct.setStyleSheet(f"color: {color}; font-family: Consolas; font-size: 13px; padding: 4px; background: #0f0f24; border: 1px solid #1a1a3a;")

            self.lbl_dte.setText(str(pl_data.get("dte_remaining", "—")))
            self.lbl_max_profit.setText(f"${pl_data.get('max_profit', 0):.0f}")
            self.lbl_max_loss.setText(f"${pl_data.get('max_loss', 0):.0f}")
            self.lbl_breakeven.setText(f"${pl_data.get('breakeven', 0):.2f}")

            status = pl_data.get("status_text", "Open")
            self.lbl_status.setText(status)
            self.lbl_status.setStyleSheet(f"color: {color}; font-family: Consolas; font-size: 13px; padding: 4px; background: #0f0f24; border: 1px solid #1a1a3a;")

            explanation = explain_trade_status(self.trade, pl_data)
            self.explain_box.setPlainText(explanation)

        def _close_trade(self):
            from PyQt6.QtWidgets import QInputDialog
            try:
                credit, ok = QInputDialog.getDouble(
                    self, "Close Trade", "Credit to close (per contract):", 0.05, 0, 9999, 2
                )
                if ok and self.sim:
                    self.sim.close_trade(self.trade.id, credit)
                    self._refresh()
                    self.close_btn.setEnabled(False)
                    self.close_btn.setText("✅ Closed")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Close failed: {e}")

        def closeEvent(self, event):
            self.timer.stop()
            event.accept()


    class TradePortfolioDialog(QDialog):
        """Live portfolio tracker with P&L for all simulated trades.

        Includes **Simulation Mode** (fast-forward time with random price walks)
        and **Trade Detail** pop-ups for training.
        """

        # Speed presets: label -> milliseconds per simulated day
        SIM_SPEEDS = {
            "⚡ 0.5s = 1 day": 500,
            "1s = 1 day": 1000,
            "2s = 1 day": 2000,
            "5s = 1 day": 5000,
            "10s = 1 day": 10000,
        }

        def __init__(self, parent=None):
            super().__init__(parent)
            self.setWindowTitle("JARVIS — Trade Portfolio (Simulated)")
            self.setMinimumSize(950, 780)
            self.setStyleSheet("""
                QDialog { background: #0a0a1a; }
                QLabel { color: #cccccc; font-family: Consolas; font-size: 13px; }
                QTableWidget {
                    background: #0f0f24; color: #cccccc; border: 1px solid #1a1a3a;
                    gridline-color: #1a1a3a; font-family: Consolas; font-size: 12px;
                }
                QTableWidget::item:selected { background: #1a1a3a; }
                QHeaderView::section {
                    background: #1a1a3a; color: #00ffcc; padding: 6px; font-family: Consolas;
                    border: 1px solid #1a1a3a;
                }
                QPushButton {
                    background: #1a1a3a; color: #ff4444; border: 1px solid #1a1a3a;
                    padding: 4px 10px; font-family: Consolas; font-size: 11px;
                }
                QPushButton:hover { background: #3a1a1a; }
                QComboBox {
                    background: #0f0f24; color: #cccccc; border: 1px solid #1a1a3a;
                    font-family: Consolas; font-size: 11px; padding: 3px;
                }
            """)

            from PyQt6.QtWidgets import (
                QVBoxLayout, QHBoxLayout, QTableWidget, QTableWidgetItem,
                QPushButton, QLabel, QHeaderView, QMessageBox, QComboBox
            )
            from PyQt6.QtCore import Qt, QTimer

            self.sim = None
            self._get_live_price = lambda t: None
            try:
                from modules.jarvis_options_trade_simulator import TradeSimulator, get_live_price, calculate_current_pl
                self.sim = TradeSimulator()
                self._get_live_price = get_live_price
                self._calculate_pl = calculate_current_pl
            except Exception as e:
                print(f"  [Portfolio] Simulator import error: {e}", flush=True)

            # ── Simulation state ──
            self._simulating = False
            self._sim_day = 0
            self._sim_paths: dict[str, list[float]] = {}   # ticker -> price list
            self._sim_speed_ms = 1000
            self._sim_timer = QTimer(self)
            self._sim_timer.timeout.connect(self._sim_tick)
            self._sim_detail_dialogs: list = []  # keep refs so they update

            main = QVBoxLayout(self)
            main.setSpacing(12)
            main.setContentsMargins(20, 20, 20, 20)

            hdr = QLabel("📈  SIMULATED TRADE PORTFOLIO")
            hdr.setStyleSheet("color: #00ffcc; font-size: 20px; font-weight: bold;")
            main.addWidget(hdr)

            # ── Simulation toolbar ──
            sim_bar = QHBoxLayout()
            sim_bar.setSpacing(10)

            self.sim_banner = QLabel("LIVE MARKET — click ▶ to simulate time")
            self.sim_banner.setStyleSheet(
                "color: #8888aa; font-size: 12px; padding: 6px 10px; "
                "background: #0f0f24; border: 1px solid #1a1a3a; border-radius: 4px;"
            )
            sim_bar.addWidget(self.sim_banner, stretch=1)

            self.sim_speed = QComboBox()
            for label in self.SIM_SPEEDS:
                self.sim_speed.addItem(label)
            self.sim_speed.setCurrentIndex(1)  # 1s default
            self.sim_speed.currentTextChanged.connect(self._sim_speed_changed)
            sim_bar.addWidget(QLabel("Speed:"))
            sim_bar.addWidget(self.sim_speed)

            self.btn_sim_start = QPushButton("▶ Simulate")
            self.btn_sim_start.setStyleSheet("color: #00ff88;")
            self.btn_sim_start.clicked.connect(self._start_simulation)
            sim_bar.addWidget(self.btn_sim_start)

            self.btn_sim_stop = QPushButton("⏹ Stop")
            self.btn_sim_stop.setStyleSheet("color: #ff4444;")
            self.btn_sim_stop.clicked.connect(self._stop_simulation)
            self.btn_sim_stop.setEnabled(False)
            sim_bar.addWidget(self.btn_sim_stop)

            self.btn_sim_reset = QPushButton("↺ Reset")
            self.btn_sim_reset.setStyleSheet("color: #ffaa00;")
            self.btn_sim_reset.clicked.connect(self._reset_simulation)
            sim_bar.addWidget(self.btn_sim_reset)

            main.addLayout(sim_bar)

            # Summary bar
            self.summary_lbl = QLabel("Loading portfolio...")
            self.summary_lbl.setStyleSheet("color: #8888aa; font-size: 13px; padding: 8px; background: #0f0f24; border: 1px solid #1a1a3a;")
            main.addWidget(self.summary_lbl)

            # Open trades table
            self.open_table = QTableWidget()
            self.open_table.setColumnCount(9)
            self.open_table.setHorizontalHeaderLabels([
                "Ticker", "Strategy", "Entry", "DTE", "Qty", "P&L", "P&L%", "Status", "Action"
            ])
            self.open_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            self.open_table.horizontalHeader().setSectionResizeMode(8, QHeaderView.ResizeMode.Fixed)
            self.open_table.setColumnWidth(8, 80)
            self.open_table.setMaximumHeight(320)
            self.open_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
            self.open_table.cellDoubleClicked.connect(self._on_table_double_click)
            main.addWidget(QLabel("🟢 OPEN TRADES  (double-click ticker for detail view)"))
            main.addWidget(self.open_table)

            # Closed trades table
            self.closed_table = QTableWidget()
            self.closed_table.setColumnCount(7)
            self.closed_table.setHorizontalHeaderLabels([
                "Ticker", "Strategy", "Entry", "Close", "P&L", "P&L%", "Result"
            ])
            self.closed_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            self.closed_table.setMaximumHeight(180)
            main.addWidget(QLabel("🔴 CLOSED TRADES"))
            main.addWidget(self.closed_table)

            # Bottom button row
            btn_row = QHBoxLayout()
            refresh_btn = QPushButton("🔄 Refresh")
            refresh_btn.setStyleSheet("color: #00ffcc;")
            refresh_btn.clicked.connect(self._refresh)
            btn_row.addWidget(refresh_btn)
            btn_row.addStretch()
            main.addLayout(btn_row)

            self._refresh()

            # Auto-refresh every 30 seconds (live mode only)
            self.timer = QTimer(self)
            self.timer.timeout.connect(self._refresh)
            self.timer.start(30000)

        # ── Price source ──
        def _get_price_for_trade(self, trade) -> tuple[float, bool]:
            """Return (price, is_simulated)."""
            if self._simulating and trade.ticker in self._sim_paths:
                path = self._sim_paths[trade.ticker]
                if self._sim_day < len(path):
                    return path[self._sim_day], True
                # Reached end of path — freeze at last price
                return path[-1], True
            live = self._get_live_price(trade.ticker)
            if live is not None:
                return live, False
            return trade.entry_underlying, False

        # ── Simulation controls ──
        def _sim_speed_changed(self, text: str):
            self._sim_speed_ms = self.SIM_SPEEDS.get(text, 1000)
            if self._simulating:
                self._sim_timer.stop()
                self._sim_timer.start(self._sim_speed_ms)

        def _start_simulation(self):
            if not self.sim:
                return
            open_trades = self.sim.get_open_trades()
            if not open_trades:
                QMessageBox.information(self, "Simulation", "No open trades to simulate.")
                return

            import random
            from modules.jarvis_options_trade_simulator import simulate_gbm_path, _parse_iso_date, _today

            # Generate paths for each unique ticker
            self._sim_paths = {}
            self._sim_day = 0
            tickers_seen = set()
            for t in open_trades:
                if t.ticker in tickers_seen:
                    continue
                tickers_seen.add(t.ticker)

                # Days to simulate = max DTE among trades for this ticker
                max_dte = 0
                for tr in open_trades:
                    if tr.ticker == t.ticker:
                        try:
                            exp = _parse_iso_date(tr.expiration_date)
                            dte = max(0, (exp.date() - _today().date()).days)
                            max_dte = max(max_dte, dte)
                        except Exception:
                            max_dte = max(max_dte, tr.dte_at_entry)
                if max_dte <= 0:
                    max_dte = t.dte_at_entry

                start_price = self._get_live_price(t.ticker) or t.entry_underlying
                # Volatility: use VIX-ish default 0.25, or higher for single names
                vol = 0.30 if t.ticker not in ("SPX", "SPXW", "NDX", "RUT", "XSP") else 0.20
                seed = random.randint(0, 999999)
                self._sim_paths[t.ticker] = simulate_gbm_path(start_price, max_dte, annual_volatility=vol, seed=seed)

            self._simulating = True
            self._sim_timer.start(self._sim_speed_ms)
            self.btn_sim_start.setEnabled(False)
            self.btn_sim_stop.setEnabled(True)
            self._update_sim_banner()
            self._refresh()

        def _stop_simulation(self):
            self._simulating = False
            self._sim_timer.stop()
            self.btn_sim_start.setEnabled(True)
            self.btn_sim_stop.setEnabled(False)
            self.sim_banner.setText("⏹ SIMULATION STOPPED — back to live prices")
            self.sim_banner.setStyleSheet(
                "color: #ff4444; font-size: 12px; padding: 6px 10px; "
                "background: #1a0a0a; border: 1px solid #3a1a1a; border-radius: 4px;"
            )
            self._refresh()

        def _reset_simulation(self):
            self._stop_simulation()
            self._sim_day = 0
            self._sim_paths = {}
            self.sim_banner.setText("LIVE MARKET — click ▶ to simulate time")
            self.sim_banner.setStyleSheet(
                "color: #8888aa; font-size: 12px; padding: 6px 10px; "
                "background: #0f0f24; border: 1px solid #1a1a3a; border-radius: 4px;"
            )
            self._refresh()

        def _sim_tick(self):
            if not self._simulating:
                return
            self._sim_day += 1
            self._update_sim_banner()
            self._refresh()

            # Check if all paths exhausted
            all_done = True
            for ticker, path in self._sim_paths.items():
                if self._sim_day < len(path):
                    all_done = False
                    break
            if all_done:
                self._stop_simulation()
                self.sim_banner.setText("✅ SIMULATION COMPLETE — all trades reached expiration")
                self.sim_banner.setStyleSheet(
                    "color: #00ff88; font-size: 12px; padding: 6px 10px; "
                    "background: #0a1a0a; border: 1px solid #1a3a1a; border-radius: 4px;"
                )

        def _update_sim_banner(self):
            if not self._simulating:
                return
            # Show day counter and a sample price
            sample_ticker = next(iter(self._sim_paths), "")
            sample_path = self._sim_paths.get(sample_ticker, [])
            sample_price = sample_path[self._sim_day] if self._sim_day < len(sample_path) else sample_path[-1] if sample_path else 0
            total_days = len(sample_path) - 1 if sample_path else 0
            self.sim_banner.setText(
                f"🔴 SIMULATION — Day {self._sim_day}/{total_days}  |  {sample_ticker} ${sample_price:.2f}"
            )
            self.sim_banner.setStyleSheet(
                "color: #ffaa00; font-size: 12px; padding: 6px 10px; "
                "background: #1a0f0a; border: 1px solid #3a2a1a; border-radius: 4px;"
            )

        # ── Detail view ──
        def _on_table_double_click(self, row, column):
            if column != 0:
                return
            open_trades = self.sim.get_open_trades() if self.sim else []
            if row < 0 or row >= len(open_trades):
                return
            trade = open_trades[row]
            self._open_detail(trade)

        def _open_detail(self, trade):
            dlg = TradeDetailDialog(
                trade,
                self.sim,
                lambda t=trade: self._get_price_for_trade(t),
                parent=self,
            )
            dlg.show()
            self._sim_detail_dialogs.append(dlg)

        # ── Refresh / tables ──
        def _refresh(self):
            from PyQt6.QtWidgets import QTableWidgetItem
            from PyQt6.QtCore import Qt

            if not self.sim:
                self.summary_lbl.setText("Trade simulator not available.")
                return

            open_trades = self.sim.get_open_trades()
            closed_trades = self.sim.get_closed_trades()
            summary = self.sim.get_portfolio_summary()

            # Update summary
            pl_color = "#00ff88" if summary["total_realized_pl"] >= 0 else "#ff4444"
            self.summary_lbl.setText(
                f"Open: {summary['open_trades']}  |  Closed: {summary['closed_trades']}  |  "
                f"Realized P&L: <span style='color:{pl_color}'>${summary['total_realized_pl']:+.0f}</span>  |  "
                f"Win Rate: {summary['win_rate']:.0f}%  |  "
                f"Trades: {summary['total_trades']}"
            )
            self.summary_lbl.setTextFormat(Qt.TextFormat.RichText)

            # Open trades
            self.open_table.setRowCount(len(open_trades))
            for i, t in enumerate(open_trades):
                price, is_sim = self._get_price_for_trade(t)
                if is_sim and self._simulating and self._sim_day > 0:
                    from modules.jarvis_options_trade_simulator import _today
                    from datetime import timedelta
                    ref_date = _today() + timedelta(days=self._sim_day)
                    pl_data = self._calculate_pl(t, price, reference_date=ref_date) if hasattr(self, '_calculate_pl') else {}
                else:
                    pl_data = self._calculate_pl(t, price) if hasattr(self, '_calculate_pl') else {}

                ticker_item = QTableWidgetItem(t.ticker)
                ticker_item.setToolTip("Double-click to open detail view")
                self.open_table.setItem(i, 0, ticker_item)
                self.open_table.setItem(i, 1, QTableWidgetItem(t.strategy))
                self.open_table.setItem(i, 2, QTableWidgetItem(f"${t.entry_credit:.2f}"))
                dte = pl_data.get("dte_remaining", "—")
                self.open_table.setItem(i, 3, QTableWidgetItem(str(dte)))
                self.open_table.setItem(i, 4, QTableWidgetItem(str(t.quantity)))

                pl = pl_data.get("unrealized_pl", 0)
                pl_pct = pl_data.get("unrealized_pl_pct", 0)
                pl_item = QTableWidgetItem(f"${pl:+.0f}")
                pl_item.setForeground(Qt.GlobalColor.green if pl >= 0 else Qt.GlobalColor.red)
                self.open_table.setItem(i, 5, pl_item)

                pl_pct_item = QTableWidgetItem(f"{pl_pct:+.1f}%")
                pl_pct_item.setForeground(Qt.GlobalColor.green if pl_pct >= 0 else Qt.GlobalColor.red)
                self.open_table.setItem(i, 6, pl_pct_item)

                status = pl_data.get("status_text", "Open")
                if is_sim:
                    status = f"[SIM] {status}"
                self.open_table.setItem(i, 7, QTableWidgetItem(status))

                close_btn = QPushButton("Close")
                close_btn.setProperty("trade_id", t.id)
                close_btn.clicked.connect(self._make_close_handler(t.id))
                self.open_table.setCellWidget(i, 8, close_btn)

            # Closed trades
            self.closed_table.setRowCount(len(closed_trades))
            for i, t in enumerate(closed_trades):
                self.closed_table.setItem(i, 0, QTableWidgetItem(t.ticker))
                self.closed_table.setItem(i, 1, QTableWidgetItem(t.strategy))
                self.closed_table.setItem(i, 2, QTableWidgetItem(f"${t.entry_credit:.2f}"))
                self.closed_table.setItem(i, 3, QTableWidgetItem(f"${t.close_credit or 0:.2f}"))
                pl = t.profit_loss or 0
                pl_item = QTableWidgetItem(f"${pl:+.0f}")
                pl_item.setForeground(Qt.GlobalColor.green if pl >= 0 else Qt.GlobalColor.red)
                self.closed_table.setItem(i, 4, pl_item)
                pl_pct = t.profit_loss_pct or 0
                pl_pct_item = QTableWidgetItem(f"{pl_pct:+.1f}%")
                pl_pct_item.setForeground(Qt.GlobalColor.green if pl_pct >= 0 else Qt.GlobalColor.red)
                self.closed_table.setItem(i, 5, pl_pct_item)
                result = "✅ Win" if pl >= 0 else "❌ Loss"
                self.closed_table.setItem(i, 6, QTableWidgetItem(result))

        def _make_close_handler(self, trade_id: str):
            def handler():
                try:
                    from PyQt6.QtWidgets import QInputDialog
                    credit, ok = QInputDialog.getDouble(
                        self, "Close Trade", "Credit to close (per contract):", 0.05, 0, 9999, 2
                    )
                    if ok:
                        self.sim.close_trade(trade_id, credit)
                        self._refresh()
                except Exception as e:
                    QMessageBox.critical(self, "Error", f"Close failed: {e}")
            return handler

        def closeEvent(self, event):
            self.timer.stop()
            self._sim_timer.stop()
            for dlg in getattr(self, '_sim_detail_dialogs', []):
                try:
                    dlg.close()
                except Exception:
                    pass
            event.accept()

    def show_dashboard(engine: OptionsEngine, parent=None):
        """Launch the options dashboard in a separate subprocess with its own QApplication."""
        import subprocess, sys, tempfile

        # ── Process-level lock: prevents double launch across all callers ──
        lock_file = ZEN_LOG_DIR / ".dashboard_lock"
        try:
            if lock_file.exists():
                # Check if the locked PID is still alive
                pid = int(lock_file.read_text().strip())
                try:
                    import psutil
                    if psutil.pid_exists(pid):
                        print(f"  [Options] Dashboard already running (pid {pid}).", flush=True)
                        return None
                except Exception:
                    pass
                lock_file.unlink()
        except Exception:
            pass

        # Also check the engine instance (same-process callers)
        if engine._dashboard_proc is not None and engine._dashboard_proc.poll() is None:
            print("  [Options] Dashboard already running.", flush=True)
            return engine._dashboard_proc

        # Write a standalone launcher script
        launcher = tempfile.NamedTemporaryFile(mode="w", suffix="_options_dashboard.py", delete=False)
        module_dir = Path(__file__).parent.parent.resolve()
        launcher.write(f'''import sys
sys.path.insert(0, r"{module_dir}")
sys.path.insert(0, r"{module_dir / 'modules'}")

from PyQt6.QtWidgets import QApplication
from modules.jarvis_options_trading import OptionsEngine, OptionsDashboard

app = QApplication(sys.argv)
engine = OptionsEngine()
dash = OptionsDashboard(engine)
dash.show()
app.exec()
''')
        launcher.close()

        engine._dashboard_proc = subprocess.Popen([sys.executable, launcher.name])
        # Write PID to lock file for cross-process detection
        try:
            lock_file.write_text(str(engine._dashboard_proc.pid))
        except Exception:
            pass
        print(f"  [Options] Dashboard launched (pid {engine._dashboard_proc.pid}).", flush=True)
        return engine._dashboard_proc

else:
    def show_dashboard(engine, parent=None):
        print("  [Options] PyQt6 not available — cannot show dashboard.")
        return None


# ═══════════════════════════════════════════════════════════════════════════════
#  Singleton instance (loaded by orchestrator)
# ═══════════════════════════════════════════════════════════════════════════════

_options_engine: OptionsEngine | None = None


def get_engine(say_func: Callable | None = None) -> OptionsEngine:
    global _options_engine
    if _options_engine is None:
        _options_engine = OptionsEngine(say_func=say_func)
    elif say_func is not None:
        _options_engine.say = say_func
    return _options_engine
