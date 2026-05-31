# modules/jarvis_finance.py
# JARVIS Financial Advisor Module v4
# Fetches market data, performs technical analysis, and provides
# educational content on trading, options, futures, and portfolio building.
# ── DISCLAIMER: Educational information only. Not financial advice. ──

from __future__ import annotations

import re
import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

# ── ═══════════════════════════════════════════════════════════════════════
#  STOCK DATA FETCHING
#  Tries yfinance first, then falls back to web scraping.
# ═══════════════════════════════════════════════════════════════════════


def _try_yfinance(symbol: str) -> dict | None:
    """Fetch stock data via yfinance library if available.
    Resilient: history and info are fetched separately so a failure
    in one does not wipe out the other."""
    import yfinance as yf
    sym = symbol.upper()
    ticker = yf.Ticker(sym)

    # ── Step 1: historical price data (most reliable) ──
    try:
        hist = ticker.history(period="1y")
        if hist.empty:
            return None
    except Exception:
        return None

    latest = hist.iloc[-1]
    prev = hist.iloc[-2] if len(hist) > 1 else latest
    price = float(latest["Close"])
    prev_close = float(prev["Close"])
    change = price - prev_close
    change_pct = (change / prev_close) * 100 if prev_close else 0.0

    sma_20 = float(hist["Close"].rolling(20).mean().iloc[-1]) if len(hist) >= 20 else None
    sma_50 = float(hist["Close"].rolling(50).mean().iloc[-1]) if len(hist) >= 50 else None
    sma_200 = float(hist["Close"].rolling(200).mean().iloc[-1]) if len(hist) >= 200 else None

    avg_vol = float(hist["Volume"].rolling(20).mean().iloc[-1])
    vol = float(latest["Volume"])
    vol_spike = (vol / avg_vol) > 1.5 if avg_vol else False

    high_52 = float(hist["High"].max())
    low_52 = float(hist["Low"].min())
    rsi = _compute_rsi(hist["Close"])

    result = {
        "source": "yfinance",
        "symbol": sym,
        "price": round(price, 2),
        "change": round(change, 2),
        "change_pct": round(change_pct, 2),
        "prev_close": round(prev_close, 2),
        "volume": int(vol),
        "avg_volume_20d": int(avg_vol) if avg_vol else None,
        "volume_spike": vol_spike,
        "52_week_high": round(high_52, 2),
        "52_week_low": round(low_52, 2),
        "sma_20": round(sma_20, 2) if sma_20 else None,
        "sma_50": round(sma_50, 2) if sma_50 else None,
        "sma_200": round(sma_200, 2) if sma_200 else None,
        "rsi_14": round(rsi, 2) if rsi else None,
    }

    # ── Step 2: fundamental data from info (can fail independently) ──
    try:
        info = ticker.info
        result.update({
            "market_cap": info.get("marketCap"),
            "pe_ratio": info.get("trailingPE") or info.get("forwardPE"),
            "dividend_yield": info.get("dividendYield") or (info.get("trailingAnnualDividendYield") * 100 if info.get("trailingAnnualDividendYield") else None),
            "beta": info.get("beta"),
            "eps": info.get("trailingEps"),
            "sector": info.get("sector"),
            "industry": info.get("industry"),
            "company": info.get("longName") or info.get("shortName"),
            "currency": info.get("currency", "USD"),
        })
    except Exception:
        # Info failed but we still have price/volume/technicals
        result["company"] = sym
        result["currency"] = "USD"

    return result


def _compute_rsi(series, period: int = 14) -> float | None:
    """Compute Relative Strength Index."""
    try:
        delta = series.diff()
        gain = delta.where(delta > 0, 0.0)
        loss = (-delta).where(delta < 0, 0.0)
        avg_gain = gain.rolling(window=period).mean().iloc[-1]
        avg_loss = loss.rolling(window=period).mean().iloc[-1]
        if avg_loss == 0:
            return 100.0
        rs = avg_gain / avg_loss
        return 100.0 - (100.0 / (1.0 + rs))
    except Exception:
        return None


