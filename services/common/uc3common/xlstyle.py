"""One look for every spreadsheet the system writes (exports, approval sheet, reconciliation, audit trail):
a title block, a coloured header row, borders, units in the headers, one date format (DD-MMM-YYYY),
highlighted rows for items that need attention. openpyxl only."""
from __future__ import annotations

from datetime import date, datetime

from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

BRAND = "5B3FD1"
HEAD_FILL = PatternFill("solid", fgColor="3F2A9E")
HEAD_FONT = Font(bold=True, color="FFFFFF", size=10)
TITLE_FONT = Font(bold=True, size=14, color="1F2937")
LABEL_FONT = Font(bold=True, size=10, color="6B7280")
BODY_FONT = Font(size=10, color="1F2937")
BOLD = Font(size=10, bold=True, color="1F2937")
THIN = Side(style="thin", color="D1D5DB")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
STRIPE = PatternFill("solid", fgColor="F8F7FF")
REVIEW = PatternFill("solid", fgColor="FEF3C7")      # needs review: amber
DUPLICATE = PatternFill("solid", fgColor="E5E7EB")   # duplicate: grey
FAILED = PatternFill("solid", fgColor="FEE2E2")      # failed / excluded: soft red
GOOD = PatternFill("solid", fgColor="DCFCE7")        # paid / total: soft green
TOTAL = PatternFill("solid", fgColor="EDE9FE")
DATE_FMT = "DD-MMM-YYYY"
MONEY_FMT = "#,##0.00"


def title_block(ws, title: str, facts: list[tuple[str, str]], width_cols: int) -> int:
    """Title in row 1, then label/value pairs; returns the next free row (one blank row after)."""
    ws.cell(row=1, column=1, value=title).font = TITLE_FONT
    r = 2
    for label, value in facts:
        ws.cell(row=r, column=1, value=label).font = LABEL_FONT
        c = ws.cell(row=r, column=2, value=value)
        c.font = BOLD
        r += 1
    ws.sheet_view.showGridLines = False
    ws._uc3_next = r + 1   # noqa: SLF001 - used by table()
    return r + 1


def table(ws, headers: list[str], rows: list[list], *, start_row: int | None = None, widths: list[int] | None = None,
          numeric: set[int] | None = None, money: set[int] | None = None, dates: set[int] | None = None,
          fills: list | None = None, bold_cols: set[int] | None = None, total_row: list | None = None) -> int:
    """A bordered table with a coloured header; returns the row after it. fills: one PatternFill or None per row."""
    numeric, money, dates, bold_cols = numeric or set(), money or set(), dates or set(), bold_cols or set()
    r0 = start_row or getattr(ws, "_uc3_next", 1)
    for c, h in enumerate(headers, start=1):
        cell = ws.cell(row=r0, column=c, value=h)
        cell.font, cell.fill, cell.border = HEAD_FONT, HEAD_FILL, BORDER
        cell.alignment = Alignment(horizontal="right" if (c - 1) in numeric | money else "left", vertical="center",
                                   wrap_text=True)
    ws.row_dimensions[r0].height = 30
    for i, row in enumerate(rows):
        r = r0 + 1 + i
        fill = (fills[i] if fills and i < len(fills) else None) or (STRIPE if i % 2 else None)
        for c, v in enumerate(row, start=1):
            if isinstance(v, str) and (c - 1) in dates:
                v = _as_date(v)
            cell = ws.cell(row=r, column=c, value=v)
            cell.border = BORDER
            cell.font = BOLD if (c - 1) in bold_cols else BODY_FONT
            if fill is not None:
                cell.fill = fill
            if (c - 1) in money:
                cell.number_format = MONEY_FMT
                cell.alignment = Alignment(horizontal="right", vertical="top")
            elif (c - 1) in numeric:
                cell.alignment = Alignment(horizontal="right", vertical="top")
            elif isinstance(v, (date, datetime)):
                cell.number_format = DATE_FMT
                cell.alignment = Alignment(horizontal="left", vertical="top")
            else:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
    end = r0 + 1 + len(rows)
    if total_row:
        for c, v in enumerate(total_row, start=1):
            cell = ws.cell(row=end, column=c, value=v)
            cell.font, cell.fill, cell.border = BOLD, TOTAL, BORDER
            if (c - 1) in money:
                cell.number_format = MONEY_FMT
                cell.alignment = Alignment(horizontal="right")
        end += 1
    for c, w in enumerate(widths or [], start=1):
        ws.column_dimensions[get_column_letter(c)].width = w
    ws.freeze_panes = ws.cell(row=r0 + 1, column=1)
    if rows:
        ws.auto_filter.ref = f"A{r0}:{get_column_letter(len(headers))}{r0 + len(rows)}"
    return end + 1


def legend(ws, row: int, items: list[tuple[PatternFill, str]]) -> int:
    for i, (fill, text) in enumerate(items):
        ws.cell(row=row + i, column=1).fill = fill
        ws.cell(row=row + i, column=1).border = BORDER
        ws.cell(row=row + i, column=2, value=text).font = BODY_FONT
    return row + len(items) + 1


def _as_date(v: str):
    try:
        return date.fromisoformat(v[:10])
    except ValueError:
        return v
