import tkinter as tk
from tkinter import scrolledtext
root = tk.Tk()
root.title("JARVIS Recipe: Don\'T-Know-What")
root.geometry("700x600")
root.configure(bg='#1a1a2e')
txt = scrolledtext.ScrolledText(root, wrap=tk.WORD, bg='#16213e', fg='#e0e0e0', font=('Consolas', 12), padx=15, pady=15)
txt.pack(expand=True, fill='both', padx=10, pady=10)
txt.insert(tk.END, 'don&#39;t-know-what recipe ingredients steps at DuckDuckGo All Regions Argentina Australia Austria Belgium (fr) Belgium (nl) Brazil Bulgaria Canada (en) Canada (fr) Catalonia Chile China Colombia Croatia Czech Republic Denmark Estonia Finland France Germany Greece Hong Kong Hungary Iceland India (en) Indonesia (en) Ireland Israel (en) Italy Japan Korea Latvia Lithuania Malaysia (en) Mexico Netherlands New Zealand Norway Pakistan (en) Peru Philippines (en) Poland Portugal Romania Russia Saudi Arabia Singapore Slovakia Slovenia South Africa Spain (ca) Spain (es) Sweden Switzerland (de) Switzerland (fr) Taiwan Thailand (en) Turkey US (English) US (Spanish) Ukraine United Kingdom Vietnam (en) Any Time Past Day Past Week Past Month Past Year Recipe Finder by Ingredients | What Can I Make? | RecipeLand recipeland

com/recipes/by_ingredient Search 50,000+ recipes by ingredients you have

Just enter what&#x27;s in your kitchen — no life stories, no popups

Include or exclude any ingredient

SuperCook - Zero Waste Recipe Generator www

com Supercook is a recipe search engine that lets you search by ingredients you have at home

Find thousands of recipes you can make right now with the ingredients you have available at home

From Your Fridge | AI Recipe Generator www

com Hungry and don&#x27;t know what to cook? Free AI tool creates recipes from your pantry ingredients instantly

com/recipe/71484/i-dont-know/ I would always ask my mom &#x27;What&#x27;s for dinner?&#x27; and the response would be &#x27;I don&#x27;t know')
txt.config(state=tk.DISABLED)
root.mainloop()