def _web_fallback(symbol: str) -> dict | None:
    """Fallback: scrape Yahoo Finance via requests."""
    import requests
    sym = symbol.upper()
    headers = {"User-Agent": "Mozilla/5.0"}

    # ── 1. Latest quote from chart meta (always works) ──
    try:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
        r = requests.get(url, headers=headers, timeout=10)
        if r.status_code != 200:
            return None
        data = r.json()
        result = data.get("chart", {}).get("result", [])
        if not result:
            return None
        meta = result[0].get("meta", {})
    except Exception:
        return None

    price = meta.get("regularMarketPrice")
    prev_close = meta.get("chartPreviousClose")
    if price is None:
        return None

    change = price - prev_close if prev_close else 0
    change_pct = (change / prev_close) * 100 if prev_close else 0

    out = {
        "source": "web",
        "symbol": sym,
        "price": round(price, 2),
        "change": round(change, 2),
        "change_pct": round(change_pct, 2),
        "prev_close": round(prev_close, 2) if prev_close else None,
        "volume": int(meta["regularMarketVolume"]) if meta.get("regularMarketVolume") else None,
        "52_week_high": meta.get("fiftyTwoWeekHigh"),
        "52_week_low": meta.get("fiftyTwoWeekLow"),
        "currency": meta.get("currency", "USD"),
        "company": meta.get("longName") or meta.get("shortName") or sym,
    }

    # ── 2. Daily history for SMAs + RSI ──
    try:
        hist_url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=1d&range=1y"
        r2 = requests.get(hist_url, headers=headers, timeout=15)
        if r2.status_code == 200:
            hdata = r2.json()
            hresult = hdata.get("chart", {}).get("result", [])
            if hresult:
                hcloses = hresult[0].get("indicators", {}).get("quote", [{}])[0].get("close", [])
                hvolumes = hresult[0].get("indicators", {}).get("quote", [{}])[0].get("volume", [])
                # Filter out None values
                hcloses = [c for c in hcloses if c is not None]
                if len(hcloses) >= 20:
                    out["sma_20"] = round(sum(hcloses[-20:]) / 20, 2)
                if len(hcloses) >= 50:
                    out["sma_50"] = round(sum(hcloses[-50:]) / 50, 2)
                if len(hcloses) >= 200:
                    out["sma_200"] = round(sum(hcloses[-200:]) / 200, 2)
                # RSI 14
                if len(hcloses) >= 15:
                    deltas = [hcloses[i] - hcloses[i-1] for i in range(1, len(hcloses))]
                    gains = [d if d > 0 else 0 for d in deltas[-14:]]
                    losses = [-d if d < 0 else 0 for d in deltas[-14:]]
                    avg_gain = sum(gains) / 14
                    avg_loss = sum(losses) / 14
                    if avg_loss == 0:
                        out["rsi_14"] = 100.0
                    else:
                        rs = avg_gain / avg_loss
                        out["rsi_14"] = round(100.0 - (100.0 / (1.0 + rs)), 2)
                # Volume spike
                if len(hvolumes) >= 20:
                    valid_vol = [v for v in hvolumes[-20:] if v is not None]
                    if valid_vol:
                        avg_vol = sum(valid_vol) / len(valid_vol)
                        latest_vol = hvolumes[-1]
                        out["avg_volume_20d"] = int(avg_vol)
                        out["volume_spike"] = (latest_vol / avg_vol) > 1.5 if avg_vol and latest_vol else False
    except Exception:
        pass

    # ── 3. Quote summary (PE, EPS, beta, market cap) ──
    # Yahoo v7/v10 APIs now require auth; attempt anyway, silently fail.
    try:
        qurl = (
            f"https://query1.finance.yahoo.com/v10/finance/quoteSummary/{sym}"
            f"?modules=summaryDetail,defaultKeyStatistics,price"
        )
        rq = requests.get(qurl, headers=headers, timeout=10)
        if rq.status_code == 200:
            qdata = rq.json()
            qresult = qdata.get("quoteSummary", {}).get("result", [])
            if qresult:
                detail = qresult[0].get("summaryDetail", {})
                stats = qresult[0].get("defaultKeyStatistics", {})
                price_info = qresult[0].get("price", {})
                extra = {
                    "market_cap": price_info.get("marketCap") or stats.get("marketCap"),
                    "pe_ratio": detail.get("trailingPE") or detail.get("forwardPE"),
                    "eps": detail.get("trailingEPS") or stats.get("trailingEps"),
                    "beta": detail.get("beta") or stats.get("beta"),
                    "dividend_yield": detail.get("dividendYield"),
                }
                out.update({k: v for k, v in extra.items() if v is not None})
    except Exception:
        pass

    return out


def fetch_stock_data(symbol: str) -> dict | None:
    """Get comprehensive stock data. Tries yfinance, then web fallback."""
    result = _try_yfinance(symbol)
    if result:
        return result
    return _web_fallback(symbol)


def fetch_multiple(symbols: list[str]) -> dict[str, dict]:
    """Fetch data for multiple symbols. Returns {symbol: data_or_None}."""
    out = {}
    for sym in symbols:
        out[sym.upper()] = fetch_stock_data(sym)
        time.sleep(0.3)  # be polite to APIs
    return out


# ── ═══════════════════════════════════════════════════════════════════════
#  TECHNICAL ANALYSIS
# ═══════════════════════════════════════════════════════════════════════


def analyze_trend(data: dict) -> str:
    """Generate a human-readable trend analysis from stock data."""
    if not data or not data.get("price"):
        return "No data available for analysis."

    parts = []
    price = data["price"]
    change_pct = data.get("change_pct", 0)
    sma_20 = data.get("sma_20")
    sma_50 = data.get("sma_50")
    sma_200 = data.get("sma_200")
    rsi = data.get("rsi_14")
    vol_spike = data.get("volume_spike")

    # Price action
    if change_pct > 5:
        parts.append(f"up {change_pct:.1f}% today — strong bullish momentum.")
    elif change_pct > 2:
        parts.append(f"up {change_pct:.1f}% today — showing strength.")
    elif change_pct < -5:
        parts.append(f"down {change_pct:.1f}% today — significant selling pressure.")
    elif change_pct < -2:
        parts.append(f"down {change_pct:.1f}% today — under pressure.")
    else:
        parts.append(f"{'up' if change_pct >= 0 else 'down'} {abs(change_pct):.1f}% today — relatively flat.")

    # Moving average positioning
    if sma_20 and sma_50 and sma_200:
        if price > sma_20 > sma_50 > sma_200:
            parts.append("Price is above all key moving averages (20/50/200) — classic uptrend structure.")
        elif price < sma_20 < sma_50 < sma_200:
            parts.append("Price is below all key moving averages — classic downtrend structure.")
        elif price > sma_50 and price < sma_20:
            parts.append("Price is above the 50-day but below the 20-day — possible short-term pullback within a medium-term uptrend.")
        elif price > sma_200:
            parts.append("Price is above the 200-day moving average — long-term trend is still up.")
        elif price < sma_200:
            parts.append("Price is below the 200-day moving average — long-term trend has turned down.")

    # RSI
    if rsi is not None:
        if rsi > 70:
            parts.append(f"RSI is {rsi:.1f} — overbought territory. Could see a pullback.")
        elif rsi < 30:
            parts.append(f"RSI is {rsi:.1f} — oversold territory. Could see a bounce.")
        else:
            parts.append(f"RSI is {rsi:.1f} — neutral zone.")

    # Volume
    if vol_spike:
        parts.append("Volume is spiking above the 20-day average — institutions may be active.")

    # Valuation
    pe = data.get("pe_ratio")
    if pe and pe > 40:
        parts.append(f"P/E ratio of {pe:.1f} is on the high side — priced for strong growth.")
    elif pe and pe < 15:
        parts.append(f"P/E ratio of {pe:.1f} is relatively low — could be value-priced.")

    return " ".join(parts)


