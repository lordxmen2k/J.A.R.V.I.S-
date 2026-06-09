import tkinter as tk
from tkinter import scrolledtext
import json

DATA_PATH = r"G:\Python Projects\J.A.R.V.I.S\.jarvis_tools\outputs\finance\finance_data_1781018617.json"

with open(DATA_PATH, "r", encoding="utf-8") as f:
    DATA = json.load(f)

market = DATA["market"]

BG = "#1a1a2e"
PANEL = "#16213e"
FG = "#e0e0e0"
GREEN = "#00d4aa"
RED = "#ff4757"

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
        tk.Label(line, text=f"${price:,.2f}", bg=PANEL, fg=FG, font=("Segoe UI", 14)).pack(side="left", padx=(10, 0))
    tk.Label(line, text=f"{sign}{chg:.2f}%", bg=PANEL, fg=color, font=("Segoe UI", 14, "bold")).pack(side="right")

txt = scrolledtext.ScrolledText(root, wrap=tk.WORD, bg=PANEL, fg=FG, font=("Consolas", 11), padx=15, pady=15, height=8)
txt.pack(fill="both", expand=True, padx=10, pady=10)
txt.insert(tk.END, market.get("_summary", "Market data loaded."))
txt.config(state=tk.DISABLED)

root.mainloop()
