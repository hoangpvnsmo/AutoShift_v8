"""Read-only annual allocation and published duty reports."""

from datetime import date, timedelta
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from .operations import deltas

LABELS = {"CT": "CT", "DT": "ĐT"}
GROUPS = {"SHIFT": "Đi ca toàn phần", "ADMIN": "Đi ca bán phần"}
METRICS = {
    "ct_runs": "CT (đợt)",
    "ct_days": "CT (ngày)",
    "dt_runs": "ĐT (đợt)",
    "dt_days": "ĐT (ngày)",
    "total": "CT + ĐT (ngày)",
}


def official_rows(roster, ctx, notes, employee, group):
    """Group only consecutive days in the selected published scope."""
    totals, last, details = {}, {}, []
    for day, row in sorted(roster.items()):
        yesterday = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
        for pid, code in sorted(row.items()):
            if employee is not None and pid != employee:
                continue
            role = ctx.staff.get(day, {}).get(pid, {}).get("role")
            if group and group != role:
                continue
            if pid not in totals:
                totals[pid] = {
                    "employee_id": pid,
                    "name": ctx.employees.get(pid, str(pid)),
                    **dict.fromkeys(METRICS, 0),
                }
            if code not in LABELS:
                continue
            stat = totals[pid]
            note = notes.get(f"{day}:{pid}", "")
            prev = last.get(pid)
            if (
                prev
                and prev["end"] == yesterday
                and prev["code"] == code
                and prev["note"] == note
            ):
                prev["end"] = day
                prev["days"] += 1
            else:
                last[pid] = {
                    "employee_id": pid,
                    "name": stat["name"],
                    "code": code,
                    "start": day,
                    "end": day,
                    "days": 1,
                    "note": note,
                }
                details.append(last[pid])
                stat[code.lower() + "_runs"] += 1
            stat[code.lower() + "_days"] += 1
            stat["total"] += 1
    return list(totals.values()), details


def build_report(service, year, month=None, employee=None, group=None, code=None):
    store = service.store
    period = f"{year}-{month:02d}" if month else str(year)
    with store.connection() as conn:
        ctx = service.display_context(conn, year)
        _, _, plan = store.compose(conn, year)
        annual = service.annual_totals(ctx, plan) if plan else []
        published = store.all(
            conn,
            """SELECT month, current, official_changes_json
            FROM operation_months WHERE current IS NOT NULL AND month LIKE ? ORDER BY month""",
            (f"{year}-%",),
        )
        roster, notes = {}, {}
        for entry in published:
            if entry["month"].startswith(period):
                _, live = deltas.load(store, conn, entry, "official")
                roster.update(live)
                notes.update(
                    deltas.cell_notes(
                        conn, entry["month"], live, deltas.overrides(entry, "official")
                    )
                )
    summary, details = official_rows(roster, ctx, notes, employee, group)
    return {
        "year": year,
        "period": period,
        "group": GROUPS.get(group),
        "code": LABELS.get(code),
        "months": [entry["month"] for entry in published],
        "people": [
            {"id": pid, "name": name} for pid, name in sorted(ctx.employees.items())
        ],
        "annual": [
            r for r in annual if employee is None or r["employee_id"] == employee
        ],
        "metrics": METRICS,
        "summary": summary,
        "totals": {k: sum(r[k] for r in summary) for k in METRICS},
        "details": [r for r in details if not code or r["code"] == code],
    }


def _annual_row(r):
    quota = r["standard_work"] if r["quota_complete"] else None
    return [
        r["name"],
        r["basic_work"],
        *[r["counts"].get(k, 0) for k in ("1", "2", "3")],
        r["holiday_work"],
        *[r["counts"].get(k, 0) for k in ("CT", "DT", "BKD")],
        r["shift_ot_minutes"],
        r["task_ot_minutes"],
        round(r["q"], 3),
        quota,
        round(r["q"] - quota, 3) if quota is not None else None,
        r["past_work"],
        r["future_work"],
    ]


def export_report(report):
    book = Workbook()
    book.remove(book.active)

    def sheet(title, source, headers, rows):
        ws = book.create_sheet(title)
        ws.append([source])
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
        ws.append(headers)
        for index, row in enumerate(rows, start=3):
            ws.append(row)
            # User-supplied names and notes must remain text in Excel.
            for col, value in enumerate(row, start=1):
                if isinstance(value, str):
                    ws.cell(index, col).data_type = "s"
        ws.freeze_panes = "B3"
        ws.auto_filter.ref = f"A2:{get_column_letter(len(headers))}{ws.max_row}"
        for cell in ws[2]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="0B4EA2")
            ws.column_dimensions[cell.column_letter].width = (
                48
                if cell.value == "Nội dung"
                else 29
                if cell.column == 1
                else max(14, len(cell.value) + 5)
            )
        return ws

    sheet(
        "Tổng hợp công",
        f"{report['year']} · Repair đã chốt và kế hoạch năm",
        [
            "Điều độ viên",
            "Công cơ bản",
            "Đêm",
            "Ngày",
            "Chiều",
            "Công lễ",
            "CT",
            "ĐT",
            "BKĐ",
            "OT ca (phút)",
            "OT ngoài giờ (phút)",
            "Tổng công Q",
            "Công chuẩn",
            "Lệch chuẩn",
            "Lịch đã qua",
            "Dự kiến còn lại",
        ],
        map(_annual_row, report["annual"]),
    )
    scope = " · ".join(
        filter(None, ["Lịch chính thức", report["period"], report["group"]])
    )
    summary = sheet(
        "Tổng hợp CT ĐT",
        scope,
        ["Điều độ viên", *METRICS.values()],
        ([r["name"], *[r[k] for k in METRICS]] for r in report["summary"]),
    )
    if report["summary"]:
        summary.append(["Tổng", *report["totals"].values()])
    sheet(
        "Chi tiết",
        " · ".join(filter(None, [scope, report["code"]])),
        ["Điều độ viên", "Loại", "Từ ngày", "Đến ngày", "Số ngày", "Nội dung"],
        (
            [
                r["name"],
                LABELS[r["code"]],
                date.fromisoformat(r["start"]),
                date.fromisoformat(r["end"]),
                r["days"],
                r["note"] or "Chưa cập nhật",
            ]
            for r in report["details"]
        ),
    )
    output = BytesIO()
    book.save(output)
    return output.getvalue()