# ── ═══════════════════════════════════════════════════════════════════════
#  OPTIONS DATA
# ═══════════════════════════════════════════════════════════════════════


def fetch_options_data(symbol: str) -> dict | None:
    """Fetch options chain data including implied volatility."""
    try:
        import yfinance as yf
        ticker = yf.Ticker(symbol.upper())
        expirations = ticker.options
        if not expirations:
            return None
        chain = ticker.option_chain(expirations[0])
        calls = chain.calls
        puts = chain.puts

        # ATM strike
        stock_price = ticker.info.get("regularMarketPrice") or ticker.info.get("currentPrice")
        if stock_price and not calls.empty:
            atm_call = calls.iloc[(calls["strike"] - stock_price).abs().argsort()[:1]]
            iv = atm_call["impliedVolatility"].values[0] if "impliedVolatility" in atm_call.columns else None
            delta = atm_call["delta"].values[0] if "delta" in atm_call.columns else None
        else:
            iv = None
            delta = None

        return {
            "symbol": symbol.upper(),
            "next_expiry": expirations[0],
            "available_expirations": list(expirations)[:5],
            "atm_iv": round(iv * 100, 1) if iv else None,  # as percentage
            "atm_delta": round(delta, 3) if delta else None,
            "total_call_volume": int(calls["volume"].sum()) if "volume" in calls.columns else None,
            "total_put_volume": int(puts["volume"].sum()) if "volume" in puts.columns else None,
        }
    except Exception:
        return None


# ── ═══════════════════════════════════════════════════════════════════════
#  FINANCIAL EDUCATION KNOWLEDGE BASE
# ═══════════════════════════════════════════════════════════════════════

