
import tkinter as tk
from tkinter import scrolledtext

root = tk.Tk()
root.title("JARVIS Recipe: Know, Favorite Food Is Ethiopian")
root.geometry("700x600")
root.configure(bg='#1a1a2e')

txt = scrolledtext.ScrolledText(root, wrap=tk.WORD, bg='#16213e', fg='#e0e0e0', font=('Consolas', 12), padx=15, pady=15)
txt.pack(expand=True, fill='both', padx=10, pady=10)
with open(r"G:/Python Projects/J.A.R.V.I.S/.jarvis_tools/outputs/recipes/know,_favorite_food_is_ethiopian_recipe.txt", encoding='utf-8') as f:
    txt.insert(tk.END, f.read())
txt.config(state=tk.DISABLED)

root.mainloop()
