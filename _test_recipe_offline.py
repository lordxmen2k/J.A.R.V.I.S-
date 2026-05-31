#!/usr/bin/env python3
"""Offline test for recipe text extraction and script generation."""
import re, html as _html
from pathlib import Path

# Simulate scraped DDG HTML (with entities and footer garbage)
raw_html = """
<html><body>
<h2>Doro Wat Recipe - Ethiopian Chicken Stew</h2>
<p>Doro wat is a spicy Ethiopian chicken stew made with berbere spice.</p>
<p>Berber is the heart of this dish. Don&#39;t skip it.</p>
<p>Serve with injera bread for an authentic experience.</p>
<div class="footer">
DuckDuckGo All Regions Argentina Australia Austria Belgium (fr) Belgium (nl) Brazil
Bulgaria Canada (en) Canada (fr) Catalonia Chile China Colombia Croatia Czech Republic
Denmark Estonia Finland France Germany Greece Hong Kong Hungary Iceland India (en)
Indonesia (en) Ireland Israel (en) Italy Japan Korea Latvia Lithuania Malaysia (en)
Mexico Netherlands New Zealand Norway Pakistan (en) Peru Philippines (en) Poland
Portugal Romania Russia Saudi Arabia Singapore Slovakia Slovenia South Africa Spain (ca)
Spain (es) Sweden Switzerland (de) Switzerland (fr) Taiwan Thailand (en) Turkey
US (English) US (Spanish) Ukraine United Kingdom Vietnam (en)
Any Time Past Day Past Week Past Month Past Year
</div>
</body></html>
"""

raw = re.sub(r"<[^>]+>", " ", raw_html)
raw = _html.unescape(raw)
raw = re.sub(r"\s+", " ", raw).strip()

chunks = [s.strip() for s in re.split(r"(?<=[.!?])\s+", raw) if len(s.strip()) > 25]
skip_words = {"duckduckgo", "regions", "argentina", "australia", "austria", "belgium",
              "brazil", "bulgaria", "canada", "catalonia", "chile", "china", "colombia",
              "croatia", "czech", "denmark", "estonia", "finland", "france", "germany",
              "greece", "hong kong", "hungary", "iceland", "india", "indonesia",
              "ireland", "israel", "italy", "japan", "korea", "latvia", "lithuania",
              "malaysia", "mexico", "netherlands", "new zealand", "norway", "pakistan",
              "peru", "philippines", "poland", "portugal", "romania", "russia",
              "saudi arabia", "singapore", "slovakia", "slovenia", "south africa",
              "spain", "sweden", "switzerland", "taiwan", "thailand", "turkey",
              "ukraine", "united kingdom", "vietnam", "past day", "past week",
              "past month", "past year", "any time", "settings", "privacy", "sitemap"}

filtered = []
for c in chunks:
    c_low = c.lower()
    if any(sw in c_low for sw in skip_words):
        continue
    if c_low.count(" ") < 3:
        continue
    filtered.append(c)

description = "\n\n".join(filtered[:12])[:3000]
print("Filtered recipe text:")
print(description)
print("\n---")

# Test script generation
txt_path = Path("_test_recipe_txt.txt")
txt_path.write_text(description, encoding="utf-8")

txt_abs = str(txt_path).replace("\\", "/")
safe_title = "Doro Wat"

script_src = f'''
import tkinter as tk
from tkinter import scrolledtext

root = tk.Tk()
root.title("JARVIS Recipe: {safe_title}")
root.geometry("700x600")
root.configure(bg='#1a1a2e')

txt = scrolledtext.ScrolledText(root, wrap=tk.WORD, bg='#16213e', fg='#e0e0e0', font=('Consolas', 12), padx=15, pady=15)
txt.pack(expand=True, fill='both', padx=10, pady=10)
with open(r"{txt_abs}", encoding='utf-8') as f:
    txt.insert(tk.END, f.read())
txt.config(state=tk.DISABLED)

root.mainloop()
'''

script_path = Path("_test_recipe_script.py")
script_path.write_text(script_src, encoding="utf-8")

# Verify syntax
import py_compile
try:
    py_compile.compile(str(script_path), doraise=True)
    print("Generated script syntax: OK")
except Exception as e:
    print(f"Generated script syntax: FAILED - {e}")

# Cleanup
txt_path.unlink()
script_path.unlink()
print("Cleaned up test files.")