FINANCE_EDU: dict[str, str] = {
    "options": """
Options are contracts that give you the RIGHT, but not the obligation, to buy or sell a stock at a specific price (the strike price) by a specific date (the expiration).

• CALL option = right to BUY the stock. You use these when you think the stock will go UP.
• PUT option = right to SELL the stock. You use these when you think the stock will go DOWN.

Key terms:
  — Strike Price: The price where the option becomes valuable.
  — Expiration: The deadline. After this, the option is worthless.
  — Premium: What you pay upfront to buy the option.
  — In The Money (ITM): The option has real value (e.g., stock is $110, strike is $100 call).
  — Out of The Money (OTM): The option has no intrinsic value yet.

Example: AAPL is at $180. You buy a $185 call expiring next month for $3 premium.
  • If AAPL hits $190 before expiry, your call is worth at least $5. You paid $3. Profit = $2 per share.
  • If AAPL stays below $185, the option expires worthless. You lose the $3 premium.

Risk: You can lose 100% of the premium. Reward: Theoretically unlimited on calls.
""",

    "iv": """
Implied Volatility (IV) is the market's EXPECTATION of how much a stock will move in the future.

• HIGH IV = the market expects big moves (earnings, news, uncertainty). Options are EXPENSIVE.
• LOW IV = the market expects calm. Options are CHEAP.

How traders use IV:
  — Sell options when IV is HIGH (you collect more premium).
  — Buy options when IV is LOW (you pay less, and IV expansion adds profit).

IV Rank: Where current IV sits relative to the past year (0-100 scale).
  • IV Rank 90 = IV is near its 52-week high. Good for selling.
  • IV Rank 10 = IV is near its 52-week low. Good for buying.

IV Crush: After earnings or big events, IV drops fast. If you bought expensive options, they can lose value even if the stock moves your way.
""",

    "futures": """
Futures are contracts to BUY or SELL an asset at a predetermined price on a future date.

Unlike options, futures create an OBLIGATION — you must fulfill the contract.

• Long futures = you agree to BUY the asset later. You profit if price goes UP.
• Short futures = you agree to SELL the asset later. You profit if price goes DOWN.

Key differences from stocks:
  — LEVERAGE: You control a large position with a small margin deposit.
  — 24-HOUR TRADING: Many futures markets trade almost around the clock.
  — EXPIRATION: Contracts expire monthly or quarterly. You must roll to the next contract or close the position.

Popular futures:
  — /ES (E-mini S&P 500) — tracks the S&P 500
  — /NQ (E-mini Nasdaq-100) — tracks the Nasdaq
  — /CL (Crude Oil)
  — /GC (Gold)
  — /ZB (Treasury Bonds)

Risk: Leverage magnifies both gains AND losses. A small move against you can wipe out your margin.
""",

    "fractional shares": """
Fractional shares let you own a PIECE of a stock instead of a whole share.

Why it matters:
  — Amazon at $200/share? With $100, you can buy 0.05 shares.
  — You can build a diversified portfolio with any amount of money.

Example with $1,000:
  — NVDA at $150 → you buy 6.67 shares ($1,000 / $150)
  — Instead of being forced to buy whole shares, every dollar works for you.

Platforms that offer fractional shares:
  — Robinhood, Fidelity, Schwab, Webull, E*Trade

Note: Not all stocks support fractional shares on all platforms. Most major stocks (S&P 500) do.
""",

    "order types": """
How to place a trade — the order types you need to know:

  MARKET ORDER:
    — Buy/sell immediately at the best available price.
    — Fast execution, but you don't control the exact price.
    — Use when speed matters more than price.

  LIMIT ORDER:
    — Buy only at your specified price or LOWER.
    — Sell only at your specified price or HIGHER.
    — You control the price, but it may not fill if the market doesn't reach it.

  STOP-LOSS ORDER:
    — Converts to a market order when the stock hits your stop price.
    — Used to limit losses. "If it drops to $90, sell it."
    — Risk: In volatile markets, you might get filled below your stop price (slippage).

  STOP-LIMIT ORDER:
    — Converts to a LIMIT order when the stop price is hit.
    — More control than stop-loss, but may not fill in a fast drop.

  TRAILING STOP:
    — A stop that moves WITH the stock as it rises.
    — "Sell if it drops 10% from its highest point since I bought."
    — Great for locking in profits while letting winners run.
""",

    "dividends": """
Dividends are cash payments a company distributes to shareholders, usually quarterly.

  — Dividend Yield = Annual Dividend / Stock Price
    Example: Stock pays $4/year, price is $100 → yield = 4%

  — Dividend Aristocrats: S&P 500 companies that have raised dividends for 25+ consecutive years.
    Examples: Johnson & Johnson, Coca-Cola, Procter & Gamble

  — DRIP (Dividend Reinvestment Plan): Automatically buys more shares with your dividend cash.
    Great for compound growth over long time horizons.

  — Ex-Dividend Date: The cutoff. Buy before this date to receive the next dividend.

  — Tax: Qualified dividends are taxed at capital gains rates (lower than income tax).
""",

    "dca": """
Dollar-Cost Averaging (DCA) means investing a fixed amount at regular intervals, regardless of price.

Why it works:
  — You buy MORE shares when prices are low.
  — You buy FEWER shares when prices are high.
  — Over time, your average cost per share smooths out volatility.

Example: $500/month into VOO (S&P 500 ETF)
  — Month 1: VOO at $400 → buy 1.25 shares
  — Month 2: VOO at $360 → buy 1.39 shares
  — Month 3: VOO at $440 → buy 1.14 shares
  — Average cost: ~$398/share

Compare to lump sum: If you invested all $1,500 at $400, you'd own 3.75 shares.
With DCA, you own 3.78 shares — slightly better because you bought more during the dip.

For long-term investors, DCA removes the stress of timing the market.
""",

    "etfs": """
ETFs (Exchange-Traded Funds) are baskets of stocks you can buy like a single stock.

Popular ETFs:
  — VOO / SPY — S&P 500 (500 largest U.S. companies)
  — VTI — Total U.S. Stock Market
  — VXUS — Total International Stock Market
  — QQQ — Nasdaq-100 (tech-heavy)
  — VIG — Dividend Appreciation
  — BND — Total Bond Market
  — VNQ — Real Estate (REITs)

Advantages:
  — Instant diversification (one purchase = hundreds of stocks)
  — Low fees (expense ratios as low as 0.03%)
  — Trade like stocks (buy/sell anytime the market is open)

Disadvantages vs. individual stocks:
  — You can't outperform the market — you ARE the market.
  — Less control over which companies you own.
""",

    "taxes": """
How taxes work on investments:

  CAPITAL GAINS:
    — Short-term (held < 1 year): Taxed as ordinary income (your regular tax bracket).
    — Long-term (held > 1 year): Taxed at preferential rates (0%, 15%, or 20% depending on income).

  DIVIDENDS:
    — Qualified dividends: Taxed at long-term capital gains rates.
    — Non-qualified dividends: Taxed as ordinary income.

  TAX-ADVANTAGED ACCOUNTS:
    — Traditional 401k/IRA: Contributions are pre-tax. Growth is tax-deferred. Pay tax on withdrawals.
    — Roth 401k/IRA: Contributions are after-tax. Growth is TAX-FREE. No tax on qualified withdrawals.
    — HSA: Triple tax-advantaged (pre-tax contributions, tax-free growth, tax-free withdrawals for medical).

  TAX-LOSS HARVESTING:
    — Sell losing positions to offset gains. Up to $3,000/year can offset ordinary income.
    — Wash Sale Rule: Can't buy the same or "substantially identical" security 30 days before or after.
""",

    "risk management": """
How to not blow up your account:

  POSITION SIZING:
    — Never risk more than 1-2% of your portfolio on a single trade.
    — With $10,000, a 2% risk means losing no more than $200 per trade.

  STOP LOSSES:
    — Set them BEFORE you enter the trade. Decide your exit when you're calm.
    — A common rule: Stop at 7-8% below your entry on swing trades.

  DIVERSIFICATION:
    — Don't put everything in one stock or one sector.
    — A simple rule: No single position over 5-10% of your portfolio.

  CORRELATION:
    — Owning Apple, Microsoft, Google, and NVIDIA isn't diversification — they're all tech.
    — True diversification means different sectors, asset classes, and geographies.

  EMOTIONAL CONTROL:
    — The biggest risk is you. Fear makes you sell at the bottom. Greed makes you buy at the top.
    — Have a plan. Write it down. Follow it.
""",
}


def get_education(topic: str) -> str | None:
    """Return educational content for a finance topic."""
    t = topic.lower().strip()
    # Direct match
    if t in FINANCE_EDU:
        return FINANCE_EDU[t]
    # Keyword match
    aliases = {
        "options trading": "options",
        "call option": "options",
        "put option": "options",
        "calls and puts": "options",
        "implied volatility": "iv",
        "volatility": "iv",
        "futures trading": "futures",
        "futures contracts": "futures",
        "fractional": "fractional shares",
        "fractional share": "fractional shares",
        "how to place a trade": "order types",
        "market order": "order types",
        "limit order": "order types",
        "stop loss": "order types",
        "trailing stop": "order types",
        "dividend": "dividends",
        "dividend investing": "dividends",
        "dollar cost averaging": "dca",
        "dollar-cost averaging": "dca",
        "index funds": "etfs",
        "index fund": "etfs",
        "mutual funds": "etfs",
        "capital gains": "taxes",
        "roth ira": "taxes",
        "401k": "taxes",
        "position sizing": "risk management",
        "stop loss": "risk management",
        "portfolio risk": "risk management",
    }
    if t in aliases:
        return FINANCE_EDU.get(aliases[t])
    # Partial match
    for key, content in FINANCE_EDU.items():
        if key in t or t in key:
            return content
    return None


# ── ═══════════════════════════════════════════════════════════════════════
#  TRADING PLATFORMS
# ═══════════════════════════════════════════════════════════════════════

