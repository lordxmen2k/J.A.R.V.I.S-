"""
JARVIS Options Trade Simulator
==============================
Simulates options trades (credit spreads, debit spreads, iron condors,
long calls/puts, calendar spreads) with Fidelity-style tracking.

Self-contained module.  Only standard library + optional yfinance for
live price lookup.
"""

from __future__ import annotations

import json
import math
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Optional live price lookup
# ---------------------------------------------------------------------------
try:
    import yfinance as yf  # type: ignore[import-untyped]

    HAS_YFINANCE = True
except Exception:  # pragma: no cover
    HAS_YFINANCE = False

# ---------------------------------------------------------------------------
# Data Model
# ---------------------------------------------------------------------------


@dataclass
class SimulatedTrade:
    id: str              # UUID
    ticker: str          # "SPX", "AAPL", etc.
    strategy: str        # "Bull Put Spread", "Bear Call Spread", "Iron Condor", "Long Call", "Long Put", "Calendar Spread"
    side: str            # "CREDIT" or "DEBIT"
    short_put: float | None
    long_put: float | None
    short_call: float | None
    long_call: float | None
    entry_credit: float  # per contract (credit received or debit paid)
    quantity: int        # number of contracts
    entry_date: str      # ISO date
    expiration_date: str # ISO date
    entry_underlying: float
    dte_at_entry: int
    status: str          # "OPEN", "CLOSED_AT_PROFIT", "CLOSED_AT_LOSS", "EXPIRED", "ROLLED"
    close_date: str | None
    close_credit: float | None  # credit to close (or sale price for longs)
    profit_loss: float | None
    profit_loss_pct: float | None
    notes: str
    is_stock: bool


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class _DateTimeEncoder(json.JSONEncoder):
    def default(self, obj: Any) -> Any:
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, Path):
            return str(obj)
        return super().default(obj)


def _parse_iso_date(date_str: str) -> datetime:
    """Parse an ISO date string to a datetime object."""
    date_str = date_str.strip().replace("Z", "+00:00")
    if "T" not in date_str and len(date_str) == 10:
        return datetime.strptime(date_str, "%Y-%m-%d")
    try:
        return datetime.fromisoformat(date_str)
    except ValueError:
        for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                return datetime.strptime(date_str, fmt)
            except ValueError:
                continue
        raise ValueError(f"Unable to parse date: {date_str}")


def _today() -> datetime:
    """Return the current datetime."""
    return datetime.now()


def _trade_to_dict(trade: SimulatedTrade) -> dict[str, Any]:
    """Serialize a SimulatedTrade to a plain dictionary."""
    return asdict(trade)


def _trade_from_dict(data: dict[str, Any]) -> SimulatedTrade | None:
    """Deserialize a dictionary to a SimulatedTrade."""
    try:
        return SimulatedTrade(**data)
    except Exception:
        return None


def _get_width(trade: SimulatedTrade) -> float:
    """Return the spread width (in dollars) for the trade strategy."""
    if trade.strategy == "Bull Put Spread":
        return (trade.short_put or 0.0) - (trade.long_put or 0.0)
    if trade.strategy == "Bear Call Spread":
        return (trade.long_call or 0.0) - (trade.short_call or 0.0)
    if trade.strategy == "Iron Condor":
        put_width = (trade.short_put or 0.0) - (trade.long_put or 0.0)
        call_width = (trade.long_call or 0.0) - (trade.short_call or 0.0)
        return put_width + call_width
    return 0.0


def _compute_max_profit(trade: SimulatedTrade) -> float:
    """Compute max profit in dollars."""
    if trade.is_stock:
        return float("inf")
    if trade.side == "CREDIT":
        return trade.entry_credit * 100.0 * trade.quantity
    if trade.strategy == "Long Call":
        return 999_999.99  # theoretically infinite
    if trade.strategy == "Long Put":
        strike = trade.long_put or 0.0
        return max(0.0, (strike * 100.0 - trade.entry_credit * 100.0) * trade.quantity)
    # Calendar / generic debit
    return trade.entry_credit * 100.0 * trade.quantity


def _compute_max_loss(trade: SimulatedTrade) -> float:
    """Compute max loss in dollars."""
    if trade.is_stock:
        return trade.entry_credit * trade.quantity
    width = _get_width(trade)
    if trade.strategy == "Iron Condor":
        sp = trade.short_put or 0.0
        lp = trade.long_put or 0.0
        sc = trade.short_call or 0.0
        lc = trade.long_call or 0.0
        put_width = sp - lp
        call_width = lc - sc
        return (max(put_width, call_width) * 100.0 - trade.entry_credit * 100.0) * trade.quantity
    if trade.side == "CREDIT":
        if width > 0.0:
            return (width * 100.0 - trade.entry_credit * 100.0) * trade.quantity
        return trade.entry_credit * 100.0 * trade.quantity
    # Debit / long options
    return trade.entry_credit * 100.0 * trade.quantity


