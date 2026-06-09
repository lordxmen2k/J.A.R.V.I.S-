#!/usr/bin/env python3
"""
modules/jarvis_options_trading.py
═══════════════════════════════════════════════════════════════════════════════
JARVIS Options Trading Engine — Credit Spread Specialist (Simple Mode)

For: SPX index options via Fidelity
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

    def get_strategy_brief(self, ticker: str = "SPX") -> str:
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
            "  1. Open app → tap 'Search' → type 'SPX'\n"
            "  2. Tap 'Options' tab\n"
            "  3. Pick an expiration date (30-45 days away)\n"
            "  4. Tap 'Spread' at the bottom\n"
            "  5. Choose 'Vertical' (that's a credit spread)\n"
            "  6. Set your strikes:\n"
            "       • SHORT strike: closer to current price\n"
            "       • LONG strike: farther out (this is your insurance)\n"
            "  7. Enter quantity (usually 1 = $100 per point on SPX)\n"
            "  8. Review: Max profit = credit. Max loss = width - credit.\n"
            "  9. Submit as LIMIT order at the MID price (between bid and ask)\n"
            "  10. After fill: set a GTC 'buy to close' at 50% of your credit\n\n"
            "💻 DESKTOP (Active Trader Pro):\n"
            "  1. Open ATP → Menu → 'Options' → 'Multi-Leg Option Ticket'\n"
            "  2. Symbol: SPX\n"
            "  3. Strategy: Vertical Spread\n"
            "  4. Same strike logic as mobile\n"
            "  5. ATP shows you the risk graph before you submit\n\n"
            "💡 SPX is special:\n"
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
            f"SPX {snap.spx_price:,.0f}, {snap.spx_change_pct:+.1f}%. "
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

    def _zen_loop(self):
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
            try:
                snap = self._fetch_snapshot()
                if snap:
                    self._history.append(snap)
                    self._maybe_alert(snap)
            except Exception as e:
                print(f"  [OptionsEngine] Zen loop error: {e}", flush=True)
            self._stop_event.wait(60.0)

    def _maybe_alert(self, snap: MarketSnapshot):
        now = time.time()
        if now - self._last_alert < self.COOLDOWN_SECONDS:
            return

        msg = None
        if snap.vix >= self.MIN_VIX_FOR_ENTRY and len(self._history) >= 2:
            prev = list(self._history)[-2]
            if prev.vix < self.MIN_VIX_FOR_ENTRY:
                msg = (
                    f"VIX just crossed {self.MIN_VIX_FOR_ENTRY:.0f}. "
                    f"Fear is entering the market. Good time to scout credit spreads. "
                    f"{snap.time_to_entry}"
                )

        if snap.vix >= self.MIN_VIX_FOR_ENTRY and msg is None:
            dist_to_support = abs(snap.spx_price - snap.nearest_support) / snap.spx_price * 100
            dist_to_resistance = abs(snap.spx_price - snap.nearest_resistance) / snap.spx_price * 100
            if dist_to_support < 0.5 or dist_to_resistance < 0.5:
                msg = (
                    f"SPX is at {snap.spx_price:,.0f}, near a key level. "
                    f"VIX is {snap.vix:.1f}. This is a high-probability zone. "
                    f"Consider entering a {snap.trend} spread."
                )

        if msg and msg != self._last_alert_msg:
            self._last_alert = now
            self._last_alert_msg = msg
            if self.say:
                self.say(msg)
            else:
                print(f"  [Options Alert] {msg}", flush=True)

    # ════════════════════════════════════════════════════════════════════════════
    #  Market Data Fetching
    # ════════════════════════════════════════════════════════════════════════════

    def _fetch_snapshot(self) -> MarketSnapshot | None:
        if not _HAS_YFINANCE:
            return None
        try:
            spx = yf.Ticker(SPX_TICKER)
            vix = yf.Ticker(VIX_TICKER)
            spx_hist = spx.history(period="5d", interval="1d")
            vix_hist = vix.history(period="5d", interval="1d")

            if spx_hist.empty or vix_hist.empty:
                return None

            spx_price = float(spx_hist["Close"].iloc[-1])
            spx_prev = float(spx_hist["Close"].iloc[-2]) if len(spx_hist) > 1 else spx_price
            spx_change = (spx_price - spx_prev) / spx_prev * 100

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

            if spx_change > 0.3:
                trend = "bullish"
            elif spx_change < -0.3:
                trend = "bearish"
            else:
                trend = "neutral"

            recent_low = float(spx_hist["Low"].min())
            recent_high = float(spx_hist["High"].max())
            sup = self._nearest_level(spx_price, recent_low, "down")
            res = self._nearest_level(spx_price, recent_high, "up")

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

            vix_20d = vix_hist["Close"].tail(20) if len(vix_hist) >= 20 else vix_hist["Close"]
            iv_rank = int(min(100, max(0, (vix_val - vix_20d.min()) / (vix_20d.max() - vix_20d.min() + 0.01) * 100)))

            tte = self._time_to_entry(vix_val, vix_trend)

            return MarketSnapshot(
                timestamp=time.time(),
                spx_price=spx_price,
                spx_change_pct=spx_change,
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
        QProgressBar, QTextEdit, QComboBox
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
            "XSP": "XSP",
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

            for name in self.TICKERS:
                tab_widget = self._build_tab(name)
                self.tabs.addTab(tab_widget, name)

            outer = QVBoxLayout()
            outer.addWidget(self.tabs)
            self.setLayout(outer)

            self.timer = QTimer(self)
            self.timer.timeout.connect(self._refresh)
            self.timer.start(120000)
            self._last_refresh = 0.0
            self._refresh()

        def _build_tab(self, name: str) -> QWidget:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            inner = QWidget()
            main = QVBoxLayout(inner)
            main.setSpacing(14)
            main.setContentsMargins(20, 20, 20, 20)

            hdr = QLabel(f"📊  {name} OPTIONS DASHBOARD")
            hdr.setStyleSheet("color: #00ffcc; font-size: 22px; font-weight: bold;")
            main.addWidget(hdr)

            sub = QLabel(f"Options Analysis for {name}")
            sub.setStyleSheet("color: #8888aa; font-size: 13px;")
            main.addWidget(sub)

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

            chart_frame = self._section()
            cgrid = QVBoxLayout()
            c_title = QLabel("📈  What the Chart Should Look Like")
            c_title.setStyleSheet("color: #00ccff; font-weight: bold; font-size: 15px;")
            cgrid.addWidget(c_title)
            lbl_chart = QTextEdit()
            lbl_chart.setReadOnly(True)
            lbl_chart.setMaximumHeight(400)
            lbl_chart.setText("Waiting for market data...")
            cgrid.addWidget(lbl_chart)
            chart_frame.setLayout(cgrid)
            main.addWidget(chart_frame)

            play_frame = self._section()
            pgrid = QVBoxLayout()
            p_title = QLabel("🎯  The Trade Setup")
            p_title.setStyleSheet("color: #ff66ff; font-weight: bold; font-size: 15px;")
            pgrid.addWidget(p_title)
            lbl_play = QTextEdit()
            lbl_play.setReadOnly(True)
            lbl_play.setMaximumHeight(450)
            lbl_play.setText("Waiting for market data...")
            pgrid.addWidget(lbl_play)
            play_frame.setLayout(pgrid)
            main.addWidget(play_frame)

            straight_frame = self._section()
            sgrid = QVBoxLayout()
            s_title = QLabel("📈  Straight Call and Put Strategies")
            s_title.setStyleSheet("color: #66ff66; font-weight: bold; font-size: 15px;")
            sgrid.addWidget(s_title)
            lbl_straight = QTextEdit()
            lbl_straight.setReadOnly(True)
            lbl_straight.setMaximumHeight(350)
            lbl_straight.setText("Waiting for market data...")
            sgrid.addWidget(lbl_straight)
            straight_frame.setLayout(sgrid)
            main.addWidget(straight_frame)

            fidelity_frame = self._section()
            fgrid = QVBoxLayout()
            f_title = QLabel("📱  How to Place the Trade in Fidelity")
            f_title.setStyleSheet("color: #ffaa00; font-weight: bold; font-size: 15px;")
            fgrid.addWidget(f_title)
            lbl_fidelity = QTextEdit()
            lbl_fidelity.setReadOnly(True)
            lbl_fidelity.setMaximumHeight(350)
            lbl_fidelity.setText(self._fidelity_text(name))
            fgrid.addWidget(lbl_fidelity)
            fidelity_frame.setLayout(fgrid)
            main.addWidget(fidelity_frame)

            risk = QLabel(
                f"⚠️  REMEMBER: You can lose money. Never risk more than 2% of your account on one trade.\n"
                f"   {name} options are $100 per point. A 25-point spread = $2,500 max risk per contract."
            )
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

        def _fidelity_text(self, symbol: str) -> str:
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
            for name, ticker in self.TICKERS.items():
                data = self._fetch_for_ticker(name, ticker)
                if data is None:
                    self._set_no_data(name)
                    continue
                self._update_tab(name, data)

        def _fetch_for_ticker(self, name: str, ticker: str):
            if not _HAS_YFINANCE:
                return None
            try:
                t = yf.Ticker(ticker)
                vix = yf.Ticker("^VIX")
                t_hist = t.history(period="5d", interval="1d")
                vix_hist = vix.history(period="5d", interval="1d")

                if t_hist.empty or vix_hist.empty:
                    return None

                price = float(t_hist["Close"].iloc[-1])
                prev = float(t_hist["Close"].iloc[-2]) if len(t_hist) > 1 else price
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
                    if change > 0.3:
                        trend = "bullish"
                    elif change < -0.3:
                        trend = "bearish"
                    else:
                        trend = "neutral"

                recent_low = float(t_hist["Low"].min())
                recent_high = float(t_hist["High"].max())
                support = math.floor(recent_low / 5) * 5
                resistance = math.ceil(recent_high / 5) * 5

                vix_20d = vix_hist["Close"].tail(20) if len(vix_hist) >= 20 else vix_hist["Close"]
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
                    "change_pct": change,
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

        def _set_no_data(self, name: str):
            w = self.tab_widgets[name]
            w["lbl_light"].setText("⚪ CHECKING...")
            w["lbl_light"].setStyleSheet("color: #888888; font-size: 32px; font-weight: bold;")
            w["lbl_why"].setText("Waiting for market data...")
            w["lbl_when"].setText("When to enter: —")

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

            w["lbl_chart"].setText(self._all_chart_texts(price, support, resistance, vix, width))
            w["lbl_play"].setText(self._all_trade_setups(price, support, resistance, vix, width))
            w["lbl_straight"].setText(self._all_straight_strategies(price, vix, width))

        def _all_chart_texts(self, price, support, resistance, vix, width) -> str:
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
                f"SPX is at {spx_price:,.0f}.\n"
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
                f"SPX is at {spx_price:,.0f}.\n"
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
                f"SPX is at {spx_price:,.0f}.\n"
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
                f"SPX is at {spx_price:,.0f}.\n"
                f"Left slope: {left_slope:,.0f}\n"
                f"Peak: {spx_price:,.0f}\n"
                f"Right slope: {right_slope:,.0f}\n"
                f"Your trade (Long Butterfly):\n"
                f"• Buy 1 call at the left slope (~{left_slope:,.0f})\n"
                f"• Sell 2 calls at the peak (~{spx_price:,.0f})\n"
                f"• Buy 1 call at the right slope (~{right_slope:,.0f})\n"
                f"You're betting the ball lands exactly on the peak.\n"
                f"Maximum profit if SPX closes exactly at {spx_price:,.0f} at expiration.\n"
                f"You lose a little if it lands on the slopes, lose everything if it goes past them."
            )
            texts.append(
                f"IMAGINE THE CHART AS A VALLEY BETWEEN TWO MOUNTAINS\n"
                f"SPX is at {spx_price:,.0f}.\n"
                f"Left mountain: {left_slope:,.0f}\n"
                f"Valley floor: {spx_price:,.0f}\n"
                f"Right mountain: {right_slope:,.0f}\n"
                f"Your trade (Short Butterfly):\n"
                f"• Sell 1 call at the left mountain (~{left_slope:,.0f})\n"
                f"• Buy 2 calls at the valley floor (~{spx_price:,.0f})\n"
                f"• Sell 1 call at the right mountain (~{right_slope:,.0f})\n"
                f"You're betting the ball does NOT land in the valley.\n"
                f"Maximum profit if SPX goes past either mountain.\n"
                f"You lose if it settles in the valley."
            )
            texts.append(
                f"IMAGINE THE CHART AS A PING-PONG BALL BOUNCING BETWEEN TWO WALLS WITH A TIGHTROPE IN THE MIDDLE\n"
                f"SPX is at {spx_price:,.0f}.\n"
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
                f"Maximum profit if SPX closes at exactly {spx_price:,.0f}.\n"
                f"If it hits either wall, you still profit but less.\n"
                f"If it breaks through the safety nets, you lose."
            )
            texts.append(
                f"IMAGINE THE CHART AS A STAIRCASE GOING UP\n"
                f"SPX is at {spx_price:,.0f}.\n"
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
                f"SPX is at {spx_price:,.0f}.\n"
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
                f"SPX is at {spx_price:,.0f}.\n"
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
                f"SPX is at {spx_price:,.0f}.\n"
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
                f"SPX is at {spx_price:,.0f}.\n"
                f"Hilltop: {spx_price:,.0f}\n"
                f"Your trade (Calendar Spread):\n"
                f"• Sell a call at the hilltop, expires soon (~{spx_price:,.0f}, near-term)\n"
                f"• Buy a call at the hilltop, expires later (~{spx_price:,.0f}, longer-term)\n"
                f"You're betting the ball stays near the hilltop while the near-term option decays.\n"
                f"The near-term option dies faster than the long-term one.\n"
                f"Maximum profit if SPX sits exactly at {spx_price:,.0f} when the short expires.\n"
                f"You lose if SPX makes a big move before the short expires."
            )
            texts.append(
                f"IMAGINE THE CHART AS A SLANTED HILL THAT SHIFTS OVER TIME\n"
                f"SPX is at {spx_price:,.0f}.\n"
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

        def _all_trade_setups(self, price, support, resistance, vix, width) -> str:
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
                f"THE BET: SPX stays above your short put.\n"
                f"In Fidelity, search 'SPX' → Options\n"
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
                f"If it DOES flood (SPX drops through your strike),\n"
                f"your own insurance (the long put) kicks in and caps your loss."
            )
            texts.append(
                f"🎯 BEAR CALL SPREAD — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: SPX stays below your short call.\n"
                f"In Fidelity, search 'SPX' → Options\n"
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
                f"If they don't blast off (SPX stays below your strike),\n"
                f"you keep the money. If they DO blast off, your safety net saves you."
            )
            texts.append(
                f"🎯 IRON CONDOR — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: SPX stays in the middle. You collect from BOTH sides.\n"
                f"In Fidelity, search 'SPX' → Options\n"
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
                f"You win if the ball (SPX) lands in the middle of the table.\n"
                f"You lose only if it lands on 0 or 00 (breaks your outer strikes)."
            )
            texts.append(
                f"🎯 LONG BUTTERFLY SPREAD WITH CALLS — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: SPX lands exactly at the middle strike. Pinpoint precision.\n"
                f"In Fidelity, search 'SPX' → Options\n"
                f"Pick expiration: ~30 days out\n"
                f"BUY a call at {left_slope:,.0f} (lower wing)\n"
                f"SELL 2 calls at {spx_price:,.0f} (body — the peak)\n"
                f"BUY a call at {right_slope:,.0f} (upper wing)\n"
                f"You pay roughly ${long_bfly_debit:.2f} × 100 = ${long_bfly_debit*100:.0f} per butterfly\n"
                f"Your max profit: ~${long_bfly_max_profit:.0f} if SPX closes exactly at {spx_price:,.0f}\n"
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
                f"THE BET: SPX does NOT land in the middle. You want chaos.\n"
                f"In Fidelity, search 'SPX' → Options\n"
                f"Pick expiration: ~30 days out\n"
                f"SELL a call at {left_slope:,.0f} (lower mountain)\n"
                f"BUY 2 calls at {spx_price:,.0f} (valley floor)\n"
                f"SELL a call at {right_slope:,.0f} (upper mountain)\n"
                f"You collect roughly ${short_bfly_credit:.2f} × 100 = ${short_bfly_credit*100:.0f} per butterfly\n"
                f"Your max profit: the ${short_bfly_credit*100:.0f} credit received\n"
                f"Your max risk: ~${short_bfly_max_risk:.0f} if SPX closes exactly at {spx_price:,.0f}\n"
                f"Close at 50% profit or if SPX drifts toward the valley\n"
                f"Think of it like this:\n"
                f"You're the insurance company selling lottery tickets.\n"
                f"You win small most of the time.\n"
                f"You lose big if someone hits the jackpot (SPX lands in the middle)."
            )
            texts.append(
                f"🎯 SHORT IRON BUTTERFLY — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: SPX lands exactly at the center. Tighter range than Iron Condor.\n"
                f"In Fidelity, search 'SPX' → Options\n"
                f"Pick expiration: ~30 days out\n"
                f"SELL a put at {spx_price:,.0f} (center strike)\n"
                f"BUY a put at {bottom_wall:,.0f} (lower safety net)\n"
                f"SELL a call at {spx_price:,.0f} (same center strike)\n"
                f"BUY a call at {top_wall:,.0f} (upper safety net)\n"
                f"You collect roughly ${short_iron_bfly_credit:.2f} × 100 = ${short_iron_bfly_credit*100:.0f} per contract\n"
                f"Your max profit: ${short_iron_bfly_credit*100:.0f} if SPX closes exactly at {spx_price:,.0f}\n"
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
                f"THE BET: SPX goes up, but not too far. Moderate bullish.\n"
                f"In Fidelity, search 'SPX' → Options\n"
                f"Pick expiration: ~45 days out\n"
                f"BUY a call at {bottom_step:,.0f} (lower strike — where you start making money)\n"
                f"SELL a call at {top_step:,.0f} (upper strike — where profit caps out)\n"
                f"You pay roughly ${bull_call_debit:.2f} × 100 = ${bull_call_debit*100:.0f} per spread\n"
                f"Your max profit: ${bull_call_max_profit:.0f} (width minus debit)\n"
                f"Your max risk: the ${bull_call_debit*100:.0f} you paid\n"
                f"Close at 50% profit or if SPX nears the upper strike\n"
                f"Think of it like this:\n"
                f"You're betting on a horse to finish in the money, but not win by a mile.\n"
                f"You get paid for a modest rally.\n"
                f"You lose if the horse doesn't run at all."
            )
            texts.append(
                f"🎯 BEAR PUT SPREAD — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: SPX goes down, but not too far. Moderate bearish.\n"
                f"In Fidelity, search 'SPX' → Options\n"
                f"Pick expiration: ~45 days out\n"
                f"BUY a put at {top_step:,.0f} (upper strike — where you start making money)\n"
                f"SELL a put at {bottom_step:,.0f} (lower strike — where profit caps out)\n"
                f"You pay roughly ${bear_put_debit:.2f} × 100 = ${bear_put_debit*100:.0f} per spread\n"
                f"Your max profit: ${bear_put_max_profit:.0f} (width minus debit)\n"
                f"Your max risk: the ${bear_put_debit*100:.0f} you paid\n"
                f"Close at 50% profit or if SPX nears the lower strike\n"
                f"Think of it like this:\n"
                f"You're betting on a storm, but not a hurricane.\n"
                f"You get paid for a moderate drop.\n"
                f"You lose if the sun keeps shining."
            )
            texts.append(
                f"🎯 LONG STRADDLE — Step by Step\n"
                f"━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
                f"THE BET: SPX makes a BIG move in EITHER direction. Volatility explosion.\n"
                f"In Fidelity, search 'SPX' → Options\n"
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
                f"THE BET: SPX makes a BIG move in EITHER direction, but cheaper than straddle.\n"
                f"In Fidelity, search 'SPX' → Options\n"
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
                f"THE BET: SPX stays still while time kills the short option.\n"
                f"In Fidelity, search 'SPX' → Options\n"
                f"Pick expiration for SHORT leg: ~30 days out\n"
                f"Pick expiration for LONG leg: ~60 days out\n"
                f"SELL a call at {spx_price:,.0f} (30-day expiration)\n"
                f"BUY a call at {spx_price:,.0f} (60-day expiration — same strike)\n"
                f"You pay roughly ${calendar_debit:.2f} × 100 = ${calendar_debit*100:.0f} per calendar\n"
                f"Your max profit: ~${calendar_max_profit:.0f} if SPX sits at {spx_price:,.0f} when short expires\n"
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
                f"THE BET: SPX drifts slowly in one direction while time kills the short.\n"
                f"In Fidelity, search 'SPX' → Options\n"
                f"Pick expiration for SHORT leg: ~30 days out\n"
                f"Pick expiration for LONG leg: ~60 days out\n"
                f"SELL a call at {near_term:,.0f} (30-day, lower strike)\n"
                f"BUY a call at {long_term:,.0f} (60-day, higher strike)\n"
                f"You pay roughly ${diagonal_debit:.2f} × 100 = ${diagonal_debit*100:.0f} per diagonal\n"
                f"Your max profit: varies — directional gain + time decay\n"
                f"Your max risk: the ${diagonal_debit*100:.0f} you paid\n"
                f"Roll the short leg if SPX moves significantly\n"
                f"Think of it like this:\n"
                f"You're renting out a fixer-upper while owning the mansion next door.\n"
                f"You collect rent AND hope the neighborhood improves.\n"
                f"More moving parts, but more ways to get paid."
            )
            return "\n\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n".join(texts)

        def _all_straight_strategies(self, price, vix, width) -> str:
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
                f"THE BET: SPX rockets UP. Fast and far.\n"
                f"In Fidelity, search 'SPX' → Options\n"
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
                f"THE BET: SPX crashes DOWN. Fast and far.\n"
                f"In Fidelity, search 'SPX' → Options\n"
                f"Pick expiration: ~60 days out (buy time)\n"
                f"BUY a put at {spx_price:,.0f} (at-the-money)\n"
                f"You pay roughly ${long_put_debit:.0f} × 100 = ${long_put_debit*100:.0f} per put\n"
                f"Your max profit: ~${spx_price:,.0f} × 100 = ${spx_price*100:.0f} (if SPX goes to zero)\n"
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
                f"THE BET: SPX goes on a moonshot. Cheaper ticket, bigger move needed.\n"
                f"In Fidelity, search 'SPX' → Options\n"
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
                f"THE BET: SPX collapses. Cheaper ticket, bigger crash needed.\n"
                f"In Fidelity, search 'SPX' → Options\n"
                f"Pick expiration: ~90 days out (buy LOTS of time)\n"
                f"BUY a put at {otm_put:,.0f} (out-of-the-money)\n"
                f"You pay roughly ${otm_put_debit:.0f} × 100 = ${otm_put_debit*100:.0f} per put\n"
                f"Your max profit: ~${otm_put:,.0f} × 100 = ${otm_put*100:.0f} (if SPX goes to zero)\n"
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
                f"THE BET: SPX goes up over the next 1-2 years. Time is on your side.\n"
                f"In Fidelity, search 'SPX' → Options\n"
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
                f"THE BET: SPX crashes over the next 1-2 years. Long-term portfolio insurance.\n"
                f"In Fidelity, search 'SPX' → Options\n"
                f"Pick expiration: ~18 months out (LEAPS)\n"
                f"BUY a put at {leaps_put:,.0f} (deep out-of-the-money)\n"
                f"You pay roughly ${leaps_put_debit:.0f} × 100 = ${leaps_put_debit*100:.0f} per LEAPS\n"
                f"Your max profit: ~${leaps_put:,.0f} × 100 = ${leaps_put*100:.0f} (if SPX goes to zero)\n"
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

    def show_dashboard(engine: OptionsEngine, parent=None):
        """Launch the options dashboard in a separate subprocess with its own QApplication."""
        import subprocess, sys, tempfile

        # If already running, reuse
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
