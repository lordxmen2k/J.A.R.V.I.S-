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

import json, math, random, threading, time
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
        QProgressBar, QTextEdit
    )
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtGui import QFont, QColor
    _HAS_QT = True
except ImportError:
    _HAS_QT = False


if _HAS_QT:
    class OptionsDashboard(QDialog):
        """
        Live-updating options trading dashboard — SIMPLE MODE.
        Explains everything like you're 5. No jargon.
        """

        def __init__(self, engine: OptionsEngine, parent=None):
            super().__init__(parent)
            self.engine = engine
            self.setWindowTitle("JARVIS — Options Trading Dashboard (Simple Mode)")
            self.setMinimumSize(800, 1000)
            self.setStyleSheet("""
                QDialog { background: #0a0a1a; }
                QLabel { color: #cccccc; font-family: Consolas; font-size: 13px; }
                QCheckBox { color: #aaaaaa; font-family: Consolas; font-size: 12px; }
                QFrame { border: 1px solid #1a1a3a; }
                QProgressBar {
                    border: 1px solid #333;
                    border-radius: 4px;
                    text-align: center;
                    color: #fff;
                }
                QProgressBar::chunk {
                    background: #0a5a0a;
                    border-radius: 3px;
                }
                QTextEdit {
                    background: #0f0f24;
                    color: #cccccc;
                    border: 1px solid #1a1a3a;
                    font-family: Consolas;
                    font-size: 12px;
                }
            """)

            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            inner = QWidget()
            main = QVBoxLayout(inner)
            main.setSpacing(14)
            main.setContentsMargins(20, 20, 20, 20)

            # ═══ HEADER ═══
            hdr = QLabel("📊  JARVIS OPTIONS DASHBOARD")
            hdr.setStyleSheet("color: #00ffcc; font-size: 22px; font-weight: bold;")
            main.addWidget(hdr)

            sub = QLabel("Selling Credit Spreads on SPX — Explained Simply")
            sub.setStyleSheet("color: #8888aa; font-size: 13px;")
            main.addWidget(sub)

            # ═══ TRAFFIC LIGHT ═══
            self.light_frame = self._section()
            lgrid = QGridLayout()

            self.lbl_light = QLabel("🔴 RED LIGHT")
            self.lbl_light.setStyleSheet("color: #ff4444; font-size: 32px; font-weight: bold;")
            lgrid.addWidget(self.lbl_light, 0, 0, 2, 1)

            self.lbl_why = QLabel("Don't trade right now.")
            self.lbl_why.setStyleSheet("color: #cccccc; font-size: 14px;")
            self.lbl_why.setWordWrap(True)
            lgrid.addWidget(self.lbl_why, 0, 1, 1, 2)

            self.lbl_when = QLabel("When to trade: —")
            self.lbl_when.setStyleSheet("color: #ffaa00; font-size: 14px; font-weight: bold;")
            self.lbl_when.setWordWrap(True)
            lgrid.addWidget(self.lbl_when, 1, 1, 1, 2)

            self.light_frame.setLayout(lgrid)
            main.addWidget(self.light_frame)

            # ═══ MARKET NUMBERS ═══
            self.market_frame = self._section()
            mgrid = QGridLayout()
            mgrid.setSpacing(10)

            self.lbl_spx = self._big_label("SPX: —")
            mgrid.addWidget(self._small_label("Market Price:"), 0, 0)
            mgrid.addWidget(self.lbl_spx, 0, 1)

            self.lbl_vix = self._big_label("VIX: —")
            mgrid.addWidget(self._small_label("Fear Meter:"), 1, 0)
            mgrid.addWidget(self.lbl_vix, 1, 1)

            self.lbl_trend = self._big_label("Trend: —")
            mgrid.addWidget(self._small_label("Direction:"), 2, 0)
            mgrid.addWidget(self.lbl_trend, 2, 1)

            self.lbl_support = self._big_label("Floor: —")
            mgrid.addWidget(self._small_label("Support (don't break below):"), 0, 2)
            mgrid.addWidget(self.lbl_support, 0, 3)

            self.lbl_resistance = self._big_label("Ceiling: —")
            mgrid.addWidget(self._small_label("Resistance (don't break above):"), 1, 2)
            mgrid.addWidget(self.lbl_resistance, 1, 3)

            self.lbl_ivrank = self._big_label("IV: —")
            mgrid.addWidget(self._small_label("Insurance Price Level:"), 2, 2)
            mgrid.addWidget(self.lbl_ivrank, 2, 3)

            self.market_frame.setLayout(mgrid)
            main.addWidget(self.market_frame)

            # ═══ WHAT THE CHART SHOULD LOOK LIKE ═══
            self.chart_frame = self._section()
            cgrid = QVBoxLayout()

            c_title = QLabel("📈  What the Chart Should Look Like")
            c_title.setStyleSheet("color: #00ccff; font-weight: bold; font-size: 15px;")
            cgrid.addWidget(c_title)

            self.lbl_chart = QTextEdit()
            self.lbl_chart.setReadOnly(True)
            self.lbl_chart.setMaximumHeight(200)
            self.lbl_chart.setText(
                "Waiting for market data...\n\n"
                "Once loaded, this shows what to look for on the chart."
            )
            cgrid.addWidget(self.lbl_chart)
            self.chart_frame.setLayout(cgrid)
            main.addWidget(self.chart_frame)

            # ═══ THE PLAY (SIMPLE) ═══
            self.play_frame = self._section()
            pgrid = QVBoxLayout()

            p_title = QLabel("🎯  The Trade Setup")
            p_title.setStyleSheet("color: #ff66ff; font-weight: bold; font-size: 15px;")
            pgrid.addWidget(p_title)

            self.lbl_play = QTextEdit()
            self.lbl_play.setReadOnly(True)
            self.lbl_play.setMaximumHeight(250)
            self.lbl_play.setText("Waiting for market data...")
            pgrid.addWidget(self.lbl_play)
            self.play_frame.setLayout(pgrid)
            main.addWidget(self.play_frame)

            # ═══ FIDELITY STEPS ═══
            self.fidelity_frame = self._section()
            fgrid = QVBoxLayout()

            f_title = QLabel("📱  How to Place the Trade in Fidelity")
            f_title.setStyleSheet("color: #ffaa00; font-weight: bold; font-size: 15px;")
            fgrid.addWidget(f_title)

            self.lbl_fidelity = QTextEdit()
            self.lbl_fidelity.setReadOnly(True)
            self.lbl_fidelity.setMaximumHeight(350)
            self.lbl_fidelity.setText(self._fidelity_text())
            fgrid.addWidget(self.lbl_fidelity)
            self.fidelity_frame.setLayout(fgrid)
            main.addWidget(self.fidelity_frame)

            # ═══ RISK REMINDER ═══
            risk = QLabel(
                "⚠️  REMEMBER: You can lose money. Never risk more than 2% of your account on one trade.\n"
                "   SPX is $100 per point. A 25-point spread = $2,500 max risk per contract."
            )
            risk.setStyleSheet("color: #ff4444; font-size: 12px; padding: 8px;")
            risk.setWordWrap(True)
            main.addWidget(risk)

            # ═══ LAST UPDATED ═══
            self.lbl_updated = QLabel("Last updated: —")
            self.lbl_updated.setStyleSheet("color: #555577; font-size: 11px;")
            main.addWidget(self.lbl_updated)

            # ═══ FOOTER ═══
            footer = QLabel("Auto-refreshes every 2 minutes  •  Say 'options zen mode' for voice alerts")
            footer.setStyleSheet("color: #555577; font-size: 11px;")
            main.addWidget(footer)

            scroll.setWidget(inner)
            outer = QVBoxLayout()
            outer.addWidget(scroll)
            self.setLayout(outer)

            # Timer — refresh every 2 minutes
            self.timer = QTimer(self)
            self.timer.timeout.connect(self._refresh)
            self.timer.start(120000)
            self._last_refresh = 0.0
            self._refresh()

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

        def _fidelity_text(self) -> str:
            return (
                "═══ MOBILE APP (easiest) ═══\n\n"
                "1. Open Fidelity app → tap Search → type 'SPX'\n"
                "2. Tap the 'Options' tab\n"
                "3. Pick an expiration date (30-45 days from now)\n"
                "4. Tap 'Spread' at the bottom\n"
                "5. Choose 'Vertical'\n"
                "6. Set two prices (strikes):\n"
                "     SHORT = closer to current SPX price\n"
                "     LONG = farther away (your safety net)\n"
                "7. Enter quantity (1 contract = $100 per point)\n"
                "8. Review the numbers:\n"
                "     Max Profit = money they pay you NOW\n"
                "     Max Loss = (width between strikes × $100) - profit\n"
                "9. Submit as LIMIT order at the middle price\n"
                "10. After it fills: set a 'buy to close' order at 50% of your profit\n\n"
                "═══ DESKTOP (Active Trader Pro) ═══\n\n"
                "1. Menu → Options → Multi-Leg Option Ticket\n"
                "2. Symbol: SPX  |  Strategy: Vertical Spread\n"
                "3. Same strike logic as mobile\n"
                "4. ATP shows a risk graph — green = profit zone, red = loss zone\n"
                "5. Submit and monitor\n\n"
                "═══ SPX SPECIAL RULES ═══\n\n"
                "• European style — nobody can force you out early\n"
                "• Cash settled — no shares, just money moves\n"
                "• Tax: 60% long-term, 40% short-term (already set up)\n"
                "• Each point = $100 per contract"
            )

        def _refresh(self):
            self._last_refresh = time.time()
            snap = self.engine._fetch_snapshot()
            if snap is None:
                self.lbl_light.setText("⚪ CHECKING...")
                self.lbl_light.setStyleSheet("color: #888888; font-size: 32px; font-weight: bold;")
                self.lbl_why.setText("Waiting for market data...")
                return

            # Traffic light
            if snap.vix >= 25:
                self.lbl_light.setText("🟢 GREEN LIGHT")
                self.lbl_light.setStyleSheet("color: #00ff88; font-size: 32px; font-weight: bold;")
                self.lbl_why.setText(
                    "People are SCARED. They're overpaying for insurance.\n"
                    "We sell that insurance and collect big premiums.\n"
                    "This is our payday."
                )
            elif snap.vix >= 18:
                self.lbl_light.setText("🟡 YELLOW LIGHT")
                self.lbl_light.setStyleSheet("color: #ffaa00; font-size: 32px; font-weight: bold;")
                self.lbl_why.setText(
                    "Some fear in the market. Premiums are decent.\n"
                    "Be picky. Only trade if the setup is clean."
                )
            else:
                self.lbl_light.setText("🔴 RED LIGHT")
                self.lbl_light.setStyleSheet("color: #ff4444; font-size: 32px; font-weight: bold;")
                self.lbl_why.setText(
                    "Everyone is too calm. Insurance is cheap.\n"
                    "Selling spreads now is like selling umbrellas in the desert.\n"
                    "Wait for a storm (market drop) to spike VIX."
                )

            self.lbl_when.setText(f"When to enter: {snap.time_to_entry}")

            # Last updated timestamp
            self.lbl_updated.setText(f"Last updated: {datetime.now().strftime('%H:%M:%S')}")

            # Market numbers
            self.lbl_spx.setText(f"{snap.spx_price:,.0f} ({snap.spx_change_pct:+.2f}%)")
            self.lbl_spx.setStyleSheet(
                "color: #00ff88; font-size: 16px; font-weight: bold;"
                if snap.spx_change_pct >= 0 else "color: #ff4444; font-size: 16px; font-weight: bold;"
            )
            self.lbl_vix.setText(f"{snap.vix:.1f}")
            self.lbl_trend.setText(snap.trend.upper())
            self.lbl_trend.setStyleSheet(
                "color: #00ff88; font-size: 16px; font-weight: bold;"
                if snap.trend == "bullish"
                else "color: #ff4444; font-size: 16px; font-weight: bold;"
                if snap.trend == "bearish"
                else "color: #ffaa00; font-size: 16px; font-weight: bold;"
            )
            self.lbl_support.setText(f"{snap.nearest_support:,.0f}")
            self.lbl_resistance.setText(f"{snap.nearest_resistance:,.0f}")
            self.lbl_ivrank.setText(f"{snap.iv_rank}%")

            # Chart explanation
            width = self.engine._suggested_width(snap.vix)
            chart_text = self._chart_explanation(snap, width)
            self.lbl_chart.setText(chart_text)

            # Trade setup
            play_text = self._trade_setup(snap, width)
            self.lbl_play.setText(play_text)

        def _chart_explanation(self, snap: MarketSnapshot, width: int) -> str:
            if snap.vix < 18:
                return (
                    "CHART LOOKS BORING RIGHT NOW\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    "The chart is probably moving sideways in a tight range.\n"
                    "No big moves = no fear = cheap insurance.\n\n"
                    "What you WANT to see:\n"
                    "  • Big red candles (market dropping fast)\n"
                    "  • VIX spiking above 20\n"
                    "  • Everyone panicking on the news\n\n"
                    "That's when you step in and sell."
                )

            if snap.trend == "bullish":
                return (
                    "CHART SHOULD LOOK LIKE THIS\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    "Imagine the chart as a staircase going UP.\n"
                    "Each step is higher than the last.\n\n"
                    f"SPX is at {snap.spx_price:,.0f}.\n"
                    f"The 'floor' (support) is at {snap.nearest_support:,.0f}.\n\n"
                    "Your trade:\n"
                    f"  • Sell a put BELOW the floor (around {snap.spx_price - width*2:,.0f})\n"
                    f"  • Buy a put even lower (around {snap.spx_price - width*3:,.0f})\n"
                    "  • You're betting the market stays above the floor\n\n"
                    "If the chart keeps climbing stairs, you win.\n"
                    "If it falls through the floor, you lose."
                )
            elif snap.trend == "bearish":
                return (
                    "CHART SHOULD LOOK LIKE THIS\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    "Imagine the chart as a staircase going DOWN.\n"
                    "Each step is lower than the last.\n\n"
                    f"SPX is at {snap.spx_price:,.0f}.\n"
                    f"The 'ceiling' (resistance) is at {snap.nearest_resistance:,.0f}.\n\n"
                    "Your trade:\n"
                    f"  • Sell a call ABOVE the ceiling (around {snap.spx_price + width*2:,.0f})\n"
                    f"  • Buy a call even higher (around {snap.spx_price + width*3:,.0f})\n"
                    "  • You're betting the market stays below the ceiling\n\n"
                    "If the chart keeps falling, you win.\n"
                    "If it breaks through the ceiling, you lose."
                )
            else:
                return (
                    "CHART SHOULD LOOK LIKE THIS\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    "Imagine the chart as a ping-pong ball bouncing\n"
                    "between two walls.\n\n"
                    f"SPX is at {snap.spx_price:,.0f}.\n"
                    f"Bottom wall: {snap.nearest_support:,.0f}\n"
                    f"Top wall: {snap.nearest_resistance:,.0f}\n\n"
                    "Your trade (Iron Condor):\n"
                    f"  • Sell a put above the bottom wall (~{snap.spx_price - width*2:,.0f})\n"
                    f"  • Sell a call below the top wall (~{snap.spx_price + width*2:,.0f})\n"
                    "  • Buy a put even lower (safety net)\n"
                    "  • Buy a call even higher (safety net)\n\n"
                    "You're betting the ball stays between the walls.\n"
                    "If it stays in the middle, you collect from BOTH sides."
                )

        def _trade_setup(self, snap: MarketSnapshot, width: int) -> str:
            if snap.vix < 18:
                return (
                    "🚫  NO TRADE RIGHT NOW\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    f"VIX is only {snap.vix:.1f}. That's too low.\n\n"
                    "Why? Because nobody is scared. Nobody is buying insurance.\n"
                    "So there's nobody to pay YOU.\n\n"
                    "What to do instead:\n"
                    "  1. Wait for a red day (market drops 1-2%)\n"
                    "  2. Watch VIX climb above 18\n"
                    "  3. Then open the dashboard again\n\n"
                    f"Estimated time: {snap.time_to_entry}"
                )

            credit_est = width * 0.20
            max_risk = (width * 100) - (credit_est * 100)

            if snap.trend == "bullish":
                return (
                    "🎯  BULL PUT SPREAD — Step by Step\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    "THE BET: SPX stays above your short put.\n\n"
                    f"1. In Fidelity, search 'SPX' → Options\n"
                    f"2. Pick expiration: ~35 days out\n"
                    f"3. Find the strike around {snap.spx_price - width*2:,.0f}\n"
                    f"   (this is your SHORT put — the one you SELL)\n"
                    f"4. Find the strike around {snap.spx_price - width*3:,.0f}\n"
                    f"   (this is your LONG put — the one you BUY for safety)\n"
                    f"5. You collect roughly ${credit_est:.0f} × 100 = ${credit_est*100:.0f} per contract\n"
                    f"6. Your max risk: ${max_risk:.0f} per contract\n"
                    f"7. Close the trade when you've kept 50% (${credit_est*50:.0f})\n\n"
                    f"Think of it like this:\n"
                    f"You're selling flood insurance to someone who lives on a hill.\n"
                    f"If it doesn't flood, you keep the premium.\n"
                    f"If it DOES flood (SPX drops through your strike),\n"
                    f"your own insurance (the long put) kicks in and caps your loss."
                )
            elif snap.trend == "bearish":
                return (
                    "🎯  BEAR CALL SPREAD — Step by Step\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    "THE BET: SPX stays below your short call.\n\n"
                    f"1. In Fidelity, search 'SPX' → Options\n"
                    f"2. Pick expiration: ~35 days out\n"
                    f"3. Find the strike around {snap.spx_price + width*2:,.0f}\n"
                    f"   (this is your SHORT call — the one you SELL)\n"
                    f"4. Find the strike around {snap.spx_price + width*3:,.0f}\n"
                    f"   (this is your LONG call — the one you BUY for safety)\n"
                    f"5. You collect roughly ${credit_est:.0f} × 100 = ${credit_est*100:.0f} per contract\n"
                    f"6. Your max risk: ${max_risk:.0f} per contract\n"
                    f"7. Close at 50% profit\n\n"
                    f"Think of it like this:\n"
                    f"You're selling rocket insurance to someone on the ground.\n"
                    f"If they don't blast off (SPX stays below your strike),\n"
                    f"you keep the money. If they DO blast off, your safety net saves you."
                )
            else:
                return (
                    "🎯  IRON CONDOR — Step by Step\n"
                    "━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
                    "THE BET: SPX stays in the middle. You collect from BOTH sides.\n\n"
                    f"1. In Fidelity, search 'SPX' → Options\n"
                    f"2. Pick expiration: ~35 days out\n"
                    f"3. SELL a put around {snap.spx_price - width*2:,.0f}\n"
                    f"4. BUY a put around {snap.spx_price - width*3:,.0f} (safety net)\n"
                    f"5. SELL a call around {snap.spx_price + width*2:,.0f}\n"
                    f"6. BUY a call around {snap.spx_price + width*3:,.0f} (safety net)\n"
                    f"7. You collect roughly ${credit_est*1.5:.0f} × 100 = ${credit_est*150:.0f} per contract\n"
                    f"8. Your max risk: ~${max_risk*1.5:.0f} per contract\n"
                    f"9. Close at 50% profit\n\n"
                    f"Think of it like this:\n"
                    f"You're the house at a casino.\n"
                    f"You win if the ball (SPX) lands in the middle of the table.\n"
                    f"You lose only if it lands on 0 or 00 (breaks your outer strikes)."
                )

        def closeEvent(self, event):
            self.timer.stop()
            event.accept()


    _dashboard: OptionsDashboard | None = None

    def show_dashboard(engine: OptionsEngine, parent=None):
        global _dashboard
        if _dashboard is None or not _dashboard.isVisible():
            _dashboard = OptionsDashboard(engine, parent=parent)
        _dashboard.show()
        _dashboard.raise_()
        _dashboard.activateWindow()
        return _dashboard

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