TRADING_PLATFORMS: dict[str, dict] = {
    "robinhood": {
        "pros": ["Commission-free", "Fractional shares", "Easy mobile app", "Crypto trading"],
        "cons": ["Limited research tools", "No mutual funds", "No retirement accounts", "Payment for order flow"],
        "best_for": "Beginners and casual investors",
        "fees": "$0 commissions. $5/month for Robinhood Gold (margin + research).",
    },
    "fidelity": {
        "pros": ["Excellent research", "Fractional shares", "Zero expense ratio index funds (FNILX, FZROX)", "Strong retirement tools"],
        "cons": ["App can feel cluttered", "Higher options fees than some competitors"],
        "best_for": "Long-term investors and retirement planning",
        "fees": "$0 commissions. $0.65 per options contract.",
    },
    "schwab": {
        "pros": ["Full-service brokerage", "Excellent customer service", "Fractional shares (Stock Slices)", "Strong retirement tools"],
        "cons": ["App interface less modern", "Fractional shares limited to S&P 500"],
        "best_for": "Investors who want banking + investing in one place",
        "fees": "$0 commissions. $0.65 per options contract.",
    },
    "webull": {
        "pros": ["Advanced charting", "Paper trading", "Extended hours trading", "No commissions"],
        "cons": ["Limited fundamental research", "No mutual funds", "Customer service can be slow"],
        "best_for": "Active traders and technical analysts",
        "fees": "$0 commissions. $0 per options contract (promotional).",
    },
    "etrade": {
        "pros": ["Power E*TRADE platform for active traders", "Strong options tools", "Good research", "Banking integration"],
        "cons": ["No fractional shares on all stocks", "Higher margin rates than some"],
        "best_for": "Options traders and active investors",
        "fees": "$0 commissions. $0.50-$0.65 per options contract.",
    },
    "td ameritrade": {
        "pros": ["ThinkorSwim platform (best-in-class for options)", "Excellent education", "Paper trading", "Advanced charting"],
        "cons": ["Being migrated to Schwab", "No fractional shares yet"],
        "best_for": "Options traders and serious learners",
        "fees": "$0 commissions. $0.65 per options contract.",
    },
    "interactive brokers": {
        "pros": ["Lowest margin rates", "Access to global markets", "Professional-grade tools", "Fractional shares"],
        "cons": ["Steep learning curve", "Complex interface", "Inactivity fees on some accounts"],
        "best_for": "Advanced traders and international investors",
        "fees": "$0 commissions (IBKR Lite). Pro tier has very low fees.",
    },
}


def get_platform_info(name: str) -> dict | None:
    """Get info about a trading platform."""
    key = name.lower().strip()
    for k, v in TRADING_PLATFORMS.items():
        if k in key or key in k:
            return {"name": k.title(), **v}
    return None


# ── ═══════════════════════════════════════════════════════════════════════
#  PORTFOLIO BUILDER
# ═══════════════════════════════════════════════════════════════════════

# Well-known diversified candidates for long-term portfolios
_PORTFOLIO_CANDIDATES = [
    # Broad market ETFs
    {"symbol": "VOO", "type": "ETF", "focus": "S&P 500", "risk": "moderate", "note": "Core U.S. large-cap holding"},
    {"symbol": "VTI", "type": "ETF", "focus": "Total U.S. Market", "risk": "moderate", "note": "Broader than VOO — includes small/mid caps"},
    {"symbol": "QQQ", "type": "ETF", "focus": "Nasdaq-100", "risk": "moderate-high", "note": "Tech-heavy — higher growth potential, more volatility"},
    {"symbol": "VXUS", "type": "ETF", "focus": "International", "risk": "moderate", "note": "Diversifies outside the U.S."},
    {"symbol": "BND", "type": "ETF", "focus": "U.S. Bonds", "risk": "low", "note": "Stability and income — balances stock volatility"},
    # Dividend-focused
    {"symbol": "VIG", "type": "ETF", "focus": "Dividend Growth", "risk": "moderate", "note": "Companies that consistently raise dividends"},
    {"symbol": "SCHD", "type": "ETF", "focus": "Dividend Quality", "risk": "moderate", "note": "High-quality dividend payers"},
    # Sector ETFs
    {"symbol": "VGT", "type": "ETF", "focus": "Information Technology", "risk": "moderate-high", "note": "Pure tech sector play"},
    {"symbol": "XLF", "type": "ETF", "focus": "Financials", "risk": "moderate", "note": "Banks, insurance, and financial services"},
    {"symbol": "XLE", "type": "ETF", "focus": "Energy", "risk": "moderate-high", "note": "Oil & gas companies — commodity-sensitive"},
    # Blue-chip individual stocks (for those who want direct ownership)
    {"symbol": "AAPL", "type": "Stock", "focus": "Technology", "risk": "moderate", "note": "Largest company by market cap — ecosystem moat"},
    {"symbol": "MSFT", "type": "Stock", "focus": "Technology / Cloud", "risk": "moderate", "note": "Azure cloud growth + Office recurring revenue"},
    {"symbol": "NVDA", "type": "Stock", "focus": "Semiconductors / AI", "risk": "moderate-high", "note": "AI chip leader — high growth, high volatility"},
    {"symbol": "JNJ", "type": "Stock", "focus": "Healthcare", "risk": "low-moderate", "note": "Dividend Aristocrat — stable, defensive"},
    {"symbol": "JPM", "type": "Stock", "focus": "Banking", "risk": "moderate", "note": "Largest U.S. bank — diversified revenue"},
    {"symbol": "V", "type": "Stock", "focus": "Payments", "risk": "moderate", "note": "Visa — toll booth on global transactions"},
    {"symbol": "UNH", "type": "Stock", "focus": "Healthcare / Insurance", "risk": "moderate", "note": "UnitedHealth — largest health insurer"},
    {"symbol": "PG", "type": "Stock", "focus": "Consumer Staples", "risk": "low", "note": "Procter & Gamble — recession-resistant brands"},
    {"symbol": "KO", "type": "Stock", "focus": "Consumer Staples", "risk": "low", "note": "Coca-Cola — 60+ years of dividend increases"},
    {"symbol": "BRK.B", "type": "Stock", "focus": "Conglomerate", "risk": "moderate", "note": "Berkshire Hathaway — Buffett's diversified holding company"},
]


