# modules/jarvis_finance_ui.py
# JARVIS Financial Dashboard UI Generator v5
# Generates self-contained tkinter scripts for the finance dashboard window.
# All data is serialized to JSON; the script reads it and builds the UI.
# ═════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import time
from pathlib import Path

# JARVIS dark theme constants
BG_COLOR = "#1a1a2e"
PANEL_COLOR = "#16213e"
TEXT_COLOR = "#e0e0e0"
ACCENT_GREEN = "#00d4aa"
ACCENT_RED = "#ff4757"
ACCENT_YELLOW = "#f1c40f"
ACCENT_CYAN = "#00d4aa"
GRID_COLOR = "#333333"


def _serialize_data(data: dict, output_dir: Path) -> Path:
    """Save data to a JSON file for the generated script to read."""
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"finance_data_{int(time.time())}.json"
    path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
    return path


def build_stock_dashboard(
    stock_data: dict,
    charts: dict[str, str],
    news: list[str],
    output_dir: Path,
    scripts_dir: Path,
) -> Path:
    """
    Generate a tkinter script that opens a stock research dashboard.
    charts: {period_label: absolute_image_path, ...}
    Returns the path to the generated script.
    """
    data_path = _serialize_data({
        "mode": "stock",
        "stock": stock_data,
        "news": news,
        "charts": charts,
    }, output_dir)

    script_path = scripts_dir / f"finance_stock_{int(time.time())}.py"
    sym = stock_data.get("symbol", "STOCK")
    company = stock_data.get("company", sym)

    script = f'''import tkinter as tk
from tkinter import ttk, scrolledtext
from PIL import Image, ImageTk
import json

DATA_PATH = r"{data_path}"

with open(DATA_PATH, "r", encoding="utf-8") as f:
    DATA = json.load(f)

stock = DATA["stock"]
news = DATA["news"]
charts = DATA.get("charts", {{}})

BG = "{BG_COLOR}"
PANEL = "{PANEL_COLOR}"
FG = "{TEXT_COLOR}"
GREEN = "{ACCENT_GREEN}"
RED = "{ACCENT_RED}"

root = tk.Tk()
root.title("JARVIS Finance — {company} ({sym})")
root.geometry("1200x800")
root.configure(bg=BG)

style = ttk.Style()
style.theme_use("clam")
style.configure("TNotebook", background=BG, tabmargins=[2, 5, 2, 0])
style.configure("TNotebook.Tab", background=PANEL, foreground=FG, font=("Segoe UI", 10, "bold"), padding=[10, 4])
style.map("TNotebook.Tab", background=[("selected", "#0f3460")], foreground=[("selected", FG)])
style.configure("TFrame", background=BG)

notebook = ttk.Notebook(root)
notebook.pack(fill="both", expand=True, padx=10, pady=10)

# ── TAB 1: OVERVIEW ──
overview = tk.Frame(notebook, bg=BG)
notebook.add(overview, text="Overview")

# Top bar
price = stock.get("price", "—")
change = stock.get("change", 0)
chg_pct = stock.get("change_pct", 0)
color = GREEN if change >= 0 else RED
sign = "+" if change >= 0 else ""

bar = tk.Frame(overview, bg=PANEL, bd=1, relief="solid")
bar.pack(fill="x", padx=10, pady=(10, 5))
for col, (label, value, val_color) in enumerate([
    ("Ticker", stock.get("symbol", "—"), FG),
    ("Price", f"${{price:,.2f}}" if isinstance(price, (int, float)) else price, FG),
    ("Change", f"{{sign}}{{change:,.2f}} ({{chg_pct:+.2f}}%)", color),
    ("Volume", f"{{stock.get('volume'):,}}" if stock.get('volume') else "—", FG),
    ("Market Cap", (
        f"${{stock.get('market_cap')/1e12:.2f}}T" if stock.get('market_cap') and stock.get('market_cap') >= 1e12 else
        f"${{stock.get('market_cap')/1e9:.1f}}B" if stock.get('market_cap') else "—"
    ), FG),
]):
    tk.Label(bar, text=label, bg=PANEL, fg="#888", font=("Segoe UI", 9)).grid(row=0, column=col, padx=20, pady=(8, 0), sticky="w")
    tk.Label(bar, text=value, bg=PANEL, fg=val_color, font=("Segoe UI", 14, "bold")).grid(row=1, column=col, padx=20, pady=(0, 8), sticky="w")
    bar.grid_columnconfigure(col, weight=1)

# Stats panel
stats_frame = tk.Frame(overview, bg=PANEL, bd=1, relief="solid")
stats_frame.pack(fill="both", expand=True, padx=10, pady=5)

stats = [
    ("P/E Ratio", f"{{stock.get('pe_ratio'):.2f}}" if stock.get("pe_ratio") is not None else "—"),
    ("EPS", f"${{stock.get('eps'):.2f}}" if stock.get("eps") is not None else "—"),
    ("Beta", f"{{stock.get('beta'):.2f}}" if stock.get("beta") is not None else "—"),
    ("Dividend Yield", f"{{stock.get('dividend_yield'):.2f}}%" if stock.get("dividend_yield") is not None else "—"),
    ("52-Week High", f"${{stock.get('52_week_high'):,.2f}}" if stock.get("52_week_high") else "—"),
    ("52-Week Low", f"${{stock.get('52_week_low'):,.2f}}" if stock.get("52_week_low") else "—"),
    ("SMA 20", f"${{stock.get('sma_20'):,.2f}}" if stock.get("sma_20") else "—"),
    ("SMA 50", f"${{stock.get('sma_50'):,.2f}}" if stock.get("sma_50") else "—"),
    ("SMA 200", f"${{stock.get('sma_200'):,.2f}}" if stock.get("sma_200") else "—"),
    ("RSI (14)", f"{{stock.get('rsi_14'):.1f}}" if stock.get("rsi_14") else "—"),
]

for i, (label, value) in enumerate(stats):
    row, col = divmod(i, 5)
    tk.Label(stats_frame, text=label, bg=PANEL, fg="#888", font=("Segoe UI", 9)).grid(row=row*2, column=col, padx=15, pady=(10, 0), sticky="w")
    tk.Label(stats_frame, text=str(value), bg=PANEL, fg=FG, font=("Segoe UI", 11, "bold")).grid(row=row*2+1, column=col, padx=15, pady=(0, 10), sticky="w")
    stats_frame.grid_columnconfigure(col, weight=1)

# Analysis text
analysis = scrolledtext.ScrolledText(overview, wrap=tk.WORD, bg=PANEL, fg=FG, font=("Consolas", 11), padx=15, pady=15, height=8)
analysis.pack(fill="both", expand=True, padx=10, pady=5)
analysis_text = stock.get("analysis", "No analysis available.")
analysis.insert(tk.END, analysis_text)
analysis.config(state=tk.DISABLED)

# News panel
news_frame = tk.LabelFrame(overview, text="Recent Headlines", bg=BG, fg=FG, font=("Segoe UI", 10, "bold"), bd=1, relief="solid")
news_frame.pack(fill="x", padx=10, pady=(5, 10))
news_txt = scrolledtext.ScrolledText(news_frame, wrap=tk.WORD, bg=PANEL, fg=FG, font=("Segoe UI", 10), padx=10, pady=10, height=6)
news_txt.pack(fill="both", expand=True, padx=5, pady=5)
for h in news:
    news_txt.insert(tk.END, f"• {{h}}\\n\\n")
news_txt.config(state=tk.DISABLED)

# ── TAB 2: CHART ──
chart_tab = tk.Frame(notebook, bg=BG)
notebook.add(chart_tab, text="Chart")

if charts:
    # Period selector buttons
    btn_frame = tk.Frame(chart_tab, bg=BG)
    btn_frame.pack(fill="x", padx=10, pady=(5, 0))

    chart_lbl = tk.Label(chart_tab, bg=BG)
    chart_lbl.pack(expand=True, pady=5)

    def _load_chart(path):
        img = Image.open(path)
        w, h = img.size
        max_w, max_h = 1150, 670
        scale = min(max_w / w, max_h / h, 1.0)
        new_size = (int(w * scale), int(h * scale))
        img = img.resize(new_size, Image.LANCZOS)
        photo = ImageTk.PhotoImage(img)
        chart_lbl.config(image=photo)
        chart_lbl.image = photo

    active_bg = "#0f3460"
    inactive_bg = PANEL

    def _make_btn(period, path, is_first):
        btn = tk.Button(btn_frame, text=period, bg=active_bg if is_first else inactive_bg,
                        fg=FG, font=("Segoe UI", 9, "bold"), bd=1, relief="solid",
                        padx=12, pady=3, cursor="hand2")
        def _on_click():
            _load_chart(path)
            for b in btn_frame.winfo_children():
                b.config(bg=inactive_bg)
            btn.config(bg=active_bg)
        btn.config(command=_on_click)
        btn.pack(side="left", padx=2)
        if is_first:
            _load_chart(path)
        return btn

    first = True
    for period, path in charts.items():
        _make_btn(period, path, first)
        first = False
else:
    tk.Label(chart_tab, text="Chart unavailable", bg=BG, fg="#888", font=("Segoe UI", 16)).pack(expand=True)

root.mainloop()
'''
    script_path.write_text(script, encoding="utf-8")
    return script_path


