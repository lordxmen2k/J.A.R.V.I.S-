# -*- coding: utf-8 -*-
"""
JARVIS v13 — Response Forge
═══════════════════════════════════════════════════════════════════════════════
Routes JARVIS responses to the optimal output format.
Not just speech — files, dashboards, code, visualizations.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from modules.v13.formatters.pdf_forge import PDFForge
from modules.v13.formatters.html_dashboard import DashboardForge
from modules.v13.formatters.code_sandbox import CodeSandbox
from modules.v13.formatters.spreadsheet_forge import SpreadsheetForge
from modules.v13.formatters.newspaper_forge import NewspaperForge


class OutputArtifact:
    """
    Represents a generated output from JARVIS.
    Contains both the spoken summary and any file artifact.
    """

    def __init__(
        self,
        spoken_summary: str,
        file_path: Path | None = None,
        file_format: str | None = None,
        open_action: str | None = None,
    ):
        self.spoken_summary = spoken_summary
        self.file_path = file_path
        self.file_format = file_format
        self.open_action = open_action

    def __repr__(self) -> str:
        return f"OutputArtifact(spoken='{self.spoken_summary[:50]}...', file={self.file_path})"


class ResponseForge:
    """
    Multi-format output router. Decides what to generate based on intent.
    """

    # Intent → (formatter_name, default_prompt)
    _INTENT_FORMATS = {
        "generate_report": ("pdf", "Generate a comprehensive report on the following:"),
        "write_code": ("code", "Write a Python script that:"),
        "execute_code": ("code", "Execute the following code:"),
        "make_dashboard": ("html", "Create a dashboard for:"),
        "make_spreadsheet": ("spreadsheet", "Create a spreadsheet for:"),
        "portfolio_advice": ("html", "Portfolio analysis:"),
        "market_overview": ("html", "Market overview dashboard:"),
        "newspaper": ("newspaper", "Generate a newspaper on:"),
    }

    def __init__(self, base_output_dir: Path):
        self.base_dir = Path(base_output_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

        self.pdf_forge = PDFForge(self.base_dir / "pdfs")
        self.dashboard_forge = DashboardForge(self.base_dir / "dashboards")
        self.code_sandbox = CodeSandbox(self.base_dir / "code")
        self.spreadsheet_forge = SpreadsheetForge(self.base_dir / "spreadsheets")
        self.newspaper_forge = NewspaperForge(self.base_dir / "newspapers")

        self._formatters = {
            "pdf": self.pdf_forge,
            "html": self.dashboard_forge,
            "code": self.code_sandbox,
            "spreadsheet": self.spreadsheet_forge,
            "newspaper": self.newspaper_forge,
        }

    def forge(self, query: str, content: str, intent: str) -> OutputArtifact:
        """
        Generate the optimal output for this query.

        Returns an OutputArtifact with spoken summary + optional file.
        """
        formatter_name, _ = self._INTENT_FORMATS.get(intent, (None, None))

        if not formatter_name:
            # Default: just speak
            return OutputArtifact(spoken_summary=content)

        formatter = self._formatters.get(formatter_name)
        if not formatter or not formatter.available():
            # Formatter missing — tell user how to install
            return OutputArtifact(
                spoken_summary=f"{content} (To generate {formatter_name} output, install the required library. Check the docs.)"
            )

        # Route to the right formatter
        if formatter_name == "pdf":
            return self._forge_pdf(query, content)
        elif formatter_name == "html":
            return self._forge_dashboard(query, content)
        elif formatter_name == "code":
            return self._forge_code(query, content)
        elif formatter_name == "spreadsheet":
            return self._forge_spreadsheet(query, content)
        elif formatter_name == "newspaper":
            return self._forge_newspaper(query, content)

        return OutputArtifact(spoken_summary=content)

    def _forge_pdf(self, query: str, content: str) -> OutputArtifact:
        summary, path = self.pdf_forge.generate(
            title=query[:60].rstrip("?"),
            content=content,
        )
        return OutputArtifact(
            spoken_summary=summary,
            file_path=path,
            file_format="pdf",
            open_action="open_browser" if path else None,
        )

    def _forge_dashboard(self, query: str, content: str) -> OutputArtifact:
        # For now, create a simple text dashboard
        # In future, parse content into widgets
        summary, path = self.dashboard_forge.generate(
            title=query[:60].rstrip("?"),
            widgets=[
                {
                    "type": "text",
                    "title": "Summary",
                    "data": {"text": content[:500]},
                },
            ],
        )
        return OutputArtifact(
            spoken_summary=summary,
            file_path=path,
            file_format="html",
            open_action="open_browser" if path else None,
        )

    def _forge_code(self, query: str, content: str) -> OutputArtifact:
        summary, path = self.code_sandbox.write_code(
            description=query[:60],
            code=content,
        )
        return OutputArtifact(
            spoken_summary=summary,
            file_path=path,
            file_format="py",
            open_action="open_editor" if path else None,
        )

    def _forge_spreadsheet(self, query: str, content: str) -> OutputArtifact:
        # Parse simple table from content
        # Look for | delimited rows
        import re
        lines = content.strip().split("\n")
        headers = []
        rows = []
        for line in lines:
            if "|" in line:
                cells = [c.strip() for c in line.split("|") if c.strip()]
                if cells:
                    if not headers:
                        headers = cells
                    else:
                        rows.append(cells)

        if not headers:
            headers = ["Item", "Value"]
            rows = [[content[:50], ""]]

        summary, path = self.spreadsheet_forge.generate(
            title=query[:60].rstrip("?"),
            sheets=[{
                "name": "Data",
                "headers": headers,
                "rows": rows,
            }],
            format="xlsx",
        )
        return OutputArtifact(
            spoken_summary=summary,
            file_path=path,
            file_format="xlsx",
            open_action="open_spreadsheet" if path else None,
        )

    def _forge_newspaper(self, query: str, content: str) -> OutputArtifact:
        # Content is a JSON string of articles passed from the orchestrator
        try:
            import json
            articles = json.loads(content) if content.strip().startswith("[") else []
        except Exception:
            articles = []
        summary, path = self.newspaper_forge.generate(
            title=query[:60].rstrip("?"),
            articles=articles,
        )
        return OutputArtifact(
            spoken_summary=summary,
            file_path=path,
            file_format="html",
            open_action="open_browser" if path else None,
        )

    def get_status(self) -> dict[str, bool]:
        """Return availability of each formatter."""
        return {
            name: fmt.available()
            for name, fmt in self._formatters.items()
        }


# ── Smoke test ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    forge = ResponseForge(Path("outputs"))
    print("Formatter status:", forge.get_status())

    artifact = forge.forge(
        query="Generate a report on my portfolio",
        content="## Portfolio Performance\n\nYour portfolio is up 12.3%.\n\n| Ticker | Value | Change |\n| VTI | $28,400 | +1.2% |\n| SCHD | $12,300 | +0.8% |",
        intent="generate_report",
    )
    print(f"\nArtifact: {artifact}")
