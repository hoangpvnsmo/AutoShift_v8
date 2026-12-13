"""Presentation of the monthly schedule and its check rows."""

from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


def style_schedule(sheet, view, people):
    last = len(view["days"]) + 7
    # Holiday headers are red; their body cells keep the personnel row color.
    weekend_color = "E9F3FB"
    day_colors = [
        weekend_color if day["weekday"] > 4 and not day["holiday"] else None
        for day in view["days"]
    ]
    edge = Side(style="thin", color="FFB7C3CE")
    duty_border = Border(left=edge, right=edge, top=edge, bottom=edge)
    for row, person in enumerate(people, 3):
        sheet.row_dimensions[row].height = 22
        for cell in sheet[row]:
            cell.alignment = Alignment(
                horizontal="left" if cell.column == 2 else "center",
                vertical="center",
            )
        row_color = (
            weekend_color
            if person["role"] == "ADMIN"
            else "F0EBF8"
            if person.get("leader")
            else "FBECEE"
        )
        sheet.cell(row, 2).fill = PatternFill("solid", fgColor=row_color)
        for cell, color in zip(sheet[row][2 : 2 + len(view["days"])], day_colors):
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.font = Font(size=12, color="203E53")
            if view["kind"] in ("official", "proposed"):
                cell.number_format = "@"  # Keep typed 1,3 as one text code in every locale.
            day = view["days"][cell.column - 3]["date"]
            if f"{day}:{person['id']}" in view.get("changed", {}):
                color = "FFFFF2CC"
            cell.fill = PatternFill("solid", fgColor=color or row_color)
            cell.border = duty_border
    for cell in sheet[2]:
        cell.fill = PatternFill("solid", fgColor="17394B")
        cell.font = Font(color="FFFFFF")
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
    for cell, day, color in zip(
        sheet[2][2 : 2 + len(view["days"])], view["days"], day_colors
    ):
        cell.border = duty_border
        if day["holiday"]:
            cell.fill = PatternFill("solid", fgColor="FDEBEC")
            cell.font = Font(color="B43B44")
        elif color:
            cell.fill = PatternFill("solid", fgColor=color)
            cell.font = Font(color="203E53")
    sheet.row_dimensions[2].height = 36
    sheet.column_dimensions["A"].width = 7
    sheet.column_dimensions["B"].width = 26
    for n in range(3, last + 1):
        sheet.column_dimensions[get_column_letter(n)].width = 6
    sheet.freeze_panes = "C3"
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A3
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0


def style_checks(sheet, start, end_column, status_rows, count_rows, count_checks):
    # Count rows are grouped by threshold to keep conditional formatting compact.
    for row in range(start, sheet.max_row + 1):
        sheet.row_dimensions[row].height = 22
        for cell in sheet[row][1:]:
            cell.font = Font(size=11, color="203E53")
            if cell.column > 2:
                cell.alignment = Alignment(
                    horizontal="center", vertical="center", wrap_text=True
                )
    status_range = " ".join(f"C{r}:{end_column}{r}" for r in status_rows)
    count_range = f"C{min(count_rows)}:{end_column}{max(count_rows)}"
    # Excel 2016 reads solid differential fills through their background color.
    # Set both channels explicitly, with opaque ARGB, for conditional formatting.
    good = PatternFill("solid", fgColor="FFC6EFCE", bgColor="FFC6EFCE")
    bad = PatternFill("solid", fgColor="FFFFC7CE", bgColor="FFFFC7CE")
    for status, fill in (
        ("OK", good),
        ("Thiếu", bad),
        ("Chưa có lịch", PatternFill("solid", fgColor="FFFFF2CC", bgColor="FFFFF2CC")),
    ):
        sheet.conditional_formatting.add(
            status_range,
            FormulaRule(formula=[f'C{status_rows[0]}="{status}"'], fill=fill),
        )
    for (minimum, exact), cells in count_checks.items():
        target = minimum if exact is None else exact
        operators = (
            ("lessThan", "greaterThanOrEqual")
            if exact is None
            else ("notEqual", "equal")
        )
        area = count_range if len(count_checks) == 1 else " ".join(cells)
        for operator, fill in zip(operators, (bad, good)):
            sheet.conditional_formatting.add(
                area,
                CellIsRule(operator=operator, formula=[str(target)], fill=fill),
            )
