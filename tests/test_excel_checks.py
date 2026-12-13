"""Embedded Excel checks stay local to the downloaded workbook."""

from datetime import date
from io import BytesIO

from openpyxl import load_workbook

from autoshift_web.excel.writer import export_month


def sample_view():
    days = [
        {
            "date": f"2027-01-{n:02d}",
            "day": n,
            "weekday": date(2027, 1, n).weekday(),
            "holiday": None,
            "leader_ids": [1, 4, 7, 10],
            "staffing": [{"minimum": 3, "exact": None, "leaders": 1} for _ in range(3)],
        }
        for n in range(1, 32)
    ]
    people = [
        {"id": n, "name": f"Nhân sự {n}", "role": "SHIFT", "leader": n in (1, 4, 7, 10)}
        for n in range(1, 13)
    ]
    previous = {n: str((n - 1) // 3 + 1) if n <= 9 else "OFF" for n in range(1, 13)}
    return {
        "month": "2027-01",
        "kind": "year",
        "status": "planned",
        "days": days,
        "employees": people,
        "statistics": [],
        "schedule": {d["date"]: previous.copy() for d in days},
    }, previous


def test_excel_has_five_live_check_rows_below_staff():
    view, previous = sample_view()
    book = load_workbook(BytesIO(export_month(view, previous=previous)))
    sheet = book.active
    assert book.sheetnames == ["2027-01", "Quy tắc Excel"]
    assert book["Quy tắc Excel"].sheet_state == "hidden"
    assert [sheet.cell(r, 2).value for r in range(15, 20)] == [
        "Check_ĐĐVPT",
        "Check_gối ca (rule 2)",
        "Tổng số ca 1",
        "Tổng số ca 2",
        "Tổng số ca 3",
    ]
    assert sheet.auto_filter.ref is None
    assert sheet.row_dimensions[3].height == 22
    assert sheet["C3"].value == 1 and sheet["C3"].data_type == "n"
    assert sheet["C12"].value is None  # OFF becomes a true blank in the export only.
    assert view["schedule"]["2027-01-01"][10] == "OFF"
    assert all(not cell.font.bold for row in sheet for cell in row)
    for column in ("C", "D", "AG"):
        assert sheet[f"{column}15"].data_type == "f"
        assert sheet[f"{column}16"].data_type == "f"
        for shift in (1, 2, 3):
            formula = sheet[f"{column}{16 + shift}"].value
            assert formula.startswith("=SUMPRODUCT(")
            assert f'{column}$3:{column}$14&""="{shift}"' in formula
            assert ('"1,3"' in formula) == (shift != 2)
    assert "'Quy tắc Excel'!$F$2:$F$13" in sheet["C16"].value
    assert "C$3:C$14" in sheet["D16"].value
    assert "AF$3:AF$14" in sheet["AG16"].value
    assert book["Quy tắc Excel"]["D2"].value == previous[1]
    assert book.calculation.calcMode == "autoNoTable"
    assert book.calculation.fullCalcOnLoad
    rules = [
        r
        for group in sheet.conditional_formatting
        for r in sheet.conditional_formatting[group]
    ]
    assert any(
        r.formula == ['C15="Thiếu"'] and r.dxf.fill.fgColor.rgb == "FFFFC7CE"
        for r in rules
    )
    assert any(r.operator == "lessThan" and r.formula == ["3"] for r in rules)


def test_excel_count_checks_have_solid_opaque_fill_for_excel_2016():
    view, previous = sample_view()
    sheet = load_workbook(BytesIO(export_month(view, previous=previous))).active
    rules = next(
        sheet.conditional_formatting[group]
        for group in sheet.conditional_formatting
        if str(group.sqref) == "C17:AG19"
    )
    for operator, expected_color in (
        ("lessThan", "FFFFC7CE"),
        ("greaterThanOrEqual", "FFC6EFCE"),
    ):
        rule = next(r for r in rules if r.operator == operator)
        assert rule.formula == ["3"]
        assert rule.dxf.fill.patternType == "solid"
        assert rule.dxf.fill.fgColor.rgb == expected_color
        assert rule.dxf.fill.bgColor.rgb == expected_color


def test_excel_leader_flags_follow_exported_row_order():
    view, previous = sample_view()
    view["employees"][0]["role"] = "ADMIN"
    view["employees"][1]["name"] = '=HYPERLINK("https://example.com")'
    book = load_workbook(BytesIO(export_month(view, previous=previous)))
    sheet, rules = book.worksheets
    for row in range(3, 15):
        person_id = sheet.cell(row, 1).value
        assert rules.cell(row - 1, 1).value == person_id
        assert rules.cell(row - 1, 3).value == int(person_id in (1, 4, 7, 10))
        assert rules.cell(row - 1, 4).value == previous[person_id]
    assert rules["B2"].data_type == "s"  # names never become formulas on hidden sheet


def test_excel_missing_boundary_is_explicit_and_can_be_completed_in_file():
    view, _ = sample_view()
    book = load_workbook(BytesIO(export_month(view)))
    assert "COUNTIF(" in book.active["C16"].value
    assert '"Chưa có lịch"' in book.active["C16"].value
    assert book["Quy tắc Excel"]["D2"].value == 0


def test_excel_highlights_both_under_and_overstaffed_shifts():
    view, previous = sample_view()
    for day in view["days"]:
        day["staffing"] = [dict(minimum=4, exact=4, leaders=1) for _ in range(3)]
    view["days"][0]["staffing"][0] = dict(minimum=3, exact=None, leaders=2)
    sheet = load_workbook(BytesIO(export_month(view, previous=previous))).active
    assert "<2" in sheet["C15"].value
    for address, expected in (
        ("C17", {("lessThan", "3"), ("greaterThanOrEqual", "3")}),
        ("C18", {("notEqual", "4"), ("equal", "4")}),
        ("AG19", {("notEqual", "4"), ("equal", "4")}),
    ):
        checks = {
            (r.operator, r.formula[0])
            for g in sheet.conditional_formatting
            if address in g.sqref
            for r in sheet.conditional_formatting[g]
        }
        assert checks == expected
