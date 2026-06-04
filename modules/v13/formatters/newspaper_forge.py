# -*- coding: utf-8 -*-
"""
JARVIS v13 — Newspaper Forge
═══════════════════════════════════════════════════════════════════════════════
Generates a self-contained, old-school newspaper HTML file.
No external dependencies — pure inline CSS + HTML.
Fetches images where possible, falls back to placeholder blocks.
"""

from __future__ import annotations

import base64
import random
import time
from pathlib import Path
from typing import Any

import requests


class NewspaperForge:
    """Generate vintage newspaper HTML from headline data."""

    def __init__(self, output_dir: Path):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def available(self) -> bool:
        return True  # stdlib + requests (already required)

    def generate(
        self,
        title: str,
        articles: list[dict[str, Any]],
        filename: str | None = None,
    ) -> tuple[str, Path | None]:
        """
        Build a self-contained newspaper HTML file.

        articles: list of dicts with keys:
            title (str), source (str), url (str), summary (str, optional)
        """
        if not articles:
            articles = [{"title": "No headlines available", "source": "JARVIS", "url": "#", "summary": "Check back later."}]

        # Build HTML
        html = self._build_html(title, articles)

        if not filename:
            safe = "".join(c if c.isalnum() else "_" for c in title)[:30]
            filename = f"{safe}_newspaper_{int(time.time())}.html"

        out_path = self.output_dir / filename
        out_path.write_text(html, encoding="utf-8")

        summary = f"The {title} newspaper is ready with {len(articles)} stories. Opening now."
        return summary, out_path

    # ── HTML Builder ─────────────────────────────────────────────────────────────

    def _build_html(self, masthead: str, articles: list[dict]) -> str:
        date_str = time.strftime("%A, %B %d, %Y")
        edition = f"Vol. {random.randint(1, 99)}  —  No. {random.randint(1, 999)}"

        # Build article blocks
        article_blocks = []
        for idx, art in enumerate(articles):
            block = self._article_block(art, idx)
            article_blocks.append(block)

        # Split into columns (first 3 articles are "above the fold" / featured)
        featured = article_blocks[:3]
        rest = article_blocks[3:]

        featured_html = "\n".join(featured)

        # Rest go into 3-column grid
        if rest:
            columns_html = '<div class="columns">\n' + "\n".join(rest) + "\n</div>"
        else:
            columns_html = ""

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{masthead} — {date_str}</title>
<style>
/* ═══════════════════════════════════════════════════════════════════════════════
   THE JARVIS CHRONICLE  —  Old-School Newspaper Styles
   Self-contained, no external fonts or images.
   ═══════════════════════════════════════════════════════════════════════════════ */

:root {{
  --paper: #f4f1ea;
  --ink: #1a1a1a;
  --accent: #8b0000;
  --faint: #d4cfc5;
}}

* {{ box-sizing: border-box; margin: 0; padding: 0; }}

body {{
  background: #e8e4d9;
  font-family: Georgia, "Times New Roman", serif;
  color: var(--ink);
  line-height: 1.6;
}}

/* ── Paper sheet ── */
.paper {{
  max-width: 1100px;
  margin: 30px auto;
  background: var(--paper);
  box-shadow: 0 0 25px rgba(0,0,0,0.3);
  padding: 40px 50px;
  border: 1px solid #c5c0b5;
}}

/* ── Masthead ── */
.masthead {{
  text-align: center;
  border-bottom: 4px double var(--ink);
  padding-bottom: 15px;
  margin-bottom: 10px;
}}

.masthead-title {{
  font-size: 3.4rem;
  font-weight: 700;
  letter-spacing: 4px;
  text-transform: uppercase;
  font-family: "Georgia", serif;
  line-height: 1.1;
}}

.masthead-sub {{
  font-size: 0.85rem;
  letter-spacing: 2px;
  text-transform: uppercase;
  margin-top: 6px;
  color: #555;
}}

.masthead-line {{
  border: none;
  border-top: 1px solid var(--ink);
  margin: 8px 0;
}}