def build_portfolio_dashboard(
    portfolio: dict,
    chart_path: Path | None,
    output_dir: Path,
    scripts_dir: Path,
) -> Path:
    """Generate a portfolio builder dashboard window."""
    data_path = _serialize_data({
        "mode": "portfolio",
        "portfolio": portfolio,
        "chart_path": str(chart_path) if chart_path else None,
    }, output_dir)

    script_path = scripts_dir / f"finance_portfolio_{int(time.time())}.py"

    # Pre-compute values inserted literally into the generated script
    _budget = portfolio["budget"]
    _future = _budget * (1.07 ** 10)
    _total_value = sum(a.get("price", 0) * a.get("shares", 0) for a in portfolio["allocations"])
    _total_shares = sum(a.get("shares", 0) for a in portfolio["allocations"])

    _notes_text = (
        "JARVIS Portfolio Notes\n"
        + "=" * 50 + "\n\n"
        + "• Dollar-cost averaging (DCA) is recommended — invest gradually rather than all at once.\n"
        + "• Review and rebalance annually or when allocations drift >5% from target.\n"
        + "• Consider tax-advantaged accounts (401k, IRA) for long-term holdings.\n"
        + "• This is a starting point for your own research, not a guarantee of returns.\n\n"
        + "Estimated 10-Year Growth (7% CAGR baseline):\n"
        + f"  ${_budget:,.0f} today → ~${_future:,.0f} in 10 years (nominal, not inflation-adjusted)\n\n"
        + f"Current portfolio value: ${_total_value:,.2f}\n"
        + f"Total shares across all positions: {_total_shares:,.4f}\n\n"
        + "Past performance does not guarantee future results.\n"
    )

    script = f'''import tkinter as tk
from tkinter import ttk, scrolledtext
from PIL import Image, ImageTk
import json

DATA_PATH = r"{data_path}"

with open(DATA_PATH, "r", encoding="utf-8") as f:
    DATA = json.load(f)

portfolio = DATA["portfolio"]
chart_path = DATA.get("chart_path")

BG = "{BG_COLOR}"
PANEL = "{PANEL_COLOR}"
FG = "{TEXT_COLOR}"
GREEN = "{ACCENT_GREEN}"

root = tk.Tk()
root.title("JARVIS Finance — Portfolio Builder")
root.geometry("1200x800")
root.configure(bg=BG)

style = ttk.Style()
style.theme_use("clam")
style.configure("TNotebook", background=BG, tabmargins=[2, 5, 2, 0])
style.configure("TNotebook.Tab", background=PANEL, foreground=FG, font=("Segoe UI", 10, "bold"), padding=[10, 4])
style.map("TNotebook.Tab", background=[("selected", "#0f3460")], foreground=[("selected", FG)])

notebook = ttk.Notebook(root)
notebook.pack(fill="both", expand=True, padx=10, pady=10)

# ── TAB 1: ALLOCATION ──
alloc_tab = tk.Frame(notebook, bg=BG)
notebook.add(alloc_tab, text="Allocation")

# Summary bar
summary = tk.Frame(alloc_tab, bg=PANEL, bd=1, relief="solid")
summary.pack(fill="x", padx=10, pady=(10, 5))
tk.Label(summary, text="Budget", bg=PANEL, fg="#888", font=("Segoe UI", 9)).grid(row=0, column=0, padx=15, pady=(8, 0))
tk.Label(summary, text=f"${{portfolio['budget']:,.0f}}", bg=PANEL, fg=FG, font=("Segoe UI", 16, "bold")).grid(row=1, column=0, padx=15, pady=(0, 8))
tk.Label(summary, text="Positions", bg=PANEL, fg="#888", font=("Segoe UI", 9)).grid(row=0, column=1, padx=15, pady=(8, 0))
tk.Label(summary, text=str(portfolio["num_positions"]), bg=PANEL, fg=FG, font=("Segoe UI", 16, "bold")).grid(row=1, column=1, padx=15, pady=(0, 8))
tk.Label(summary, text="Per Position", bg=PANEL, fg="#888", font=("Segoe UI", 9)).grid(row=0, column=2, padx=15, pady=(8, 0))
tk.Label(summary, text=f"${{portfolio['per_position']:,.2f}}", bg=PANEL, fg=FG, font=("Segoe UI", 16, "bold")).grid(row=1, column=2, padx=15, pady=(0, 8))
tk.Label(summary, text="Portfolio Value", bg=PANEL, fg="#888", font=("Segoe UI", 9)).grid(row=0, column=3, padx=15, pady=(8, 0))
tk.Label(summary, text=f"${_total_value:,.2f}", bg=PANEL, fg=GREEN, font=("Segoe UI", 16, "bold")).grid(row=1, column=3, padx=15, pady=(0, 8))
tk.Label(summary, text="10-Yr Est.", bg=PANEL, fg="#888", font=("Segoe UI", 9)).grid(row=0, column=4, padx=15, pady=(8, 0))
tk.Label(summary, text=f"${_future:,.0f}", bg=PANEL, fg=GREEN, font=("Segoe UI", 16, "bold")).grid(row=1, column=4, padx=15, pady=(0, 8))
for c in range(5):
    summary.grid_columnconfigure(c, weight=1)

# Allocation table
headers = ["Symbol", "Type", "Price", "Allocation", "Shares", "Value", "Focus"]
table_frame = tk.Frame(alloc_tab, bg=BG)
table_frame.pack(fill="both", expand=True, padx=10, pady=5)

for col, h in enumerate(headers):
    tk.Label(table_frame, text=h, bg=PANEL, fg=FG, font=("Segoe UI", 10, "bold"), padx=8, pady=6, bd=1, relief="solid").grid(row=0, column=col, sticky="nsew")
    table_frame.grid_columnconfigure(col, weight=1)

total_row_val = 0.0
for i, alloc in enumerate(portfolio["allocations"]):
    row_bg = PANEL if i % 2 == 0 else "#1e2a4a"
    price = alloc.get("price") or 0
    shares = alloc.get("shares") or 0
    val = price * shares
    total_row_val += val
    vals = [
        alloc["symbol"],
        alloc["type"],
        f"${{price:,.2f}}" if price else "—",
        f"${{alloc['allocation']:,.2f}}",
        f"{{shares:.4f}}" if shares else "—",
        f"${{val:,.2f}}" if val else "—",
        alloc["focus"],
    ]
    for col, v in enumerate(vals):
        tk.Label(table_frame, text=v, bg=row_bg, fg=FG, font=("Segoe UI", 10), padx=8, pady=4, bd=1, relief="solid").grid(row=i+1, column=col, sticky="nsew")

# Totals row
row_bg = "#0f3460"
tk.Label(table_frame, text="TOTAL", bg=row_bg, fg=FG, font=("Segoe UI", 10, "bold"), padx=8, pady=4, bd=1, relief="solid").grid(row=len(portfolio["allocations"])+1, column=0, sticky="nsew")
for c in range(1, 5):
    tk.Label(table_frame, text="", bg=row_bg, fg=FG, font=("Segoe UI", 10), padx=8, pady=4, bd=1, relief="solid").grid(row=len(portfolio["allocations"])+1, column=c, sticky="nsew")
tk.Label(table_frame, text=f"${{total_row_val:,.2f}}", bg=row_bg, fg=GREEN, font=("Segoe UI", 10, "bold"), padx=8, pady=4, bd=1, relief="solid").grid(row=len(portfolio["allocations"])+1, column=5, sticky="nsew")
tk.Label(table_frame, text="", bg=row_bg, fg=FG, font=("Segoe UI", 10), padx=8, pady=4, bd=1, relief="solid").grid(row=len(portfolio["allocations"])+1, column=6, sticky="nsew")

# ── TAB 2: VISUALIZATION ──
vis_tab = tk.Frame(notebook, bg=BG)
notebook.add(vis_tab, text="Visualization")

if chart_path:
    img = Image.open(chart_path)
    w, h = img.size
    max_w, max_h = 1150, 720
    scale = min(max_w / w, max_h / h, 1.0)
    new_size = (int(w * scale), int(h * scale))
    img = img.resize(new_size, Image.LANCZOS)
    photo = ImageTk.PhotoImage(img)
    lbl = tk.Label(vis_tab, image=photo, bg=BG)
    lbl.pack(expand=True)
    lbl.image = photo
else:
    tk.Label(vis_tab, text="Portfolio chart unavailable", bg=BG, fg="#888", font=("Segoe UI", 16)).pack(expand=True)

# ── TAB 3: NOTES ──
notes_tab = tk.Frame(notebook, bg=BG)
notebook.add(notes_tab, text="Notes")

txt = scrolledtext.ScrolledText(notes_tab, wrap=tk.WORD, bg=PANEL, fg=FG, font=("Consolas", 11), padx=15, pady=15)
txt.pack(fill="both", expand=True, padx=10, pady=10)
txt.insert(tk.END, {_notes_text!r})
txt.config(state=tk.DISABLED)

root.mainloop()
'''
    script_path.write_text(script, encoding="utf-8")
    return script_path