def build_portfolio(budget: float, num_positions: int, horizon_years: int, risk_pref: str = "moderate") -> dict:
    """
    Suggest a portfolio allocation based on budget, number of positions,
    time horizon, and risk preference.

    Returns dict with allocation breakdown and per-position math.
    """
    # Filter candidates by risk and horizon
    filtered = []
    for c in _PORTFOLIO_CANDIDATES:
        risk = c["risk"]
        # Long horizon (>5 years) can handle more risk
        if horizon_years >= 10:
            if risk_pref == "conservative" and risk in ("low", "low-moderate", "moderate"):
                filtered.append(c)
            elif risk_pref == "aggressive" and risk in ("moderate", "moderate-high", "high"):
                filtered.append(c)
            else:  # moderate
                filtered.append(c)
        elif horizon_years >= 5:
            if risk in ("low", "low-moderate", "moderate", "moderate-high"):
                filtered.append(c)
        else:
            if risk in ("low", "low-moderate", "moderate"):
                filtered.append(c)

    if len(filtered) < num_positions:
        # Not enough filtered — relax constraints
        filtered = [c for c in _PORTFOLIO_CANDIDATES if c["risk"] != "high"]

    # Select top candidates: prefer ETFs for smaller portfolios, diversify sectors
    selected = filtered[:num_positions]  # simplified selection

    # Fetch real prices
    symbols = [s["symbol"] for s in selected]
    prices = fetch_multiple(symbols)

    per_position = budget / num_positions
    allocations = []
    for cand in selected:
        sym = cand["symbol"]
        data = prices.get(sym, {})
        price = data.get("price") if data else None

        if price and price > 0:
            shares = per_position / price
            allocations.append({
                "symbol": sym,
                "type": cand["type"],
                "focus": cand["focus"],
                "price": price,
                "allocation": round(per_position, 2),
                "shares": round(shares, 4),
                "note": cand["note"],
                "data": data,
            })
        else:
            allocations.append({
                "symbol": sym,
                "type": cand["type"],
                "focus": cand["focus"],
                "price": None,
                "allocation": round(per_position, 2),
                "shares": None,
                "note": cand["note"],
                "data": data,
            })

    return {
        "budget": budget,
        "num_positions": num_positions,
        "horizon_years": horizon_years,
        "risk_pref": risk_pref,
        "per_position": round(per_position, 2),
        "allocations": allocations,
    }


# ── ═══════════════════════════════════════════════════════════════════════
#  FORMATTERS — turn raw data into JARVIS-voice text
# ═══════════════════════════════════════════════════════════════════════


def format_stock_report(data: dict) -> str:
    """Format stock data into a readable JARVIS-style report."""
    if not data or not data.get("price"):
        return "I couldn't pull data for that ticker. Check the symbol and try again."

    sym = data["symbol"]
    company = data.get("company", sym)
    price = data["price"]
    change = data.get("change", 0)
    change_pct = data.get("change_pct", 0)
    vol = data.get("volume")
    pe = data.get("pe_ratio")
    mcap = data.get("market_cap")
    div = data.get("dividend_yield")
    h52 = data.get("52_week_high")
    l52 = data.get("52_week_low")

    lines = [f"{company} ({sym})", "=" * 50]
    lines.append(f"Price: ${price:,.2f}  ({'+' if change >= 0 else ''}{change:,.2f} / {change_pct:+.2f}%)")

    if vol:
        lines.append(f"Volume: {vol:,}")
    if mcap:
        lines.append(f"Market Cap: ${mcap/1e12:.2f}T" if mcap >= 1e12 else f"Market Cap: ${mcap/1e9:.1f}B")
    if pe:
        lines.append(f"P/E Ratio: {pe:.1f}")
    if div:
        lines.append(f"Dividend Yield: {div*100:.2f}%")
    if h52 and l52:
        pct_of_range = ((price - l52) / (h52 - l52)) * 100 if h52 != l52 else 50
        lines.append(f"52-Week Range: ${l52:,.2f} – ${h52:,.2f} (currently at {pct_of_range:.0f}% of range)")

    lines.append("")
    trend = analyze_trend(data)
    lines.append(f"Technical Read: {trend}")

    return "\n".join(lines)


def format_portfolio_report(portfolio: dict) -> str:
    """Format portfolio allocation into JARVIS-style text."""
    budget = portfolio["budget"]
    num = portfolio["num_positions"]
    horizon = portfolio["horizon_years"]
    per = portfolio["per_position"]

    lines = [
        f"Portfolio Plan: ${budget:,.0f} across {num} positions",
        f"Time Horizon: {horizon} years  |  Risk Profile: {portfolio['risk_pref'].title()}",
        "=" * 55,
        f"Each position gets ${per:,.2f}",
        "",
    ]

    for alloc in portfolio["allocations"]:
        sym = alloc["symbol"]
        price = alloc["price"]
        shares = alloc["shares"]
        focus = alloc["focus"]
        note = alloc["note"]

        if price and shares:
            lines.append(f"  {sym}  —  ${price:,.2f}/share  →  {shares:.4f} shares  (${per:,.2f})")
        else:
            lines.append(f"  {sym}  —  price unavailable, allocate ${per:,.2f} when ready")
        lines.append(f"    Focus: {focus}")
        lines.append(f"    Note: {note}")
        lines.append("")

    lines.append("=" * 55)
    lines.append("This is a starting point for your own research. Check current prices,")
    lines.append("review each holding's fundamentals, and adjust to your comfort level.")
    lines.append("Consider dollar-cost averaging your entries over several weeks.")

    return "\n".join(lines)


