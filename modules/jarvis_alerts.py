# -*- coding: utf-8 -*-
"""
jarvis_alerts.py
════════════════════════════════════════════════════════════════════════════════
Anomaly Alert Engine for JARVIS Ghost v10: Proactive Intelligence.

Monitors a user-defined watch-list of stock tickers and surfaces alerts
when any of the following conditions are met:

  • Price drop   > 5 %  (intraday vs previous close)
  • Volume spike > 3×   (today's volume vs 20-day average)

Uses yfinance for data polling.  Gracefully degrades if yfinance is not
installed or a ticker fails to resolve.
════════════════════════════════════════════════════════════════════════════════
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Any

# ── Optional import ──
try:
    import yfinance as yf
    _HAS_YFINANCE = True
except Exception:  # pragma: no cover
    yf = None  # type: ignore[assignment]
    _HAS_YFINANCE = False

# ══════════════════════════════════════════════════════════════════════════════
#  CONFIG
# ══════════════════════════════════════════════════════════════════════════════

_SCRIPT_DIR = Path(__file__).parent.parent
ALERTS_FILE = _SCRIPT_DIR / "preferences" / "jarvis_alerts.json"
ALERTS_FILE.parent.mkdir(parents=True, exist_ok=True)

# Default alert thresholds
_DEFAULT_PRICE_DROP_PCT   = 5.0   # percent
_DEFAULT_VOLUME_SPIKE_MUL = 3.0   # multiplier


# ══════════════════════════════════════════════════════════════════════════════
#  DATA CLASSES
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class AlertThresholds:
    """Tunable thresholds per ticker (or global defaults)."""
    price_drop_pct: float = _DEFAULT_PRICE_DROP_PCT
    volume_spike_mul: float = _DEFAULT_VOLUME_SPIKE_MUL


@dataclass
class AlertMessage:
    """A single surfaced alert."""
    ticker: str
    alert_type: str          # "price_drop" | "volume_spike"
    headline: str
    severity: str            # "warning" | "critical" | "info"
    details: dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ══════════════════════════════════════════════════════════════════════════════
#  HELPERS
# ══════════════════════════════════════════════════════════════════════════════

def _load_state(path: Path) -> dict[str, Any]:
    """Hydrate watch-list and thresholds from disk."""
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "watchlist": [],
        "thresholds": {},
        "history": [],
    }


def _save_state(path: Path, state: dict[str, Any]) -> None:
    """Persist watch-list, thresholds, and alert history."""
    try:
        path.write_text(json.dumps(state, indent=2, default=str), encoding="utf-8")
    except Exception as exc:
        print(f"  [AlertEngine save warning: {exc}]", flush=True)


def _fetch_ticker_data(ticker: str) -> dict[str, Any] | None:
    """Pull today's price, prev close, and volume stats via yfinance."""
    if not _HAS_YFINANCE or yf is None:
        return None
    try:
        sym = ticker.upper()
        t = yf.Ticker(sym)
        # Enough history for a 20-day average
        hist = t.history(period="1mo")
        if hist.empty or len(hist) < 2:
            return None

        latest = hist.iloc[-1]
        prev = hist.iloc[-2]
        price = float(latest["Close"])
        prev_close = float(prev["Close"])
        volume = int(latest["Volume"])
        avg_vol = float(hist["Volume"].rolling(20).mean().iloc[-1])

        return {
            "symbol": sym,
            "price": price,
            "prev_close": prev_close,
            "change_pct": ((price - prev_close) / prev_close * 100)
            if prev_close else 0.0,
            "volume": volume,
            "avg_volume_20d": avg_vol,
        }
    except Exception:
        return None


# ══════════════════════════════════════════════════════════════════════════════
#  ALERT ENGINE
# ══════════════════════════════════════════════════════════════════════════════

