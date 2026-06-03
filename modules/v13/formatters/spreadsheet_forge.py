# -*- coding: utf-8 -*-
"""
JARVIS v13 — Spreadsheet Forge
═══════════════════════════════════════════════════════════════════════════════
Generates Excel (.xlsx) and CSV spreadsheets with formulas and formatting.
"""

from __future__ import annotations

import csv
import time
from pathlib import Path
from typing import Any

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    _HAS_OPENPYXL = True
except ImportError:
    _HAS_OPENPYXL = False

try:
    import pandas as pd
    _HAS_PANDAS = True
except ImportError:
    _HAS_PANDAS = False


class SpreadsheetForge:
    """Generate spreadsheets with data, formulas, and styling."""

    def __init__(self, output_dir: Path):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def available(self) -> bool:
        return _HAS_OPENPYXL or _HAS_PANDAS

    def generate(
        self,
        title: str,
        sheets: list[dict[str, Any]],
        format: str = "xlsx",  # "xlsx" | "csv"
        filename: str | None = None,
    ) -> tuple[str, Path | None]:
        """
        Generate a spreadsheet.

        sheets: list of dicts with keys:
            name: str (sheet name)
            headers: list[str]
            rows: list[list[Any]]
            formulas: dict[col_letter, str]  # e.g. {"E": "=SUM(B2:D2)"}
        """
        if format == "xlsx" and _HAS_OPENPYXL:
            return self._generate_xlsx(title, sheets, filename)
        if format in ("csv", "xlsx"):
            # CSV fallback (one sheet only)
            if sheets:
                return self._generate_csv(title, sheets[0], filename)
        return "Spreadsheet generation requires openpyxl or pandas. Install: pip install openpyxl", None

    def _generate_xlsx(
        self,
        title: str,
        sheets: list[dict[str, Any]],
        filename: str | None = None,
    ) -> tuple[str, Path | None]:
        from openpyxl import Workbook
        from openpyxl.utils import get_column_letter

        wb = Workbook()
        # Remove default sheet
        wb.remove(wb.active)

        for sheet_data in sheets:
            ws = wb.create_sheet(title=sheet_data.get("name", "Sheet1"))
            headers = sheet_data.get("headers", [])
            rows = sheet_data.get("rows", [])
            formulas = sheet_data.get("formulas", {})

            # Header row
            for col_idx, header in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col_idx, value=header)
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill(start_color="16213E", end_color="16213E", fill_type="solid")
                cell.alignment = Alignment(horizontal="center")

            # Data rows
            for row_idx, row in enumerate(rows, 2):
                for col_idx, value in enumerate(row, 1):
                    cell = ws.cell(row=row_idx, column=col_idx, value=value)
                    # Alternate row colors
                    if row_idx % 2 == 0:
                        cell.fill = PatternFill(start_color="F0F4F8", end_color="F0F4F8", fill_type="solid")

            # Apply formulas
            for col_letter, formula_template in formulas.items():
                for row_idx in range(2, len(rows) + 2):
                    formula = formula_template.replace("{row}", str(row_idx))
                    ws[f"{col_letter}{row_idx}"] = formula

            # Auto-width columns
            for col_idx in range(1, len(headers) + 1):
                col_letter = get_column_letter(col_idx)
                max_length = 0
                for row in ws.iter_rows(min_col=col_idx, max_col=col_idx):
                    for cell in row:
                        try:
                            if cell.value:
                                max_length = max(max_length, len(str(cell.value)))
                        except Exception:
                            pass
                ws.column_dimensions[col_letter].width = min(max_length + 4, 50)

        if not filename:
            safe = "".join(c if c.isalnum() else "_" for c in title)[:30]
            filename = f"{safe}_{int(time.time())}.xlsx"

        out_path = self.output_dir / filename
        wb.save(str(out_path))

        total_rows = sum(len(s.get("rows", [])) for s in sheets)
        summary = f"Spreadsheet '{title}' generated. {len(sheets)} sheets, {total_rows} rows. Saved to {out_path.name}."
        return summary, out_path

    def _generate_csv(
        self,
        title: str,
        sheet_data: dict[str, Any],
        filename: str | None = None,
    ) -> tuple[str, Path | None]:
        headers = sheet_data.get("headers", [])
        rows = sheet_data.get("rows", [])

        if not filename:
            safe = "".join(c if c.isalnum() else "_" for c in title)[:30]
            filename = f"{safe}_{int(time.time())}.csv"

        out_path = self.output_dir / filename
        with open(out_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            writer.writerows(rows)

        summary = f"CSV '{title}' generated. {len(rows)} rows. Saved to {out_path.name}."
        return summary, out_path


# ── Smoke test ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    forge = SpreadsheetForge(Path("outputs/spreadsheets"))
    print(f"Available: {forge.available()}")
    if forge.available():
        summary, path = forge.generate(
            title="Monthly Budget",
            sheets=[
                {
                    "name": "Expenses",
                    "headers": ["Category", "Budget", "Actual", "Remaining"],
                    "rows": [
                        ["Rent", 2000, 2000, 0],
                        ["Groceries", 600, 540, 60],
                        ["Utilities", 200, 180, 20],
                        ["Entertainment", 300, 450, -150],
                    ],
                    "formulas": {
                        "D": "=B{row}-C{row}",
                    },
                },
            ],
            format="xlsx",
        )
        print(f"Result: {summary}")
        print(f"Path: {path}")
