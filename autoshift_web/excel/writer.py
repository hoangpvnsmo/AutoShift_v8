"""Excel export of exactly the selected month, generated on the backend."""

from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.workbook.properties import CalcProperties

from ..schedule_checks.excel import write_schedule_checks
from .styles import style_schedule


def export_month(view, *, previous=None):
    book = Workbook()
    book.calculation = CalcProperties(
        calcMode="autoNoTable",
        fullCalcOnLoad=True,
        forceFullCalc=True,
        iterate=True,
        iterateCount=100,
        iterateDelta=0.001,
    )
    sheet = book.active
    sheet.title = view["month"]
    last = len(view["days"]) + 7
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last)
    sheet.cell(1, 1, f"AutoShift · {view['month']} · {view['kind']} · {view['status']}")
    sheet.cell(1, 1).font = Font(size=14, color="17394B")
    sheet.row_dimensions[1].height = 24
    headers = (
        ["ID", "Điều độ viên"]
        + [
            f"{d['day']}\n{['T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN'][d['weekday']]}"
            for d in view["days"]
        ]
        + ["Công", "Đêm", "Ngày", "Chiều", "Lễ"]
    )
    sheet.append(headers)
    stats = {r["employee_id"]: r for r in view["statistics"]}
    people = sorted(view["employees"], key=lambda p: (p["role"] != "SHIFT", p["id"]))
    for person in people:
        codes = (
            view["schedule"].get(d["date"], {}).get(person["id"], "")
            for d in view["days"]
        )
        # Real numeric shifts avoid Excel's "number stored as text" triangles.
        # OFF is blank only in this export; the source roster remains unchanged.
        row = [person["id"], person["name"]] + [
            None if code == "OFF" else int(code) if code in ("1", "2", "3") else code
            for code in codes
        ]
        stat = stats.get(person["id"], {})
        counts = stat.get("counts", {})
        row += [
            stat.get("basic_work"),
            counts.get("1"),
            counts.get("2"),
            counts.get("3"),
            stat.get("holiday_work"),
        ]
        sheet.append(row)
        sheet.cell(sheet.max_row, 2).data_type = "s"
    style_schedule(sheet, view, people)
    if people and view["days"]:
        write_schedule_checks(sheet, view, people, previous or {})
    if view["kind"] == "proposed":
        reg = book.create_sheet("Tổng hợp đăng ký")
        reg.append(
            ["ID", "Nhân viên", "Ngày", "Loại", "Nội dung", "Người đăng ký", "Cập nhật"]
        )
        names = {p["id"]: p["name"] for p in people}
        for item in view["registrations"]:
            code = item["code"]
            reg.append(
                [
                    item["employee_id"],
                    names.get(item["employee_id"], ""),
                    item["day"],
                    {"DT": "ĐT", "BKD": "BKĐ"}.get(code, code),
                    item.get("note", ""),
                    item["updated_by"],
                    item.get("updated_at", ""),
                ]
            )
            for cell in reg[reg.max_row][1:]:
                cell.data_type = "s"
                cell.alignment = Alignment(wrap_text=True, vertical="top")
            reg.row_dimensions[reg.max_row].height = 42
        for cell, width in zip(reg[1], (9, 26, 16, 10, 55, 22, 31)):
            reg.column_dimensions[cell.column_letter].width = width
            cell.fill = PatternFill("solid", fgColor="17394B")
            cell.font = Font(bold=True, color="FFFFFF")
        reg.freeze_panes = "A2"
        reg.auto_filter.ref = reg.dimensions
    output = BytesIO()
    book.save(output)
    return output.getvalue()
