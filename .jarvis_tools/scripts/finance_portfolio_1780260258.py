import tkinter as tk
from tkinter import ttk, scrolledtext
from PIL import Image, ImageTk
import json

DATA_PATH = r"G:\Python Projects\J.A.R.V.I.S\.jarvis_tools\outputs\finance\finance_data_1780260258.json"

with open(DATA_PATH, "r", encoding="utf-8") as f:
    DATA = json.load(f)

portfolio = DATA["portfolio"]
chart_path = DATA.get("chart_path")

BG = "#1a1a2e"
PANEL = "#16213e"
FG = "#e0e0e0"
GREEN = "#00d4aa"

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
tk.Label(summary, text="Budget", bg=PANEL, fg="#888", font=("Segoe UI", 9)).grid(row=0, column=0, padx=20, pady=(8, 0))
tk.Label(summary, text=f"${portfolio['budget']:,.0f}", bg=PANEL, fg=FG, font=("Segoe UI", 16, "bold")).grid(row=1, column=0, padx=20, pady=(0, 8))
tk.Label(summary, text="Positions", bg=PANEL, fg="#888", font=("Segoe UI", 9)).grid(row=0, column=1, padx=20, pady=(8, 0))
tk.Label(summary, text=str(portfolio["num_positions"]), bg=PANEL, fg=FG, font=("Segoe UI", 16, "bold")).grid(row=1, column=1, padx=20, pady=(0, 8))
tk.Label(summary, text="Per Position", bg=PANEL, fg="#888", font=("Segoe UI", 9)).grid(row=0, column=2, padx=20, pady=(8, 0))
tk.Label(summary, text=f"${portfolio['per_position']:,.2f}", bg=PANEL, fg=FG, font=("Segoe UI", 16, "bold")).grid(row=1, column=2, padx=20, pady=(0, 8))
tk.Label(summary, text="Horizon", bg=PANEL, fg="#888", font=("Segoe UI", 9)).grid(row=0, column=3, padx=20, pady=(8, 0))
tk.Label(summary, text=f"{portfolio['horizon_years']} years", bg=PANEL, fg=FG, font=("Segoe UI", 16, "bold")).grid(row=1, column=3, padx=20, pady=(0, 8))
for c in range(4):
    summary.grid_columnconfigure(c, weight=1)

# Allocation table
headers = ["Symbol", "Type", "Price", "Allocation", "Shares", "Focus", "Risk"]
table_frame = tk.Frame(alloc_tab, bg=BG)
table_frame.pack(fill="both", expand=True, padx=10, pady=5)

for col, h in enumerate(headers):
    tk.Label(table_frame, text=h, bg=PANEL, fg=FG, font=("Segoe UI", 10, "bold"), padx=10, pady=6, bd=1, relief="solid").grid(row=0, column=col, sticky="nsew")
    table_frame.grid_columnconfigure(col, weight=1)

for i, alloc in enumerate(portfolio["allocations"]):
    row_bg = PANEL if i % 2 == 0 else "#1e2a4a"
    vals = [
        alloc["symbol"],
        alloc["type"],
        f"${alloc['price']:,.2f}" if alloc.get("price") else "—",
        f"${alloc['allocation']:,.2f}",
        f"{alloc['shares']:.4f}" if alloc.get("shares") else "—",
        alloc["focus"],
        alloc.get("risk", "moderate"),
    ]
    for col, v in enumerate(vals):
        tk.Label(table_frame, text=v, bg=row_bg, fg=FG, font=("Segoe UI", 10), padx=10, pady=4, bd=1, relief="solid").grid(row=i+1, column=col, sticky="nsew")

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
notes_text = """JARVIS Portfolio Notes
==================================================

• Dollar-cost averaging (DCA) is recommended — invest gradually rather than all at once.
• Review and rebalance annually or when allocations drift >5% from target.
• Consider tax-advantaged accounts (401k, IRA) for long-term holdings.
• This is a starting point for your own research, not a guarantee of returns.

Estimated 10-Year Growth (7% CAGR baseline):
  ${budget:,.0f} today → ~${budget * (1.07 ** 10):,.0f} in 10 years (nominal, not inflation-adjusted)

Past performance does not guarantee future results.
""".format(budget=portfolio["budget"])
txt.insert(tk.END, notes_text)
txt.config(state=tk.DISABLED)

root.mainloop()