# ── ═══════════════════════════════════════════════════════════════════════
#  CHART DATA & TECHNICAL INDICATORS
# ═══════════════════════════════════════════════════════════════════════


# Period → (yfinance_period, interval, label)
_CHART_PERIOD_CONFIG = {
    "1D": ("1d", "15m", "1 Day"),
    "1W": ("5d", "1h", "1 Week"),
    "1M": ("1mo", "1d", "1 Month"),
    "3M": ("3mo", "1d", "3 Months"),
    "6M": ("6mo", "1d", "6 Months"),
    "1Y": ("1y", "1d", "1 Year"),
    "5Y": ("5y", "1wk", "5 Years"),
}


def fetch_chart_data(symbol: str, period: str = "1y", interval: str | None = None) -> dict | None:
    """
    Fetch historical OHLCV data for charting.
    Returns dict with dates, opens, highs, lows, closes, volumes.
    """
    try:
        import yfinance as yf
        ticker = yf.Ticker(symbol.upper())
        if interval:
            hist = ticker.history(period=period, interval=interval)
        else:
            hist = ticker.history(period=period)
        if hist.empty:
            return None
        # Format dates based on interval
        if interval in ("15m", "1h", "30m", "5m"):
            date_fmt = "%Y-%m-%d %H:%M"
        else:
            date_fmt = "%Y-%m-%d"
        return {
            "symbol": symbol.upper(),
            "period": period,
            "dates": [d.strftime(date_fmt) for d in hist.index],
            "open": hist["Open"].tolist(),
            "high": hist["High"].tolist(),
            "low": hist["Low"].tolist(),
            "close": hist["Close"].tolist(),
            "volume": hist["Volume"].tolist(),
            "sma_20": hist["Close"].rolling(20).mean().tolist() if len(hist) >= 20 else [],
            "sma_50": hist["Close"].rolling(50).mean().tolist() if len(hist) >= 50 else [],
            "sma_200": hist["Close"].rolling(200).mean().tolist() if len(hist) >= 200 else [],
            "rsi_14": _compute_rsi_series(hist["Close"]) if len(hist) >= 15 else [],
        }
    except Exception:
        return None


def _compute_rsi_series(series, period: int = 14) -> list:
    """Compute RSI for every point, return as list aligned with input."""
    try:
        delta = series.diff()
        gain = delta.where(delta > 0, 0.0)
        loss = (-delta).where(delta < 0, 0.0)
        avg_gain = gain.rolling(window=period).mean()
        avg_loss = loss.rolling(window=period).mean()
        rs = avg_gain / avg_loss
        rsi = 100.0 - (100.0 / (1.0 + rs))
        return rsi.tolist()
    except Exception:
        return []


