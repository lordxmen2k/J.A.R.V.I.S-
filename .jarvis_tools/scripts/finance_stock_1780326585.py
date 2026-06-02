import tkinter as tk
from tkinter import ttk, scrolledtext
from PIL import Image, ImageTk
import json

DATA_PATH = r"G:\Python Projects\J.A.R.V.I.S\.jarvis_tools\outputs\finance\finance_data_1780326585.json"

with open(DATA_PATH, "r", encoding="utf-8") as f:
    DATA = json.load(f)

stock = DATA["stock"]
news = DATA["news"]
charts = DATA.get("charts", {})

BG = "#1a1a2e"
PANEL = "#16213e"
FG = "#e0e0e0"
GREEN = "#00d4aa"
RED = "#ff4757"

root = tk.Tk()
root.title("JARVIS Finance — Grayscale Ethereum Mini Trust ETF (ETH)")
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
    ("Price", f"${price:,.2f}" if isinstance(price, (int, float)) else price, FG),
    ("Change", f"{sign}{change:,.2f} ({chg_pct:+.2f}%)", color),
    ("Volume", f"{stock.get('volume'):,}" if stock.get('volume') else "—", FG),
    ("Market Cap", (
        f"${stock.get('market_cap')/1e12:.2f}T" if stock.get('market_cap') and stock.get('market_cap') >= 1e12 else
        f"${stock.get('market_cap')/1e9:.1f}B" if stock.get('market_cap') else "—"
    ), FG),
]):
    tk.Label(bar, text=label, bg=PANEL, fg="#888", font=("Segoe UI", 9)).grid(row=0, column=col, padx=20, pady=(8, 0), sticky="w")
    tk.Label(bar, text=value, bg=PANEL, fg=val_color, font=("Segoe UI", 14, "bold")).grid(row=1, column=col, padx=20, pady=(0, 8), sticky="w")
    bar.grid_columnconfigure(col, weight=1)

# Stats panel
stats_frame = tk.Frame(overview, bg=PANEL, bd=1, relief="solid")
stats_frame.pack(fill="both", expand=True, padx=10, pady=5)

stats = [
    ("P/E Ratio", f"{stock.get('pe_ratio'):.2f}" if stock.get("pe_ratio") is not None else "—"),
    ("EPS", f"${stock.get('eps'):.2f}" if stock.get("eps") is not None else "—"),
    ("Beta", f"{stock.get('beta'):.2f}" if stock.get("beta") is not None else "—"),
    ("Dividend Yield", f"{stock.get('dividend_yield'):.2f}%" if stock.get("dividend_yield") is not None else "—"),
    ("52-Week High", f"${stock.get('52_week_high'):,.2f}" if stock.get("52_week_high") else "—"),
    ("52-Week Low", f"${stock.get('52_week_low'):,.2f}" if stock.get("52_week_low") else "—"),
    ("SMA 20", f"${stock.get('sma_20'):,.2f}" if stock.get("sma_20") else "—"),
    ("SMA 50", f"${stock.get('sma_50'):,.2f}" if stock.get("sma_50") else "—"),
    ("SMA 200", f"${stock.get('sma_200'):,.2f}" if stock.get("sma_200") else "—"),
    ("RSI (14)", f"{stock.get('rsi_14'):.1f}" if stock.get("rsi_14") else "—"),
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
    news_txt.insert(tk.END, f"• {h}\n\n")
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