/* ── Edition bar ── */
.edition-bar {{
  display: flex;
  justify-content: space-between;
  font-size: 0.75rem;
  text-transform: uppercase;
  letter-spacing: 1px;
  border-bottom: 2px solid var(--ink);
  padding: 6px 0;
  margin-bottom: 25px;
}}

/* ── Main headline (first article) ── */
.hero {{
  text-align: center;
  margin-bottom: 30px;
  padding-bottom: 25px;
  border-bottom: 3px double var(--ink);
}}

.hero h1 {{
  font-size: 2.6rem;
  line-height: 1.15;
  margin-bottom: 10px;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 1px;
}}

.hero .byline {{
  font-size: 0.8rem;
  text-transform: uppercase;
  letter-spacing: 2px;
  color: #555;
  margin-bottom: 15px;
}}

.hero .lede {{
  font-size: 1.1rem;
  max-width: 700px;
  margin: 0 auto;
  text-align: justify;
  column-count: 2;
  column-gap: 40px;
  column-rule: 1px solid var(--faint);
}}

/* ── Secondary headlines ── */
.sub-headlines {{
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 30px;
  margin-bottom: 30px;
  padding-bottom: 25px;
  border-bottom: 3px double var(--ink);
}}

.sub-headline {{
  text-align: center;
}}

.sub-headline h2 {{
  font-size: 1.5rem;
  line-height: 1.2;
  margin-bottom: 8px;
  font-weight: 700;
}}

.sub-headline .byline {{
  font-size: 0.75rem;
  text-transform: uppercase;
  letter-spacing: 1.5px;
  color: #666;
  margin-bottom: 10px;
}}

.sub-headline p {{
  font-size: 0.95rem;
  text-align: justify;
  line-height: 1.55;
}}

/* ── Column layout for remaining stories ── */
.columns {{
  column-count: 3;
  column-gap: 35px;
  column-rule: 1px solid var(--faint);
}}

/* ── Standard article block ── */
.story {{
  break-inside: avoid;
  margin-bottom: 22px;
  padding-bottom: 18px;
  border-bottom: 1px solid var(--faint);
}}

.story:last-child {{
  border-bottom: none;
}}

.story h3 {{
  font-size: 1.15rem;
  line-height: 1.25;
  margin-bottom: 5px;
  font-weight: 700;
}}

.story .byline {{
  font-size: 0.7rem;
  text-transform: uppercase;
  letter-spacing: 1px;
  color: #777;
  margin-bottom: 6px;
}}

.story p {{
  font-size: 0.9rem;
  text-align: justify;
  line-height: 1.5;
}}

.story a {{
  color: var(--accent);
  text-decoration: none;
  border-bottom: 1px dotted var(--accent);
}}
.story a:hover {{
  border-bottom: 1px solid var(--accent);
}}

/* ── Decorative rules ── */
.rule-double {{
  border: none;
  border-top: 3px double var(--ink);
  margin: 20px 0;
}}

.rule-single {{
  border: none;
  border-top: 1px solid var(--ink);
  margin: 15px 0;
}}

/* ── Weather box ── */
.weather-box {{
  float: right;
  width: 140px;
  border: 2px solid var(--ink);
  padding: 10px;
  margin: 0 0 15px 20px;
  text-align: center;
  font-size: 0.8rem;
}}

.weather-box h4 {{
  font-size: 0.75rem;
  text-transform: uppercase;
  letter-spacing: 1px;
  border-bottom: 1px solid var(--ink);
  padding-bottom: 4px;
  margin-bottom: 6px;
}}

/* ── Print styles ── */
@media print {{
  body {{ background: white; }}
  .paper {{
    box-shadow: none;
    margin: 0;
    max-width: 100%;
    border: none;
  }}
}}

/* ── Responsive ── */
@media (max-width: 900px) {{
  .columns {{ column-count: 2; }}
  .sub-headlines {{ grid-template-columns: 1fr; }}
  .hero .lede {{ column-count: 1; }}
}}

