import tkinter as tk
from tkinter import scrolledtext
import json

DATA_PATH = r"G:\Python Projects\J.A.R.V.I.S\.jarvis_tools\outputs\finance\finance_data_1780258054.json"

with open(DATA_PATH, "r", encoding="utf-8") as f:
    DATA = json.load(f)

BG = "#1a1a2e"
PANEL = "#16213e"
FG = "#e0e0e0"

root = tk.Tk()
root.title(f"JARVIS Finance — Learn: {DATA['topic']}")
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
