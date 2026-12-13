"""Cross-check web results against an offline workbook, including both boundaries."""

import os
import subprocess
from io import BytesIO

from openpyxl import load_workbook
from test_excel_checks import sample_view

from autoshift_web.excel.writer import export_month
from autoshift_web.schedule_checks import checker
from autoshift_web.schedule_checks.policy import RuleSet


def test_daily_leaders_and_month_boundary(monkeypatch, tmp_path):
    view, previous = sample_view()
    days = view["days"]
    # A double shift covers 1 and 3, not 2, and counts only once on the prior day.
    for n in (3, 4):
        row = view["schedule"][days[n]["date"]]
        row[1], row[7] = "1,3", "OFF"
    previous[1] = "1,3"
    for d in days[15:]:
        d["leader_ids"] = [4, 7, 10]  # The first shift loses its leader.
    days[-1]["staffing"][0] = {"minimum": 4, "exact": 4, "leaders": 1}
    following = {
        i: "1" if i == 10 else "OFF" if i <= 3 else code for i, code in previous.items()
    }
    monkeypatch.setattr(
        checker,
        "adjacent",
        lambda *args: previous if args[-2] == "2026-12-31" else following,
    )

    def evaluate():
        return checker.check(
            None, None, None, view["schedule"], "official", days=days, rules=RuleSet()
        )

    checks = view["checks"] = evaluate()
    issues = {(i["day"], i["rule"]) for i in checks["issues"]}
    assert ("2027-01-15", "leader") not in issues
    for day in ("2027-01-04", "2027-01-05"):
        assert checks["counts"][day] == [3, 3, 3]
        assert not any(d == day for d, _ in issues)
    assert {
        ("2027-01-16", "leader"),
        ("2027-01-31", "staffing"),
        ("2027-02-01", "overlap"),
    } <= issues
    content = export_month(view, previous=previous)
    sheet = load_workbook(BytesIO(content)).active
    assert sheet["B20"].value == "Gối ca 2027-02-01"
    assert "$E$2:" in sheet["Q15"].value and "$H$2:" in sheet["R15"].value
    assert "AG$3:AG$14" in sheet["AG20"].value
    # Change a final-day shift in Excel without regenerating its formulas.
    view["schedule"]["2027-01-31"][10] = "1"
    after = evaluate()
    assert not any(
        x["day"] == "2027-02-01" or x["day"] == "2027-01-31" for x in after["issues"]
    )
    if not os.getenv("AUTOSHIFT_TEST_EXCEL"):
        return
    path = tmp_path / "consistency.xlsx"
    path.write_bytes(content)
    subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-Command",
            r"""
$ErrorActionPreference = 'Stop'
$excel = New-Object -ComObject Excel.Application
try {
    $excel.DisplayAlerts = $false
    $book = $excel.Workbooks.Open($env:CHECK_BOOK,0,$false)
    $excel.CalculateFull()
    $book.SaveCopyAs($env:BEFORE_BOOK)
    $book.Worksheets.Item(1).Range('AG12').Value2 = 1.0
    $excel.CalculateFull()
    $book.Save()
} finally {
    if ($book) { $book.Close($false) }
    $excel.Quit()
}
""",
        ],
        env={
            **os.environ,
            "CHECK_BOOK": str(path),
            "BEFORE_BOOK": str(tmp_path / "before.xlsx"),
        },
        check=True,
        timeout=60,
    )
    for name, result in [("before.xlsx", checks), (path.name, after)]:
        sheet = load_workbook(tmp_path / name, data_only=True).active
        errors = {(x["day"], x["rule"]) for x in result["issues"]}
        for column, day in enumerate(days, 3):
            d = day["date"]
            for row, rule in [(15, "leader"), (16, "overlap")]:
                assert sheet.cell(row, column).value == (
                    "Thiếu" if (d, rule) in errors else "OK"
                ), (name, d, rule)
            assert [sheet.cell(r, column).value for r in range(17, 20)] == result[
                "counts"
            ][d]
        assert sheet["AG20"].value == (
            "Thiếu" if ("2027-02-01", "overlap") in errors else "OK"
        )