def _compute_breakeven(trade: SimulatedTrade, current_underlying: float | None = None) -> float:
    """Compute the breakeven underlying price."""
    if trade.strategy == "Bull Put Spread" and trade.short_put is not None:
        return trade.short_put - trade.entry_credit
    if trade.strategy == "Bear Call Spread" and trade.short_call is not None:
        return trade.short_call + trade.entry_credit
    if trade.strategy == "Iron Condor":
        if trade.short_put is None or trade.short_call is None:
            return 0.0
        low_be = trade.short_put - trade.entry_credit
        high_be = trade.short_call + trade.entry_credit
        if current_underlying is not None:
            return low_be if abs(current_underlying - low_be) < abs(current_underlying - high_be) else high_be
        return low_be
    if trade.strategy == "Long Call" and trade.long_call is not None:
        return trade.long_call + trade.entry_credit
    if trade.strategy == "Long Put" and trade.long_put is not None:
        return trade.long_put - trade.entry_credit
    if trade.strategy == "Calendar Spread":
        strikes = [s for s in (trade.short_put, trade.long_put, trade.short_call, trade.long_call) if s is not None]
        return sum(strikes) / len(strikes) if strikes else trade.entry_underlying
    return trade.entry_underlying


def _sanitize_for_json(obj: Any) -> Any:
    """Replace inf/nan with strings so json.dump never crashes."""
    if isinstance(obj, dict):
        return {k: _sanitize_for_json(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_for_json(v) for v in obj]
    if isinstance(obj, float):
        if math.isinf(obj):
            return "Infinity"
        if math.isnan(obj):
            return "NaN"
    return obj


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def validate_trade_inputs(data: dict[str, Any]) -> tuple[bool, str]:
    """
    Validate trade entry fields. Returns (is_valid, error_message).

    Checks:
    - Ticker is not empty
    - Strikes are positive and make sense (short closer to price than long)
    - Credit/debit > 0
    - Quantity >= 1
    - Expiration is in the future
    - DTE is 1-90 days (warning if outside 30-45)
    """
    ticker = data.get("ticker", "")
    if not ticker or not isinstance(ticker, str):
        return False, "Ticker must be a non-empty string."

    strategy = data.get("strategy", "")
    valid_strategies = {
        "Bull Put Spread",
        "Bear Call Spread",
        "Iron Condor",
        "Long Call",
        "Long Put",
        "Calendar Spread",
    }
    if strategy not in valid_strategies:
        return False, f"Strategy must be one of {valid_strategies}."

    side = data.get("side", "")
    if side not in {"CREDIT", "DEBIT"}:
        return False, "Side must be 'CREDIT' or 'DEBIT'."

    entry_credit = float(data.get("entry_credit", 0.0))
    if entry_credit <= 0:
        return False, "Entry credit/debit must be greater than 0."

    quantity = int(data.get("quantity", 0))
    if quantity < 1:
        return False, "Quantity must be at least 1."

    entry_underlying = float(data.get("entry_underlying", 0.0))
    if entry_underlying <= 0:
        return False, "Entry underlying price must be greater than 0."

    # Strike validation helpers
    short_put = data.get("short_put")
    long_put = data.get("long_put")
    short_call = data.get("short_call")
    long_call = data.get("long_call")

    def _check_strike(name: str, value: Any) -> tuple[bool, str]:
        if value is not None and (not isinstance(value, (int, float)) or value <= 0):
            return False, f"{name} must be a positive number."
        return True, ""

    for name, val in (
        ("short_put", short_put),
        ("long_put", long_put),
        ("short_call", short_call),
        ("long_call", long_call),
    ):
        ok, msg = _check_strike(name, val)
        if not ok:
            return False, msg

    # Strategy-specific ordering
    if strategy == "Bull Put Spread":
        if short_put is None or long_put is None:
            return False, "Bull Put Spread requires short_put and long_put."
        if short_put <= long_put:
            return False, "short_put must be greater than long_put for a Bull Put Spread."
    elif strategy == "Bear Call Spread":
        if short_call is None or long_call is None:
            return False, "Bear Call Spread requires short_call and long_call."
        if short_call >= long_call:
            return False, "short_call must be less than long_call for a Bear Call Spread."
    elif strategy == "Iron Condor":
        if None in (short_put, long_put, short_call, long_call):
            return False, "Iron Condor requires all four strikes."
        if short_put <= long_put:
            return False, "short_put must be greater than long_put."
        if short_call >= long_call:
            return False, "short_call must be less than long_call."
        if short_put >= short_call:
            return False, "Put wing must be below call wing."
    elif strategy == "Long Call":
        if long_call is None:
            return False, "Long Call requires a long_call strike."
    elif strategy == "Long Put":
        if long_put is None:
            return False, "Long Put requires a long_put strike."
    elif strategy == "Calendar Spread":
        if all(v is None for v in (short_put, long_put, short_call, long_call)):
            return False, "Calendar Spread requires at least one strike."

    # Expiration checks
    expiration_date = data.get("expiration_date", "")
    try:
        exp_dt = _parse_iso_date(expiration_date)
    except Exception:
        return False, "expiration_date must be a valid ISO date string."

    if exp_dt.date() < _today().date():
        return False, "Expiration date must be in the future."

    dte = int(data.get("dte_at_entry", 0))
    if dte < 1 or dte > 90:
        return False, "DTE at entry must be between 1 and 90 days."

    return True, ""


# ---------------------------------------------------------------------------
# P&L Engine
# ---------------------------------------------------------------------------


def calculate_current_pl(
    trade: SimulatedTrade,
    current_underlying: float,
    current_vix: float | None = None,
    reference_date: datetime | None = None,
) -> dict[str, Any]:
    """
    Returns estimated current P&L metrics for an open or closed trade.

    Returned dict keys:
    - current_value: estimated current value per contract
    - unrealized_pl: total $ P&L
    - unrealized_pl_pct: % of max profit (or initial debit for longs)
    - days_held: int
    - dte_remaining: int
    - is_at_profit_target: bool (>= 50% of max profit)
    - is_at_stop_loss: bool (>= 200% of entry credit or beyond long strike)
    - breakeven: float
    - max_profit: float
    - max_loss: float
    - status_text: str (e.g. "Winning +$125 (50%)")
    - price_safe: bool
    - distance_to_short: float  # % away from short strike
    """
    if trade.status != "OPEN":
        return {
            "current_value": round(trade.close_credit or 0.0, 2),
            "unrealized_pl": round(trade.profit_loss or 0.0, 2),
            "unrealized_pl_pct": round(trade.profit_loss_pct or 0.0, 2),
            "days_held": 0,
            "dte_remaining": 0,
            "is_at_profit_target": False,
            "is_at_stop_loss": False,
            "breakeven": round(_compute_breakeven(trade, current_underlying), 2),
            "max_profit": round(_compute_max_profit(trade), 2),
            "max_loss": round(_compute_max_loss(trade), 2),
            "status_text": "Closed",
            "price_safe": False,
            "distance_to_short": 0.0,
        }

    now = reference_date if reference_date is not None else _today()
    try:
        entry_dt = _parse_iso_date(trade.entry_date)
    except Exception:
        entry_dt = now
    try:
        exp_dt = _parse_iso_date(trade.expiration_date)
    except Exception:
        exp_dt = now + timedelta(days=trade.dte_at_entry)

    days_held = max(0, (now.date() - entry_dt.date()).days)
    dte_remaining = max(0, (exp_dt.date() - now.date()).days)

    max_profit = _compute_max_profit(trade)
    max_loss = _compute_max_loss(trade)
    breakeven = _compute_breakeven(trade, current_underlying)

    current_value = 0.0
    price_safe = False
    distance_to_short = 0.0

    # ------------------------------------------------------------------
    # Stock (simplified)
    # ------------------------------------------------------------------
    if trade.is_stock:
        current_value = current_underlying
        price_safe = current_underlying >= trade.entry_underlying
        distance_to_short = (
            ((current_underlying - trade.entry_underlying) / trade.entry_underlying) * 100.0
            if trade.entry_underlying else 0.0
        )

    # ------------------------------------------------------------------
    # Bull Put Spread (credit)
    # ------------------------------------------------------------------
    elif trade.strategy == "Bull Put Spread":
        sp = trade.short_put or 0.0
        lp = trade.long_put or 0.0
        width = sp - lp
        distance_to_short = ((current_underlying - sp) / sp) * 100.0 if sp else 0.0
        buffer = sp * 0.01

        if current_underlying >= sp + buffer:
            price_safe = True
            ratio = dte_remaining / max(trade.dte_at_entry, 1)
            current_value = trade.entry_credit * math.sqrt(ratio)
            if dte_remaining <= 21:
                current_value *= math.sqrt(dte_remaining / 21.0)
            current_value = max(0.0, min(trade.entry_credit, current_value))
        elif current_underlying <= lp:
            current_value = width
        else:
            fraction = (sp - current_underlying) / width if width > 0 else 0.0
            current_value = trade.entry_credit + fraction * (width - trade.entry_credit)

    # ------------------------------------------------------------------
    # Bear Call Spread (credit)
    # ------------------------------------------------------------------
    elif trade.strategy == "Bear Call Spread":
        sc = trade.short_call or 0.0
        lc = trade.long_call or 0.0
        width = lc - sc
        distance_to_short = ((current_underlying - sc) / sc) * 100.0 if sc else 0.0
        buffer = sc * 0.01

        if current_underlying <= sc - buffer:
            price_safe = True
            ratio = dte_remaining / max(trade.dte_at_entry, 1)
            current_value = trade.entry_credit * math.sqrt(ratio)
            if dte_remaining <= 21:
                current_value *= math.sqrt(dte_remaining / 21.0)
            current_value = max(0.0, min(trade.entry_credit, current_value))
        elif current_underlying >= lc:
            current_value = width
        else:
            fraction = (current_underlying - sc) / width if width > 0 else 0.0
            current_value = trade.entry_credit + fraction * (width - trade.entry_credit)

    # ------------------------------------------------------------------
    # Iron Condor (credit)
    # ------------------------------------------------------------------
    elif trade.strategy == "Iron Condor":
        sp = trade.short_put or 0.0
        lp = trade.long_put or 0.0
        sc = trade.short_call or 0.0
        lc = trade.long_call or 0.0
        put_width = sp - lp
        call_width = lc - sc

        put_buffer = sp * 0.01
        call_buffer = sc * 0.01

        ratio = dte_remaining / max(trade.dte_at_entry, 1)
        safe_value = trade.entry_credit * math.sqrt(ratio)
        if dte_remaining <= 21:
            safe_value *= math.sqrt(dte_remaining / 21.0)
        safe_value = max(0.0, min(trade.entry_credit, safe_value))

        if current_underlying >= sp + put_buffer and current_underlying <= sc - call_buffer:
            price_safe = True
            current_value = safe_value
            dist_put = ((current_underlying - sp) / sp) * 100.0 if sp else 0.0
            dist_call = ((current_underlying - sc) / sc) * 100.0 if sc else 0.0
            distance_to_short = min(abs(dist_put), abs(dist_call))
        elif current_underlying < sp and current_underlying > lp:
            fraction = (sp - current_underlying) / put_width if put_width > 0 else 0.0
            current_value = safe_value + fraction * (put_width - safe_value)
            distance_to_short = ((current_underlying - sp) / sp) * 100.0 if sp else 0.0
        elif current_underlying <= lp:
            current_value = put_width
            distance_to_short = ((current_underlying - sp) / sp) * 100.0 if sp else 0.0
        elif current_underlying > sc and current_underlying < lc:
            fraction = (current_underlying - sc) / call_width if call_width > 0 else 0.0
            current_value = safe_value + fraction * (call_width - safe_value)
            distance_to_short = ((current_underlying - sc) / sc) * 100.0 if sc else 0.0
        elif current_underlying >= lc:
            current_value = call_width
            distance_to_short = ((current_underlying - sc) / sc) * 100.0 if sc else 0.0
        else:
            current_value = safe_value
            distance_to_short = 0.0

    # ------------------------------------------------------------------
    # Long Call (debit)
    # ------------------------------------------------------------------
    elif trade.strategy == "Long Call":
        strike = trade.long_call or 0.0
        distance_to_short = ((current_underlying - strike) / strike) * 100.0 if strike else 0.0
        intrinsic = max(0.0, current_underlying - strike)
        time_value = 0.0
        if dte_remaining > 0 and trade.dte_at_entry > 0:
            intrinsic_at_entry = max(0.0, trade.entry_underlying - strike)
            time_value_at_entry = max(0.0, trade.entry_credit - intrinsic_at_entry)
            time_value = time_value_at_entry * (dte_remaining / trade.dte_at_entry)
            if current_vix is not None and current_vix > 0.0:
                time_value *= math.sqrt(current_vix / 20.0)
        current_value = intrinsic + time_value
        price_safe = current_underlying > strike

    # ------------------------------------------------------------------
    # Long Put (debit)
    # ------------------------------------------------------------------
    elif trade.strategy == "Long Put":
        strike = trade.long_put or 0.0
        distance_to_short = ((strike - current_underlying) / strike) * 100.0 if strike else 0.0
        intrinsic = max(0.0, strike - current_underlying)
        time_value = 0.0
        if dte_remaining > 0 and trade.dte_at_entry > 0:
            intrinsic_at_entry = max(0.0, strike - trade.entry_underlying)
            time_value_at_entry = max(0.0, trade.entry_credit - intrinsic_at_entry)
            time_value = time_value_at_entry * (dte_remaining / trade.dte_at_entry)
            if current_vix is not None and current_vix > 0.0:
                time_value *= math.sqrt(current_vix / 20.0)
        current_value = intrinsic + time_value
        price_safe = current_underlying < strike

    # ------------------------------------------------------------------
    # Calendar Spread (debit, simplified)
    # ------------------------------------------------------------------
    elif trade.strategy == "Calendar Spread":
        strikes = [s for s in (trade.short_put, trade.long_put, trade.short_call, trade.long_call) if s is not None]
        avg_strike = sum(strikes) / len(strikes) if strikes else trade.entry_underlying
        distance_to_short = (
            ((current_underlying - avg_strike) / avg_strike) * 100.0 if avg_strike else 0.0
        )
        price_safe = abs(current_underlying - avg_strike) <= avg_strike * 0.02
        ratio = dte_remaining / max(trade.dte_at_entry, 1)
        if price_safe:
            current_value = trade.entry_credit * (1.0 + 0.5 * (1.0 - ratio))
        else:
            current_value = trade.entry_credit * ratio
        current_value = max(0.0, current_value)

    # ------------------------------------------------------------------
    # Fallback
    # ------------------------------------------------------------------
    else:
        current_value = trade.entry_credit

    # ------------------------------------------------------------------
    # P&L calculation
    # ------------------------------------------------------------------
    if trade.side == "CREDIT":
        unrealized_pl = (trade.entry_credit - current_value) * 100.0 * trade.quantity
    else:
        unrealized_pl = (current_value - trade.entry_credit) * 100.0 * trade.quantity

    if max_profit != float("inf") and max_profit > 0.0:
        unrealized_pl_pct = (unrealized_pl / max_profit) * 100.0
    elif trade.side == "DEBIT" and trade.entry_credit > 0.0:
        unrealized_pl_pct = (unrealized_pl / (trade.entry_credit * 100.0 * trade.quantity)) * 100.0
    else:
        unrealized_pl_pct = 0.0

    # Profit target
    is_at_profit_target = False
    if trade.side == "CREDIT":
        is_at_profit_target = unrealized_pl >= 0.5 * max_profit
    else:
        if trade.strategy in ("Long Call", "Long Put"):
            is_at_profit_target = current_value >= 1.5 * trade.entry_credit
        else:
            mp = _compute_max_profit(trade)
            is_at_profit_target = unrealized_pl >= 0.5 * mp if mp != float("inf") else False

    # Stop loss
    is_at_stop_loss = False
    if trade.side == "CREDIT":
        is_at_stop_loss = unrealized_pl <= -2.0 * trade.entry_credit * 100.0 * trade.quantity
        if trade.strategy == "Bull Put Spread" and trade.long_put is not None and current_underlying <= trade.long_put:
            is_at_stop_loss = True
        elif trade.strategy == "Bear Call Spread" and trade.long_call is not None and current_underlying >= trade.long_call:
            is_at_stop_loss = True
        elif trade.strategy == "Iron Condor":
            if (trade.long_put is not None and current_underlying <= trade.long_put) or \
               (trade.long_call is not None and current_underlying >= trade.long_call):
                is_at_stop_loss = True
    else:
        is_at_stop_loss = unrealized_pl <= -trade.entry_credit * 100.0 * trade.quantity
        if trade.strategy == "Long Call" and trade.long_call is not None and current_underlying <= trade.long_call * 0.8:
            is_at_stop_loss = True
        elif trade.strategy == "Long Put" and trade.long_put is not None and current_underlying >= trade.long_put * 1.2:
            is_at_stop_loss = True

    pl_sign = "+" if unrealized_pl >= 0 else ""
    status_text = f"{'Winning' if unrealized_pl >= 0 else 'Losing'} {pl_sign}${unrealized_pl:.0f} ({unrealized_pl_pct:.0f}%)"

    return {
        "current_value": round(current_value, 2),
        "unrealized_pl": round(unrealized_pl, 2),
        "unrealized_pl_pct": round(unrealized_pl_pct, 2),
        "days_held": days_held,
        "dte_remaining": dte_remaining,
        "is_at_profit_target": is_at_profit_target,
        "is_at_stop_loss": is_at_stop_loss,
        "breakeven": round(breakeven, 2),
        "max_profit": round(max_profit, 2) if max_profit != float("inf") else max_profit,
        "max_loss": round(max_loss, 2),
        "status_text": status_text,
        "price_safe": price_safe,
        "distance_to_short": round(distance_to_short, 2),
    }


# ---------------------------------------------------------------------------
# Expiration Simulator
# ---------------------------------------------------------------------------


def simulate_expiration(trade: SimulatedTrade, underlying_at_exp: float) -> dict[str, Any]:
    """
    Determine trade outcome at expiration.

    Returns outcome dict with keys:
    - final_value_per_contract
    - profit_loss
    - profit_loss_pct
    - max_profit
    - max_loss
    - status
    - underlying_at_expiration
    """
    max_profit = _compute_max_profit(trade)
    max_loss = _compute_max_loss(trade)
    current_value = 0.0
    status = "EXPIRED"

    if trade.is_stock:
        current_value = underlying_at_exp
        status = "EXPIRED"

    elif trade.strategy == "Bull Put Spread":
        sp = trade.short_put or 0.0
        lp = trade.long_put or 0.0
        width = sp - lp
        if underlying_at_exp >= sp:
            current_value = 0.0
            status = "EXPIRED"
        elif underlying_at_exp <= lp:
            current_value = width
            status = "EXPIRED_AT_MAX_LOSS"
        else:
            current_value = sp - underlying_at_exp
            status = "EXPIRED_PARTIAL_LOSS"

    elif trade.strategy == "Bear Call Spread":
        sc = trade.short_call or 0.0
        lc = trade.long_call or 0.0
        width = lc - sc
        if underlying_at_exp <= sc:
            current_value = 0.0
            status = "EXPIRED"
        elif underlying_at_exp >= lc:
            current_value = width
            status = "EXPIRED_AT_MAX_LOSS"
        else:
            current_value = underlying_at_exp - sc
            status = "EXPIRED_PARTIAL_LOSS"

    elif trade.strategy == "Iron Condor":
        sp = trade.short_put or 0.0
        lp = trade.long_put or 0.0
        sc = trade.short_call or 0.0
        lc = trade.long_call or 0.0
        put_width = sp - lp
        call_width = lc - sc

        if underlying_at_exp >= sp and underlying_at_exp <= sc:
            current_value = 0.0
            status = "EXPIRED"
        elif underlying_at_exp < sp and underlying_at_exp > lp:
            current_value = sp - underlying_at_exp
            status = "EXPIRED_PUT_SIDE_LOSS"
        elif underlying_at_exp <= lp:
            current_value = put_width
            status = "EXPIRED_AT_MAX_LOSS"
        elif underlying_at_exp > sc and underlying_at_exp < lc:
            current_value = underlying_at_exp - sc
            status = "EXPIRED_CALL_SIDE_LOSS"
        elif underlying_at_exp >= lc:
            current_value = call_width
            status = "EXPIRED_AT_MAX_LOSS"

    elif trade.strategy == "Long Call":
        strike = trade.long_call or 0.0
        current_value = max(0.0, underlying_at_exp - strike)
        status = "EXPIRED_ITM" if current_value > 0 else "EXPIRED_WORTHLESS"

    elif trade.strategy == "Long Put":
        strike = trade.long_put or 0.0
        current_value = max(0.0, strike - underlying_at_exp)
        status = "EXPIRED_ITM" if current_value > 0 else "EXPIRED_WORTHLESS"

    elif trade.strategy == "Calendar Spread":
        strikes = [s for s in (trade.short_put, trade.long_put, trade.short_call, trade.long_call) if s is not None]
        avg_strike = sum(strikes) / len(strikes) if strikes else trade.entry_underlying
        if abs(underlying_at_exp - avg_strike) <= avg_strike * 0.05:
            current_value = max(0.0, trade.entry_credit * 0.5)
            status = "EXPIRED"
        else:
            current_value = 0.0
            status = "EXPIRED_WORTHLESS"

    if trade.side == "CREDIT":
        profit_loss = (trade.entry_credit - current_value) * 100.0 * trade.quantity
    else:
        profit_loss = (current_value - trade.entry_credit) * 100.0 * trade.quantity

    if max_profit != float("inf") and max_profit > 0.0:
        profit_loss_pct = (profit_loss / max_profit) * 100.0
    elif trade.side == "DEBIT" and trade.entry_credit > 0.0:
        profit_loss_pct = (profit_loss / (trade.entry_credit * 100.0 * trade.quantity)) * 100.0
    else:
        profit_loss_pct = 0.0

    return {
        "final_value_per_contract": round(current_value, 2),
        "profit_loss": round(profit_loss, 2),
        "profit_loss_pct": round(profit_loss_pct, 2),
        "max_profit": round(max_profit, 2) if max_profit != float("inf") else max_profit,
        "max_loss": round(max_loss, 2),
        "status": status,
        "underlying_at_expiration": underlying_at_exp,
    }


# ---------------------------------------------------------------------------
# Live price helper
# ---------------------------------------------------------------------------


def get_live_price(ticker: str) -> float | None:
    """
    Fetch the latest closing price for *ticker* via yfinance.

    Handles SPX / VIX mapping and missing yfinance gracefully.
    Returns ``None`` on failure.
    """
    if not HAS_YFINANCE:
        return None
    try:
        sym = ticker.upper()
        if sym in ("SPX", "SPXW"):
            sym = "^GSPC"
        elif sym == "VIX":
            sym = "^VIX"
        t = yf.Ticker(sym)
        hist = t.history(period="1d")
        if not hist.empty:
            return float(hist["Close"].iloc[-1])
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# TradeSimulator
# ---------------------------------------------------------------------------


class TradeSimulator:
    """
    Persistent in-memory + JSON-file simulator for options trades.

    Stores all trades in ``outputs/options_trades/trades.json`` and writes
    daily snapshots to ``outputs/options_trades/snapshots/``.
    """

    def __init__(self) -> None:
        self.trades_dir = Path("outputs/options_trades")
        self.trades_file = self.trades_dir / "trades.json"
        self.snapshots_dir = self.trades_dir / "snapshots"
        self.trades_dir.mkdir(parents=True, exist_ok=True)
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        self._trades: list[SimulatedTrade] = []
        self._load()

    def _load(self) -> None:
        """Load trades from disk."""
        if not self.trades_file.exists():
            self._trades = []
            return
        try:
            with open(self.trades_file, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, list):
                self._trades = [
                    t for t in (_trade_from_dict(item) for item in data) if t is not None
                ]
            else:
                self._trades = []
        except Exception:
            self._trades = []

    def _save(self) -> None:
        """Persist trades to disk."""
        try:
            payload = [_trade_to_dict(t) for t in self._trades]
            with open(self.trades_file, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2, cls=_DateTimeEncoder)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------

    def add_trade(self, trade: SimulatedTrade) -> str:
        """
        Add a new trade to the book.

        Automatically assigns an 8-char hex ID, forces status to ``OPEN``,
        and clears any close-related fields.

        Returns the assigned trade ID.
        """
        if not trade.id:
            trade.id = uuid.uuid4().hex[:8]
        trade.status = "OPEN"
        trade.close_date = None
        trade.close_credit = None
        trade.profit_loss = None
        trade.profit_loss_pct = None
        self._trades.append(trade)
        self._save()
        return trade.id

    def close_trade(
        self,
        trade_id: str,
        close_credit: float,
        notes: str = "",
    ) -> SimulatedTrade | None:
        """
        Close an open trade.

        Computes realized P&L, sets status to ``CLOSED_AT_PROFIT`` or
        ``CLOSED_AT_LOSS``, appends optional notes, and persists.

        Returns the updated trade, or ``None`` if not found / not open.
        """
        trade = self.get_trade(trade_id)
        if trade is None or trade.status != "OPEN":
            return None

        trade.close_credit = close_credit
        trade.close_date = datetime.now().isoformat()

        if trade.side == "CREDIT":
            trade.profit_loss = (trade.entry_credit - close_credit) * 100.0 * trade.quantity
        else:
            trade.profit_loss = (close_credit - trade.entry_credit) * 100.0 * trade.quantity

        mp = _compute_max_profit(trade)
        if mp != float("inf") and mp > 0.0:
            trade.profit_loss_pct = (trade.profit_loss / mp) * 100.0
        elif trade.side == "DEBIT" and trade.entry_credit > 0.0:
            trade.profit_loss_pct = (trade.profit_loss / (trade.entry_credit * 100.0 * trade.quantity)) * 100.0
        else:
            trade.profit_loss_pct = 0.0

        if (trade.profit_loss or 0.0) >= 0.0:
            trade.status = "CLOSED_AT_PROFIT"
        else:
            trade.status = "CLOSED_AT_LOSS"

        if notes:
            sep = "; " if trade.notes else ""
            trade.notes = f"{trade.notes}{sep}{notes}"

        self._save()
        return trade

    def update_trade(self, trade_id: str, **kwargs: Any) -> SimulatedTrade | None:
        """
        Update arbitrary fields on a trade.

        Only fields that exist on ``SimulatedTrade`` are written.
        Returns the updated trade, or ``None`` if not found.
        """
        trade = self.get_trade(trade_id)
        if trade is None:
            return None
        valid = {f.name for f in trade.__dataclass_fields__.values()}
        for key, value in kwargs.items():
            if key in valid:
                setattr(trade, key, value)
        self._save()
        return trade

    def get_trade(self, trade_id: str) -> SimulatedTrade | None:
        """Fetch a single trade by ID."""
        for t in self._trades:
            if t.id == trade_id:
                return t
        return None

    def get_open_trades(self) -> list[SimulatedTrade]:
        """Return all trades with status ``OPEN``."""
        return [t for t in self._trades if t.status == "OPEN"]

    def get_closed_trades(self) -> list[SimulatedTrade]:
        """Return all closed / expired / rolled trades."""
        closed = {"CLOSED_AT_PROFIT", "CLOSED_AT_LOSS", "EXPIRED", "ROLLED"}
        return [t for t in self._trades if t.status in closed]

    def delete_trade(self, trade_id: str) -> bool:
        """Remove a trade permanently. Returns ``True`` if found and deleted."""
        for idx, t in enumerate(self._trades):
            if t.id == trade_id:
                self._trades.pop(idx)
                self._save()
                return True
        return False

    # ------------------------------------------------------------------
    # Snapshot
    # ------------------------------------------------------------------

    def take_daily_snapshot(self, trade_id: str, underlying_price: float) -> dict[str, Any]:
        """
        Save a daily P&L snapshot for charting.

        Snapshot file: ``snapshots/{trade_id}_{YYYY-MM-DD}.json``
        """
        trade = self.get_trade(trade_id)
        if trade is None:
            return {}

        pl_data = calculate_current_pl(trade, underlying_price)
        snapshot = {
            "trade_id": trade_id,
            "date": datetime.now().isoformat(),
            "underlying_price": underlying_price,
            **pl_data,
        }

        date_str = datetime.now().strftime("%Y-%m-%d")
        snap_path = self.snapshots_dir / f"{trade_id}_{date_str}.json"
        try:
            with open(snap_path, "w", encoding="utf-8") as fh:
                json.dump(_sanitize_for_json(snapshot), fh, indent=2, cls=_DateTimeEncoder)
        except Exception:
            pass

        return snapshot

    # ------------------------------------------------------------------
    # Summary
    # ------------------------------------------------------------------

    def get_portfolio_summary(self) -> dict[str, Any]:
        """
        Return aggregated portfolio statistics.

        Keys:
        - total_trades
        - open_trades
        - closed_trades
        - total_realized_pl
        - total_unrealized_pl  (always 0.0; compute externally with live prices)
        - win_count
        - loss_count
        - win_rate
        - avg_winner
        - avg_loser
        - best_trade
        - worst_trade
        """
        closed = self.get_closed_trades()
        open_trades = self.get_open_trades()
        total_trades = len(self._trades)

        total_realized_pl = sum(t.profit_loss or 0.0 for t in closed)
        win_count = sum(1 for t in closed if (t.profit_loss or 0.0) > 0.0)
        loss_count = sum(1 for t in closed if (t.profit_loss or 0.0) < 0.0)

        winners = [t for t in closed if (t.profit_loss or 0.0) > 0.0]
        losers = [t for t in closed if (t.profit_loss or 0.0) < 0.0]

        avg_winner = (
            sum(t.profit_loss or 0.0 for t in winners) / len(winners)
            if winners else 0.0
        )
        avg_loser = (
            sum(t.profit_loss or 0.0 for t in losers) / len(losers)
            if losers else 0.0
        )

        best = max(closed, key=lambda t: t.profit_loss or 0.0) if closed else None
        worst = min(closed, key=lambda t: t.profit_loss or 0.0) if closed else None

        def _summarize(t: SimulatedTrade | None) -> dict[str, Any] | None:
            if t is None:
                return None
            return {
                "id": t.id,
                "ticker": t.ticker,
                "strategy": t.strategy,
                "profit_loss": t.profit_loss,
                "profit_loss_pct": t.profit_loss_pct,
            }

        return {
            "total_trades": total_trades,
            "open_trades": len(open_trades),
            "closed_trades": len(closed),
            "total_realized_pl": round(total_realized_pl, 2),
            "total_unrealized_pl": 0.0,
            "win_count": win_count,
            "loss_count": loss_count,
            "win_rate": round(win_count / len(closed), 4) if closed else 0.0,
            "avg_winner": round(avg_winner, 2),
            "avg_loser": round(avg_loser, 2),
            "best_trade": _summarize(best),
            "worst_trade": _summarize(worst),
        }


# ---------------------------------------------------------------------------
# Simulation Engine
# ---------------------------------------------------------------------------


def simulate_gbm_path(
    start_price: float,
    days: int,
    annual_volatility: float = 0.25,
    daily_drift: float = 0.0,
    seed: int | None = None,
) -> list[float]:
    """
    Generate a Geometric Brownian Motion price path.

    Parameters
    ----------
    start_price
        Starting underlying price.
    days
        Number of trading days to simulate.
    annual_volatility
        Annualized volatility (e.g. 0.25 for 25%).
    daily_drift
        Daily mean return (e.g. 0.0002 ≈ 5% annual).
    seed
        Optional RNG seed for reproducible paths.

    Returns
    -------
    list[float]
        Price for each simulated day (including day 0 = start_price).
    """
    import random

    if seed is not None:
        random.seed(seed)

    dt = 1.0 / 252.0  # one trading day
    sigma = annual_volatility
    prices: list[float] = [start_price]
    price = start_price

    for _ in range(days):
        z = random.gauss(0.0, 1.0)
        price *= math.exp((daily_drift - 0.5 * sigma * sigma) * dt + sigma * math.sqrt(dt) * z)
        price = max(0.01, price)  # prevent negative / zero
        prices.append(price)

    return prices


def explain_trade_status(trade: SimulatedTrade, pl_data: dict[str, Any]) -> str:
    """
    Return a human-readable explanation of what is happening with the trade.

    Example:
        "Price is $4.50 above the short put (180). Safe zone. Time decay is
         working in your favor. 12 DTE remaining."
    """
    parts: list[str] = []

    price_safe = pl_data.get("price_safe", False)
    distance = pl_data.get("distance_to_short", 0.0)
    dte = pl_data.get("dte_remaining", 0)
    days_held = pl_data.get("days_held", 0)
    unrealized_pl = pl_data.get("unrealized_pl", 0.0)
    unrealized_pl_pct = pl_data.get("unrealized_pl_pct", 0.0)
    current_value = pl_data.get("current_value", 0.0)
    breakeven = pl_data.get("breakeven", 0.0)

    # --- Strategy-specific wording ---
    if trade.strategy == "Bull Put Spread":
        sp = trade.short_put or 0.0
        lp = trade.long_put or 0.0
        if price_safe:
            parts.append(f"Price is ${abs(distance / 100.0 * sp):.2f} above the short put ({sp:.1f}). Safe zone.")
        else:
            parts.append(f"Price is ${abs(distance / 100.0 * sp):.2f} below the short put ({sp:.1f}). Danger zone.")
            if lp > 0 and pl_data.get("current_underlying", sp) <= lp:
                parts.append(f"Price has breached the long put ({lp:.1f}). Maximum loss zone.")

    elif trade.strategy == "Bear Call Spread":
        sc = trade.short_call or 0.0
        lc = trade.long_call or 0.0
        if price_safe:
            parts.append(f"Price is ${abs(distance / 100.0 * sc):.2f} below the short call ({sc:.1f}). Safe zone.")
        else:
            parts.append(f"Price is ${abs(distance / 100.0 * sc):.2f} above the short call ({sc:.1f}). Danger zone.")
            if lc > 0 and pl_data.get("current_underlying", sc) >= lc:
                parts.append(f"Price has breached the long call ({lc:.1f}). Maximum loss zone.")

    elif trade.strategy == "Iron Condor":
        sp = trade.short_put or 0.0
        sc = trade.short_call or 0.0
        underlying = pl_data.get("current_underlying", trade.entry_underlying)
        if underlying >= sp and underlying <= sc:
            parts.append(f"Price ${underlying:.2f} is between the short put ({sp:.1f}) and short call ({sc:.1f}). Profit zone.")
        elif underlying < sp:
            parts.append(f"Price ${underlying:.2f} is below the short put ({sp:.1f}). Put side in danger.")
        else:
            parts.append(f"Price ${underlying:.2f} is above the short call ({sc:.1f}). Call side in danger.")

    elif trade.strategy == "Long Call":
        strike = trade.long_call or 0.0
        underlying = pl_data.get("current_underlying", trade.entry_underlying)
        intrinsic = max(0.0, underlying - strike)
        time_val = max(0.0, current_value - intrinsic)
        if underlying > strike:
            parts.append(f"Price ${underlying:.2f} is ${underlying - strike:.2f} above strike ({strike:.1f}). In-the-money.")
        else:
            parts.append(f"Price ${underlying:.2f} is ${strike - underlying:.2f} below strike ({strike:.1f}). Out-of-the-money.")
        parts.append(f"Intrinsic value: ${intrinsic:.2f} | Time value: ${time_val:.2f} per share.")

    elif trade.strategy == "Long Put":
        strike = trade.long_put or 0.0
        underlying = pl_data.get("current_underlying", trade.entry_underlying)
        intrinsic = max(0.0, strike - underlying)
        time_val = max(0.0, current_value - intrinsic)
        if underlying < strike:
            parts.append(f"Price ${underlying:.2f} is ${strike - underlying:.2f} below strike ({strike:.1f}). In-the-money.")
        else:
            parts.append(f"Price ${underlying:.2f} is ${underlying - strike:.2f} above strike ({strike:.1f}). Out-of-the-money.")
        parts.append(f"Intrinsic value: ${intrinsic:.2f} | Time value: ${time_val:.2f} per share.")

    elif trade.is_stock:
        underlying = pl_data.get("current_underlying", trade.entry_underlying)
        change = ((underlying - trade.entry_underlying) / trade.entry_underlying) * 100.0 if trade.entry_underlying else 0.0
        parts.append(f"Stock price ${underlying:.2f} — {change:+.2f}% from entry.")

    # --- Generic P&L / time info ---
    if unrealized_pl >= 0:
        parts.append(f"P&L is +${unrealized_pl:.0f} ({unrealized_pl_pct:.0f}% of max profit).")
    else:
        parts.append(f"P&L is ${unrealized_pl:.0f} ({unrealized_pl_pct:.0f}%).")

    if dte > 0:
        parts.append(f"{dte} DTE remaining. Held for {days_held} day{'s' if days_held != 1 else ''}.")
    else:
        parts.append("Expired today.")

    if trade.side == "CREDIT" and dte <= 21:
        parts.append("Time decay accelerates — theta working fastest in final 3 weeks.")
    elif trade.side == "DEBIT" and dte <= 21:
        parts.append("Time decay is eating value — consider closing or rolling.")

    breakeven = pl_data.get("breakeven", 0.0)
    if breakeven > 0 and trade.strategy not in ("Long Call", "Long Put"):
        parts.append(f"Breakeven is ${breakeven:.2f}.")

    return " ".join(parts)


def simulate_trade_lifecycle(
    trade: SimulatedTrade,
    price_path: list[float],
    vix_path: list[float] | None = None,
) -> list[dict[str, Any]]:
    """
    Run a trade through a full price path day-by-day.

    Returns a list of daily snapshots (one per element in *price_path*).
    Each snapshot is the result of ``calculate_current_pl`` for that day,
    augmented with ``simulated_day`` and ``simulated_price``.
    """
    snapshots: list[dict[str, Any]] = []
    for day_idx, price in enumerate(price_path):
        vix = vix_path[day_idx] if vix_path else None
        pl_data = calculate_current_pl(trade, price, vix)
        pl_data["simulated_day"] = day_idx
        pl_data["simulated_price"] = round(price, 2)
        pl_data["explanation"] = explain_trade_status(trade, pl_data)
        snapshots.append(pl_data)
    return snapshots