def build_education_window(
    topic: str,
    content: str,
    output_dir: Path,
    scripts_dir: Path,
) -> Path:
    """Generate an education content window."""
    data_path = _serialize_data({
        "mode": "education",
        "topic": topic,
        "content": content,
    }, output_dir)

    script_path = scripts_dir / f"finance_edu_{int(time.time())}.py"

    script = f'''import tkinter as tk
from tkinter import scrolledtext
import json

DATA_PATH = r"{data_path}"

with open(DATA_PATH, "r", encoding="utf-8") as f:
    DATA = json.load(f)

BG = "{BG_COLOR}"
PANEL = "{PANEL_COLOR}"
FG = "{TEXT_COLOR}"

root = tk.Tk()
root.title(f"JARVIS Finance — Learn: {{DATA['topic']}}")
root.geometry("900x700")
root.configure(bg=BG)

header = tk.Frame(root, bg=PANEL, bd=1, relief="solid")
header.pack(fill="x", padx=10, pady=(10, 5))
tk.Label(header, text=DATA["topic"].title(), bg=PANEL, fg=FG, font=("Segoe UI", 16, "bold")).pack(padx=20, pady=15)

txt = scrolledtext.ScrolledText(root, wrap=tk.WORD, bg=PANEL, fg=FG, font=("Consolas", 11), padx=20, pady=20)
txt.pack(fill="both", expand=True, padx=10, pady=5)
txt.insert(tk.END, DATA["content"])
txt.config(state=tk.DISABLED)

disclaimer = tk.Label(root, text="Educational information only. Not financial advice.", bg=BG, fg="#666", font=("Segoe UI", 9, "italic"))
disclaimer.pack(pady=(0, 10))

root.mainloop()
'''
    script_path.write_text(script, encoding="utf-8")
    return script_path