def generate_chart_image(symbol: str, period: str, output_path: Path, interval: str | None = None) -> bool:
    """Generate a matplotlib chart image and save to disk."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import matplotlib.dates as mdates
        from datetime import datetime

        data = fetch_chart_data(symbol, period, interval)
        if not data:
            return False

        dates = [datetime.strptime(d, "%Y-%m-%d %H:%M" if " " in d else "%Y-%m-%d") for d in data["dates"]]
        closes = data["close"]
        volumes = data["volume"]
        sma_20 = data.get("sma_20", [])
        sma_50 = data.get("sma_50", [])
        sma_200 = data.get("sma_200", [])
        rsi = data.get("rsi_14", [])

        # Determine layout based on data length
        has_sma = sma_20 and any(s is not None for s in sma_20)
        has_rsi = rsi and any(r is not None for r in rsi)

        fig, axes = plt.subplots(3, 1, figsize=(12, 8), gridspec_kw={"height_ratios": [3, 1, 1]})
        fig.patch.set_facecolor("#1a1a2e")

        # Price + MAs
        ax1 = axes[0]
        ax1.set_facecolor("#16213e")
        ax1.plot(dates, closes, color="#e0e0e0", linewidth=1.2, label="Price")
        if has_sma:
            if sma_20 and any(s is not None for s in sma_20):
                ax1.plot(dates, sma_20, color="#f1c40f", linewidth=0.8, label="SMA 20")
            if sma_50 and any(s is not None for s in sma_50):
                ax1.plot(dates, sma_50, color="#00d4aa", linewidth=0.8, label="SMA 50")
            if sma_200 and any(s is not None for s in sma_200):
                ax1.plot(dates, sma_200, color="#e84393", linewidth=0.8, label="SMA 200")
        ax1.set_title(f"{symbol.upper()} — {period}", color="#e0e0e0", fontsize=14)
        ax1.legend(loc="upper left", facecolor="#1a1a2e", edgecolor="#444", labelcolor="#e0e0e0")
        ax1.tick_params(colors="#888")
        ax1.grid(color="#333", linestyle="--", linewidth=0.5)
        for spine in ax1.spines.values():
            spine.set_color("#444")

        # Volume
        ax2 = axes[1]
        ax2.set_facecolor("#16213e")
        colors = ["#00d4aa" if closes[i] >= closes[i-1] else "#ff4757" for i in range(1, len(closes))]
        colors.insert(0, "#00d4aa")
        ax2.bar(dates, volumes, color=colors, width=1.5)
        ax2.set_ylabel("Volume", color="#888")
        ax2.tick_params(colors="#888")
        ax2.grid(color="#333", linestyle="--", linewidth=0.5)
        for spine in ax2.spines.values():
            spine.set_color("#444")

        # RSI
        ax3 = axes[2]
        ax3.set_facecolor("#16213e")
        if has_rsi:
            ax3.plot(dates, rsi, color="#9b59b6", linewidth=1)
            ax3.axhline(70, color="#ff4757", linestyle="--", linewidth=0.7, label="Overbought (70)")
            ax3.axhline(30, color="#00d4aa", linestyle="--", linewidth=0.7, label="Oversold (30)")
            ax3.set_ylim(0, 100)
            ax3.set_ylabel("RSI", color="#888")
            ax3.legend(loc="upper left", facecolor="#1a1a2e", edgecolor="#444", labelcolor="#e0e0e0")
        else:
            ax3.text(0.5, 0.5, "RSI not available for short timeframes", ha="center", va="center",
                     color="#888", fontsize=11, transform=ax3.transAxes)
        ax3.tick_params(colors="#888")
        ax3.grid(color="#333", linestyle="--", linewidth=0.5)
        for spine in ax3.spines.values():
            spine.set_color("#444")

        plt.tight_layout()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        plt.savefig(output_path, facecolor="#1a1a2e", dpi=120, bbox_inches="tight")
        plt.close(fig)
        return True
    except Exception as e:
        print(f"  [Chart generation error: {e}]")
        return False


# ── ═══════════════════════════════════════════════════════════════════════
#  NEWS & MARKET OVERVIEW
# ═══════════════════════════════════════════════════════════════════════


def fetch_news_headlines(symbol: str, max_results: int = 5) -> list[str]:
    """Scrape recent news headlines for a symbol via DDG."""
    try:
        import requests
        search_q = f"{symbol.upper()} stock news"
        url = f"https://html.duckduckgo.com/html/?q={search_q.replace(' ', '+')}"
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
        snippets = re.findall(
            r'<a[^>]+class="result__a"[^>]*>.*?</a>.*?<a[^>]+class="result__snippet"[^>]*>(.*?)</a>',
            r.text, re.DOTALL
        )
        headlines = []
        for snippet in snippets[:max_results]:
            clean = re.sub(r"<[^>]+>", " ", snippet)
            clean = re.sub(r"\s+", " ", clean).strip()
            if len(clean) > 30:
                headlines.append(clean)
        return headlines
    except Exception:
        return []


def fetch_market_overview() -> dict:
    """Fetch key market indices and VIX."""
    indices = {
        "SPY": "S&P 500",
        "QQQ": "Nasdaq-100",
        "DIA": "Dow Jones",
        "IWM": "Russell 2000",
        "VIX": "Volatility Index",
    }
    results = {}
    for sym, name in indices.items():
        data = fetch_stock_data(sym)
        if data:
            results[sym] = {
                "name": name,
                "price": data.get("price"),
                "change_pct": data.get("change_pct"),
                "volume": data.get("volume"),
            }
        time.sleep(0.2)
    return results


def format_market_overview(data: dict) -> str:
    """Format market overview into readable text."""
    lines = ["Market Overview", "=" * 50, ""]
    for sym, info in data.items():
        price = info.get("price")
        chg = info.get("change_pct")
        name = info.get("name", sym)
        if price is not None and chg is not None:
            emoji = "🟢" if chg >= 0 else "🔴"
            lines.append(f"  {emoji} {name} ({sym}): ${price:,.2f}  ({chg:+.2f}%)")
        else:
            lines.append(f"  ⚪ {name} ({sym}): data unavailable")
    lines.append("")

    # Quick sentiment read
    spy = data.get("SPY", {})
    qqq = data.get("QQQ", {})
    vix = data.get("VIX", {})
    spy_chg = spy.get("change_pct", 0)
    qqq_chg = qqq.get("change_pct", 0)
    vix_price = vix.get("price")

    if spy_chg > 1 and qqq_chg > 1:
        lines.append("Sentiment: Broadly bullish. Both large-cap and tech are rallying.")
    elif spy_chg < -1 and qqq_chg < -1:
        lines.append("Sentiment: Broadly bearish. Selling pressure across the board.")
    elif abs(spy_chg) < 0.5 and abs(qqq_chg) < 0.5:
        lines.append("Sentiment: Mixed/neutral. Market is searching for direction.")
    else:
        lines.append("Sentiment: Mixed. Some sectors moving, others flat.")

    if vix_price and vix_price > 25:
        lines.append(f"VIX at {vix_price:.1f} — elevated fear. Expect bigger moves.")
    elif vix_price and vix_price < 15:
        lines.append(f"VIX at {vix_price:.1f} — complacency zone. Low volatility.")

    return "\n".join(lines)


# ── ═══════════════════════════════════════════════════════════════════════
#  QUICK SPOKEN RESPONSES
# ═══════════════════════════════════════════════════════════════════════


def format_quick_price(data: dict) -> str:
    """One-line spoken response for a stock price query."""
    if not data or not data.get("price"):
        return "I couldn't pull that ticker. Check the symbol and try again."

    sym = data["symbol"]
    company = data.get("company", sym)
    price = data["price"]
    change = data.get("change", 0)
    change_pct = data.get("change_pct", 0)
    trend = "up" if change >= 0 else "down"

    # Add a quick technical read
    sma_20 = data.get("sma_20")
    sma_50 = data.get("sma_50")
    rsi = data.get("rsi_14")

    extras = []
    if sma_20 and price > sma_20:
        extras.append("above its 20-day average")
    elif sma_20 and price < sma_20:
        extras.append("below its 20-day average")

    if rsi is not None:
        if rsi > 70:
            extras.append("RSI shows it's overbought")
        elif rsi < 30:
            extras.append("RSI shows it's oversold")

    extra_str = f", {' and '.join(extras)}" if extras else ""

    return (
        f"{company} ({sym}) is at ${price:,.2f}, {trend} {abs(change):,.2f} "
        f"({abs(change_pct):.2f}%) today{extra_str}."
    )


# ── ═══════════════════════════════════════════════════════════════════════
#  EXISTING FORMATTERS (below)
# ═══════════════════════════════════════════════════════════════════════


def format_platform_report(info: dict) -> str:
    """Format trading platform info."""
    lines = [
        f"{info['name']}",
        "=" * 40,
        f"Best For: {info['best_for']}",
        f"Fees: {info['fees']}",
        "",
        "Pros:",
    ]
    for p in info["pros"]:
        lines.append(f"  + {p}")
    lines.append("")
    lines.append("Cons:")
    for c in info["cons"]:
        lines.append(f"  – {c}")
    return "\n".join(lines)