class AlertEngine:
    """Monitor watched stocks and emit anomaly alerts."""

    def __init__(
        self,
        *,
        data_file: Path | str | None = None,
        default_thresholds: AlertThresholds | None = None,
    ) -> None:
        """
        Args:
            data_file:          path to JSON persistence file.
            default_thresholds: fallback thresholds when a ticker has none.
        """
        self.data_file = Path(data_file) if data_file else ALERTS_FILE
        self.default_thresholds = default_thresholds or AlertThresholds()

        state = _load_state(self.data_file)
        self._watchlist: list[str] = [t.upper() for t in state.get("watchlist", [])]
        self._thresholds: dict[str, dict[str, float]] = state.get("thresholds", {})
        self._history: list[dict[str, Any]] = state.get("history", [])

    # ── Persistence ─────────────────────────────────────────────────────────

    def _persist(self) -> None:
        """Write current state to disk."""
        state = {
            "watchlist": self._watchlist,
            "thresholds": self._thresholds,
            "history": self._history[-500:],  # keep last 500 alerts
        }
        _save_state(self.data_file, state)

    # ── Watch-list management ───────────────────────────────────────────────

    def add_watch(
        self,
        ticker: str,
        *,
        price_drop_pct: float | None = None,
        volume_spike_mul: float | None = None,
    ) -> None:
        """Add a ticker to the watch-list with optional custom thresholds.

        Args:
            ticker:            stock symbol, e.g. ``AAPL``.
            price_drop_pct:    override default price-drop threshold.
            volume_spike_mul:  override default volume-spike threshold.
        """
        sym = ticker.upper()
        if sym not in self._watchlist:
            self._watchlist.append(sym)

        custom: dict[str, float] = {}
        if price_drop_pct is not None:
            custom["price_drop_pct"] = price_drop_pct
        if volume_spike_mul is not None:
            custom["volume_spike_mul"] = volume_spike_mul
        if custom:
            self._thresholds[sym] = custom

        self._persist()

    def remove_watch(self, ticker: str) -> None:
        """Remove a ticker from the watch-list and clear its thresholds."""
        sym = ticker.upper()
        if sym in self._watchlist:
            self._watchlist.remove(sym)
        self._thresholds.pop(sym, None)
        self._persist()

    def list_watched(self) -> list[str]:
        """Return a copy of the current watch-list."""
        return self._watchlist.copy()

    def get_thresholds(self, ticker: str) -> AlertThresholds:
        """Return the effective thresholds for a ticker."""
        sym = ticker.upper()
        overrides = self._thresholds.get(sym, {})
        return AlertThresholds(
            price_drop_pct=overrides.get(
                "price_drop_pct", self.default_thresholds.price_drop_pct
            ),
            volume_spike_mul=overrides.get(
                "volume_spike_mul", self.default_thresholds.volume_spike_mul
            ),
        )

    # ── Alert checking ──────────────────────────────────────────────────────

    def check_alerts(self) -> list[AlertMessage]:
        """Poll every watched ticker and return a list of triggered alerts.

        Returns:
            list of :class:`AlertMessage` instances.
        """
        alerts: list[AlertMessage] = []

        if not self._watchlist:
            return alerts

        if not _HAS_YFINANCE:
            alerts.append(
                AlertMessage(
                    ticker="N/A",
                    alert_type="system",
                    headline="yfinance is not installed — cannot check alerts.",
                    severity="warning",
                )
            )
            return alerts

        for sym in self._watchlist:
            data = _fetch_ticker_data(sym)
            if data is None:
                continue

            th = self.get_thresholds(sym)

            # ── Price drop ──
            change_pct = data.get("change_pct", 0.0)
            if change_pct <= -th.price_drop_pct:
                alerts.append(
                    AlertMessage(
                        ticker=sym,
                        alert_type="price_drop",
                        headline=(
                            f"{sym} dropped {abs(change_pct):.2f}% "
                            f"(threshold {th.price_drop_pct}%)"
                        ),
                        severity="critical" if change_pct <= -10 else "warning",
                        details={
                            "price": data["price"],
                            "prev_close": data["prev_close"],
                            "change_pct": round(change_pct, 2),
                            "threshold_pct": th.price_drop_pct,
                        },
                    )
                )

            # ── Volume spike ──
            avg_vol = data.get("avg_volume_20d", 0)
            vol = data.get("volume", 0)
            if avg_vol and vol > avg_vol * th.volume_spike_mul:
                ratio = vol / avg_vol if avg_vol else 0.0
                alerts.append(
                    AlertMessage(
                        ticker=sym,
                        alert_type="volume_spike",
                        headline=(
                            f"{sym} volume spiked {ratio:.1f}× average "
                            f"(threshold {th.volume_spike_mul}×)"
                        ),
                        severity="warning",
                        details={
                            "volume": vol,
                            "avg_volume_20d": round(avg_vol, 2),
                            "ratio": round(ratio, 2),
                            "threshold_mul": th.volume_spike_mul,
                        },
                    )
                )

        # Persist history
        for a in alerts:
            self._history.append(a.to_dict())
        if alerts:
            self._persist()

        return alerts

    # ── History ─────────────────────────────────────────────────────────────

    def get_history(self, limit: int = 50) -> list[dict[str, Any]]:
        """Return the most recent alert history entries."""
        return self._history[-limit:]

    def clear_history(self) -> None:
        """Purge persisted alert history."""
        self._history.clear()
        self._persist()

    # ── Convenience formatting ──────────────────────────────────────────────

    def format_alerts(self, alerts: list[AlertMessage] | None = None) -> str:
        """Return a human-readable string of alerts (or run check if None)."""
        if alerts is None:
            alerts = self.check_alerts()
        if not alerts:
            return "No active alerts."
        lines = [f"{len(alerts)} alert(s) detected:"]
        for a in alerts:
            emoji = {"critical": "🚨", "warning": "⚠️", "info": "ℹ️"}.get(
                a.severity, "•"
            )
            lines.append(f"  {emoji} [{a.severity.upper()}] {a.headline}")
        return "\n".join(lines)


# ══════════════════════════════════════════════════════════════════════════════
#  Import-safe default instance
# ══════════════════════════════════════════════════════════════════════════════

_DEFAULT_ENGINE: AlertEngine | None = None

def get_engine(**kwargs) -> AlertEngine:
    """Return a singleton AlertEngine (lazy initialised)."""
    global _DEFAULT_ENGINE
    if _DEFAULT_ENGINE is None:
        _DEFAULT_ENGINE = AlertEngine(**kwargs)
    return _DEFAULT_ENGINE


if __name__ == "__main__":
    eng = AlertEngine()
    # Example watch-list
    eng.add_watch("SPY")
    eng.add_watch("AAPL", price_drop_pct=3.0)
    print("Watched tickers:", eng.list_watched())
    print(eng.format_alerts())