def build_market_overview_window(
    market_data: dict,
    output_dir: Path,
    scripts_dir: Path,
) -> Path:
    """Generate a market overview dashboard."""
    data_path = _serialize_data({
        "mode": "market",
        "market": market_data,
    }, output_dir)

    script_path = scripts_dir / f"finance_market_{int(time.time())}.py"

    script = f'''import tkinter as tk
from tkinter import scrolledtext
import json

DATA_PATH = r"{data_path}"

with open(DATA_PATH, "r", encoding="utf-8") as f:
    DATA = json.load(f)

market = DATA["market"]

BG = "{BG_COLOR}"
PANEL = "{PANEL_COLOR}"
FG = "{TEXT_COLOR}"
GREEN = "{ACCENT_GREEN}"
RED = "{ACCENT_RED}"

root = tk.Tk()
root.title("JARVIS Finance — Market Overview")
root.geometry("900x600")
root.configure(bg=BG)

header = tk.Frame(root, bg=PANEL, bd=1, relief="solid")
header.pack(fill="x", padx=10, pady=(10, 5))
tk.Label(header, text="Market Overview", bg=PANEL, fg=FG, font=("Segoe UI", 18, "bold")).pack(padx=20, pady=15)

indices_frame = tk.Frame(root, bg=BG)
indices_frame.pack(fill="x", padx=10, pady=5)

for sym, info in market.items():
    if not isinstance(info, dict):
        continue
    card = tk.Frame(indices_frame, bg=PANEL, bd=1, relief="solid", padx=15, pady=10)
    card.pack(fill="x", pady=3)
    chg = info.get("change_pct", 0)
    color = GREEN if chg >= 0 else RED
    sign = "+" if chg >= 0 else ""
    tk.Label(card, text=info.get("name", sym), bg=PANEL, fg="#888", font=("Segoe UI", 10)).pack(anchor="w")
    line = tk.Frame(card, bg=PANEL)
    line.pack(fill="x")
    tk.Label(line, text=sym, bg=PANEL, fg=FG, font=("Segoe UI", 14, "bold")).pack(side="left")
    price = info.get("price")
    if price:
        tk.Label(line, text=f"${{price:,.2f}}", bg=PANEL, fg=FG, font=("Segoe UI", 14)).pack(side="left", padx=(10, 0))
    tk.Label(line, text=f"{{sign}}{{chg:.2f}}%", bg=PANEL, fg=color, font=("Segoe UI", 14, "bold")).pack(side="right")

txt = scrolledtext.ScrolledText(root, wrap=tk.WORD, bg=PANEL, fg=FG, font=("Consolas", 11), padx=15, pady=15, height=8)
txt.pack(fill="both", expand=True, padx=10, pady=10)
txt.insert(tk.END, market.get("_summary", "Market data loaded."))
txt.config(state=tk.DISABLED)

root.mainloop()
'''
    script_path.write_text(script, encoding="utf-8")
    return script_path
