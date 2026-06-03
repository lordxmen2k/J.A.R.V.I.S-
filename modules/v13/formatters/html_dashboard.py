# -*- coding: utf-8 -*-
"""
JARVIS v13 — HTML Dashboard Forge
═══════════════════════════════════════════════════════════════════════════════
Generates interactive HTML dashboards with Chart.js.
Auto-refreshes via meta-refresh. Served by the embedded HTTP server.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

try:
    import jinja2
    _HAS_JINJA = True
except ImportError:
    _HAS_JINJA = False


class DashboardForge:
    """Generate interactive HTML dashboards."""

    def __init__(self, output_dir: Path, template_dir: Path | None = None):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.template_dir = template_dir or Path(__file__).parent.parent / "templates"

    def available(self) -> bool:
        return _HAS_JINJA

    def generate(
        self,
        title: str,
        widgets: list[dict[str, Any]],
        refresh_seconds: int = 300,
        filename: str | None = None,
    ) -> tuple[str, Path | None]:
        """
        Generate an HTML dashboard.

        widgets: list of dicts with keys:
            type: "chart" | "table" | "metric" | "text"
            title: str
            data: dict (chart: {labels, datasets}) or list of dicts (table)
        """
        if not _HAS_JINJA:
            return "HTML dashboards require jinja2. Install: pip install jinja2", None

        env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(self.template_dir)))
        try:
            tpl = env.get_template("dashboard.html.j2")
        except jinja2.TemplateNotFound:
            # Fallback inline template
            tpl = env.from_string(self._INLINE_DASHBOARD)

        html = tpl.render(
            title=title,
            widgets=widgets,
            refresh_seconds=refresh_seconds,
            generated_at=time.strftime("%Y-%m-%d %H:%M:%S"),
        )

        if not filename:
            safe = "".join(c if c.isalnum() else "_" for c in title)[:30]
            filename = f"{safe}_dashboard_{int(time.time())}.html"

        out_path = self.output_dir / filename
        out_path.write_text(html, encoding="utf-8")

        summary = f"Dashboard '{title}' generated with {len(widgets)} widgets. Auto-refreshes every {refresh_seconds}s."
        return summary, out_path

    _INLINE_DASHBOARD = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta http-equiv="refresh" content="{{ refresh_seconds }}">
<title>{{ title }} — JARVIS Dashboard</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: #0a0a0f;
    color: #e0e0e0;
    font-family: 'Segoe UI', Arial, sans-serif;
    padding: 24px;
  }
  h1 {
    font-size: 1.4rem;
    color: #00d4ff;
    letter-spacing: 3px;
    text-transform: uppercase;
    margin-bottom: 20px;
  }
  .meta { color: #666; font-size: 0.8rem; margin-bottom: 24px; }
  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
    gap: 20px;
  }
  .widget {
    background: #0f1520;
    border: 1px solid #1e2a3a;
    border-radius: 10px;
    padding: 18px;
  }
  .widget h3 {
    font-size: 0.95rem;
    color: #88ccff;
    margin-bottom: 12px;
    text-transform: uppercase;
    letter-spacing: 1px;
  }
  .metric-value {
    font-size: 2.2rem;
    color: #00d4ff;
    font-weight: bold;
  }
  .metric-delta { font-size: 0.9rem; margin-left: 8px; }
  .metric-delta.up { color: #4caf50; }
  .metric-delta.down { color: #f44336; }
  table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.85rem;
  }
  th, td {
    padding: 8px 10px;
    text-align: left;
    border-bottom: 1px solid #1e2a3a;
  }
  th { color: #00d4ff; font-weight: 600; }
  tr:hover { background: #1a1f2e; }
</style>
</head>
<body>
<h1>{{ title }}</h1>
<div class="meta">Generated {{ generated_at }} — Refreshes every {{ refresh_seconds }}s</div>
<div class="grid">
{% for w in widgets %}
  <div class="widget">
    <h3>{{ w.title }}</h3>
    {% if w.type == "metric" %}
      <div class="metric-value">{{ w.data.value }}
        <span class="metric-delta {{ 'up' if w.data.delta|float > 0 else 'down' }}">{{ '%+.2f'|format(w.data.delta|float) }}%</span>
      </div>
    {% elif w.type == "table" %}
      <table>
        <tr>{% for col in w.data.columns %}<th>{{ col }}</th>{% endfor %}</tr>
        {% for row in w.data.rows %}
        <tr>{% for cell in row %}<td>{{ cell }}</td>{% endfor %}</tr>
        {% endfor %}
      </table>
    {% elif w.type == "chart" %}
      <canvas id="chart_{{ loop.index }}"></canvas>
      <script>
        new Chart(document.getElementById('chart_{{ loop.index }}'), {
          type: '{{ w.data.chart_type|default("line") }}',
          data: {{ w.data.chart_data|tojson }},
          options: {
            responsive: true,
            plugins: { legend: { labels: { color: '#e0e0e0' } } },
            scales: {
              x: { ticks: { color: '#888' }, grid: { color: '#1e2a3a' } },
              y: { ticks: { color: '#888' }, grid: { color: '#1e2a3a' } }
            }
          }
        });
      </script>
    {% elif w.type == "text" %}
      <p>{{ w.data.text }}</p>
    {% endif %}
  </div>
{% endfor %}
</div>
</body>
</html>"""


# ── Smoke test ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    forge = DashboardForge(Path("outputs/dashboards"))
    print(f"Available: {forge.available()}")
    if forge.available():
        summary, path = forge.generate(
            title="Portfolio Overview",
            widgets=[
                {
                    "type": "metric",
                    "title": "Total Value",
                    "data": {"value": "$142,380", "delta": "+3.2"},
                },
                {
                    "type": "chart",
                    "title": "30-Day Performance",
                    "data": {
                        "chart_type": "line",
                        "chart_data": {
                            "labels": ["Mon", "Tue", "Wed", "Thu", "Fri"],
                            "datasets": [{"label": "Portfolio", "data": [138, 139, 141, 140, 142], "borderColor": "#00d4ff"}],
                        },
                    },
                },
                {
                    "type": "table",
                    "title": "Holdings",
                    "data": {
                        "columns": ["Ticker", "Shares", "Value", "Change"],
                        "rows": [
                            ["VTI", "100", "$28,400", "+1.2%"],
                            ["SCHD", "150", "$12,300", "+0.8%"],
                        ],
                    },
                },
            ],
        )
        print(f"Result: {summary}")
        print(f"Path: {path}")
