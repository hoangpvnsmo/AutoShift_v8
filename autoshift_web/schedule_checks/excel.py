"""Native Excel 2016 formulas for offline edits of a monthly roster."""

from openpyxl.utils import get_column_letter as col

from ..excel.styles import style_checks
from ..operations.codes import DOUBLE, DUTIES
from .policy import CHECK_ROWS, RuleSet
from .requirements import shift_day


def duty_mask(cells, shift=None):
    """Excel 2016 array for SUMPRODUCT. Each matching employee contributes once."""
    terms = []
    for code, parts in DUTIES.items():
        if shift is not None and str(shift) not in parts:
            continue
        if code == DOUBLE:
            # Excel may paste 1,3 as the number 1.3 in a decimal-comma locale.
            terms.extend(
                [f'(SUBSTITUTE({cells}&""," ","")="{code}")', f"({cells}=1.3)"]
            )
        else:
            terms.append(f'({cells}&""="{code}")')
    # Excel compares a logical FALSE as greater than a number, so coerce
    # a single comparison directly instead of comparing that boolean to 0.
    if len(terms) == 1:
        return "--" + terms[0]
    return f"--(({'+'.join(terms)})>0)"


def write_leader_check(current, leaders, staffing):
    tests = [
        f"SUMPRODUCT({duty_mask(current, shift)},{leaders})<{q['leaders']}"
        for shift, q in enumerate(staffing, 1)
    ]
    return f'=IF(OR({",".join(tests)}),"Thiếu","OK")'


def write_overlap_check(current, prior, partners, missing=False):
    worked = duty_mask(prior)
    tests = [
        f"SUMPRODUCT({duty_mask(current, shift)},{worked})<{partners}"
        for shift in (1, 2, 3)
    ]
    label = f'IF(COUNTIF({prior},0)>0,"Chưa có lịch","Thiếu")' if missing else '"Thiếu"'
    return f'=IF(OR({",".join(tests)}),{label},"OK")'


def write_staffing_check(current, shift, q, address, thresholds, enabled):
    if enabled:
        thresholds.setdefault((q["minimum"], q["exact"]), []).append(address)
    return f"=SUMPRODUCT({duty_mask(current, shift)})"


def write_schedule_checks(sheet, view, people, previous):
    days = view["days"]
    checks = view.get("checks", {})
    if any(not day.get("staffing") or "leader_ids" not in day for day in days):
        raise ValueError(
            "Thiếu định biên hoặc danh sách phụ trách theo ngày để xuất lịch."
        )
    rules = RuleSet(**checks.get("rules", {}))
    meta = sheet.parent.create_sheet("Quy tắc Excel")
    meta.sheet_state = "hidden"
    meta.append(["ID", "Điều độ viên"])
    ids = [p["id"] for p in people]
    end = len(ids) + 1
    for p in people:
        meta.append([p["id"], p["name"]])
        meta.cell(meta.max_row, 2).data_type = "s"

    def lookup(title, values, source, target):
        # Resolve by employee ID even after sorting rows in the visible sheet.
        meta.cell(1, source, title)
        meta.cell(1, target, title + " theo hàng lịch")
        for r, pid in enumerate(ids, 2):
            meta.cell(r, source, values[pid])
            meta.cell(
                r,
                target,
                f"=VLOOKUP('{sheet.title}'!$A{r + 1},$A$2:${col(source)}${end},{source},FALSE)",
            )
        return f"'Quy tắc Excel'!${col(target)}$2:${col(target)}${end}"

    def extra(title, values):
        return lookup(title, values, meta.max_column + 1, meta.max_column + 2)

    first = frozenset(days[0]["leader_ids"])
    leader_ranges = {
        first: lookup("ĐĐV phụ trách", {i: int(i in first) for i in ids}, 3, 5)
    }
    prior = lookup(
        "Ca ngày trước tháng (0 = chưa có lịch)",
        {i: previous.get(i, "OFF" if previous else 0) for i in ids},
        4,
        6,
    )
    start = sheet.max_row + 1
    statuses, counts, thresholds = [], [], {}
    for spec in CHECK_ROWS:
        sheet.append([None, spec["excel"]])
        (counts if spec["shift"] else statuses).append(sheet.max_row)
    for index, day in enumerate(days):
        flags = frozenset(day["leader_ids"])
        if flags not in leader_ranges:
            leader_ranges[flags] = extra(
                "Phụ trách từ " + day["date"], {i: int(i in flags) for i in ids}
            )
        letter = col(index + 3)
        current = f"{letter}$3:{letter}${end + 1}"
        staffing = day["staffing"]
        formulas = {
            "leader": write_leader_check(current, leader_ranges[flags], staffing),
            "overlap": write_overlap_check(
                current, prior, rules.partners, index == 0 and not previous
            ),
        }
        for r, spec in enumerate(CHECK_ROWS, start):
            shift, key = spec["shift"], spec["rule"]
            enabled = getattr(rules, key) != "off"
            cell = sheet.cell(r, index + 3)
            if shift:
                cell.value = write_staffing_check(
                    current,
                    shift,
                    staffing[shift - 1],
                    cell.coordinate,
                    thresholds,
                    enabled,
                )
            else:
                cell.value = formulas[key] if enabled else "Tắt"
        prior = current

    # The next day is read-only, but editing the final shift can break its overlap.
    following = checks.get("following")
    if following and rules.overlap != "off":
        date = shift_day(days[-1]["date"], 1)
        nxt = extra(date, {i: following.get(i, "OFF") for i in ids})
        sheet.append([None, "Gối ca " + date])
        statuses.append(sheet.max_row)
        sheet.cell(
            sheet.max_row,
            len(days) + 2,
            write_overlap_check(nxt, prior, rules.partners),
        )
    style_checks(sheet, start, col(len(days) + 2), statuses, counts, thresholds)
    if rules.overlap != "off" and not previous:
        row = next(r for r, s in enumerate(CHECK_ROWS, start) if s["rule"] == "overlap")
        sheet.row_dimensions[row].height = 34