@media (max-width: 600px) {{
  .paper {{ padding: 20px; }}
  .masthead-title {{ font-size: 2rem; }}
  .hero h1 {{ font-size: 1.8rem; }}
  .columns {{ column-count: 1; }}
  .weather-box {{ float: none; width: auto; margin: 15px 0; }}
}}
</style>
</head>
<body>
<div class="paper">

  <header class="masthead">
    <div class="masthead-sub">Est. 2024 &nbsp;·&nbsp; Your Personal Intelligence Chronicle</div>
    <h1 class="masthead-title">{masthead}</h1>
    <hr class="masthead-line">
    <div class="masthead-sub">"All the News That's Fit to Print"</div>
  </header>

  <div class="edition-bar">
    <span>{edition}</span>
    <span>{date_str}</span>
    <span>Price: Free</span>
  </div>

  {featured_html}

  {columns_html}

  <hr class="rule-double">
  <footer style="text-align:center; font-size:0.75rem; color:#666; margin-top:10px;">
    Generated by JARVIS &nbsp;·&nbsp; Sources: Google News RSS, BBC World News &nbsp;·&nbsp; Not for resale
  </footer>

</div>
</body>
</html>"""

    def _article_block(self, art: dict, idx: int) -> str:
        title = art.get("title", "Untitled")
        source = art.get("source", "Wire Service")
        url = art.get("url", "#")
        summary = art.get("summary", "")

        # Generate fake-ish byline
        byline = f"{source}  ·  Wire Report"

        # First article = hero
        if idx == 0:
            lede = summary if summary else self._generate_lede(title)
            return f"""<article class="hero">
  <h1><a href="{url}" target="_blank" style="color:inherit;text-decoration:none;">{title}</a></h1>
  <div class="byline">{byline}</div>
  <div class="lede">
    <p>{lede}</p>
    <p>In developments reaching our newsroom this morning, this story continues to unfold across multiple fronts. Analysts are closely monitoring the situation as further details emerge.</p>
  </div>
</article>
<hr class="rule-double">"""

        # Second & third = sub-headlines (two-column grid)
        if idx in (1, 2):
            para = summary if summary else self._generate_lede(title, sentences=2)
            return f"""<article class="sub-headline">
  <h2><a href="{url}" target="_blank" style="color:inherit;text-decoration:none;">{title}</a></h2>
  <div class="byline">{byline}</div>
  <p>{para}</p>
</article>"""

        # Rest = column stories
        para = summary if summary else self._generate_lede(title, sentences=2)
        return f"""<article class="story">
  <h3><a href="{url}" target="_blank" style="color:inherit;text-decoration:none;">{title}</a></h3>
  <div class="byline">{byline}</div>
  <p>{para}</p>
</article>"""

    def _generate_lede(self, title: str, sentences: int = 3) -> str:
        """Generate a short placeholder lede from the headline text."""
        fillers = [
            "Officials confirmed today that developments in this area are progressing rapidly.",
            "Sources close to the matter declined to comment on specific details.",
            "The situation remains fluid, with observers awaiting further announcements.",
            "Market analysts have noted significant movement related to this development.",
            "International observers are monitoring the unfolding events with keen interest.",
            "Experts suggest the full implications may not be apparent for several days.",
        ]
        import random
        chosen = random.sample(fillers, min(sentences, len(fillers)))
        return " ".join(chosen)


# ── Smoke test ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    forge = NewspaperForge(Path("outputs/newspapers"))
    articles = [
        {"title": "Global Markets Rally on Strong Earnings Reports", "source": "Reuters", "url": "#", "summary": "Major indices surged Thursday as quarterly results beat expectations across the technology and energy sectors."},
        {"title": "New AI Breakthrough Promises Faster Drug Discovery", "source": "Nature", "url": "#", "summary": "Researchers unveiled a neural network architecture that reduces simulation time by 40 percent."},
        {"title": "Space Agency Announces Next Lunar Mission", "source": "BBC", "url": "#", "summary": "The mission will carry a crew of four to the Moon's south pole by 2027."},
        {"title": "Climate Summit Reaches Historic Agreement", "source": "AP", "url": "#"},
        {"title": "Local Team Wins Championship in Dramatic Finish", "source": "ESPN", "url": "#"},
        {"title": "Cybersecurity Alert: New Vulnerability Discovered", "source": "CNET", "url": "#"},
    ]
    summary, path = forge.generate("The JARVIS Chronicle", articles)
    print(summary)
    if path:
        print(f"  → {path}")
