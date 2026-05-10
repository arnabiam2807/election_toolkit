"""Excel reporter: writes a multi-sheet workbook from analysis outputs."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from openpyxl.utils.dataframe import dataframe_to_rows


HEADER_FILL = PatternFill("solid", start_color="305496")
HEADER_FONT = Font(bold=True, color="FFFFFF", name="Arial", size=11)
BODY_FONT = Font(name="Arial", size=10)
TITLE_FONT = Font(bold=True, size=14, name="Arial", color="1F3864")


class ExcelReporter:
    """Writes a polished multi-sheet Excel report."""

    def __init__(self, output_path: str | Path):
        self.output_path = Path(output_path)
        self.wb = Workbook()
        # Remove default empty sheet; we'll add our own
        self.wb.remove(self.wb.active)

    def add_sheet(self, title: str, df: pd.DataFrame, description: str = ""):
        """Add a DataFrame as a formatted sheet."""
        # Excel sheet titles max 31 chars and disallow some characters
        safe_title = title[:31].replace("/", "-").replace("\\", "-").replace("?", "")
        ws = self.wb.create_sheet(safe_title)

        ws["A1"] = title
        ws["A1"].font = TITLE_FONT
        row_offset = 2
        if description:
            ws[f"A{row_offset}"] = description
            ws[f"A{row_offset}"].font = Font(italic=True, name="Arial", size=10, color="595959")
            ws[f"A{row_offset}"].alignment = Alignment(wrap_text=True)
            row_offset += 2
        else:
            row_offset += 1

        # Reset index if it's a meaningful index
        if df.index.name is not None or not isinstance(df.index, pd.RangeIndex):
            df = df.reset_index()

        # Write header
        for col_idx, col_name in enumerate(df.columns, start=1):
            cell = ws.cell(row=row_offset, column=col_idx, value=str(col_name))
            cell.font = HEADER_FONT
            cell.fill = HEADER_FILL
            cell.alignment = Alignment(horizontal="center", vertical="center")

        # Write data
        for r_idx, row in enumerate(df.itertuples(index=False), start=row_offset + 1):
            for c_idx, value in enumerate(row, start=1):
                # Convert non-serializable (e.g. Categorical, numpy types)
                if pd.isna(value):
                    val = ""
                elif hasattr(value, "item"):
                    val = value.item()
                else:
                    val = value
                cell = ws.cell(row=r_idx, column=c_idx, value=val)
                cell.font = BODY_FONT

        # Auto-size columns based on content (capped)
        for col_idx, col_name in enumerate(df.columns, start=1):
            max_len = max(
                [len(str(col_name))] +
                [len(str(v)) for v in df.iloc[:, col_idx - 1].head(50).tolist()]
            )
            ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 2, 10), 40)

        ws.freeze_panes = ws[f"A{row_offset + 1}"]

    def add_narrative_sheet(self, narrative: dict[str, Any]):
        """Add a 'Findings' sheet with the narrative report."""
        ws = self.wb.create_sheet("Findings", 0)  # Make it the first sheet
        ws["A1"] = "Election Analysis: Key Findings"
        ws["A1"].font = TITLE_FONT
        ws.column_dimensions["A"].width = 110

        row = 3
        sections = [
            ("Headline", [narrative.get("headline", "")]),
            ("Seat Efficiency", [narrative.get("disproportionality", "")]),
            ("Close Contests", [narrative.get("close_contests", "")]),
            ("Swing vs Previous Election", narrative.get("swing_findings", [])),
            ("Demographic Correlations", narrative.get("demographic_findings", [])),
            ("⚠️ Caveat", [narrative.get("caveat", "")]),
        ]
        for heading, items in sections:
            if not items or not any(items):
                continue
            ws.cell(row=row, column=1, value=heading).font = Font(
                bold=True, size=12, name="Arial", color="1F3864"
            )
            row += 1
            for item in items:
                if not item:
                    continue
                cell = ws.cell(row=row, column=1, value=str(item))
                cell.font = BODY_FONT
                cell.alignment = Alignment(wrap_text=True, vertical="top")
                ws.row_dimensions[row].height = max(20, min(80, len(str(item)) // 2))
                row += 1
            row += 1

    def save(self):
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        self.wb.save(self.output_path)
        return self.output_path
