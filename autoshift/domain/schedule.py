"""Small shared schedule helpers; no solver policy or legacy workflow."""

from datetime import date

SPECIAL = {"CT", "DT", "BKD"}


def ordinary(ctx, d, i):
    if ctx.staff[d][i]["role"] == "SHIFT":
        return "OFF"
    return (
        "T"
        if date.fromisoformat(d).weekday() < 5
        and (d not in ctx.holidays or ctx.months[d[:7]]["rules"]["admin_holiday_work"])
        else "OFF"
    )


def fixed_cells(ctx, reference):
    out = {
        (d, i): c for d, r in reference.items() for i, c in r.items() if c in SPECIAL
    }
    for r in ctx.requests:
        if r["kind"] in ("FIXED", "LOCK") and r["status"] in ("APPROVED", "APPLIED"):
            out[r["day"], r["employee_id"]] = r["code"]
    return out


def changed_cells(before, after):
    """Adding or removing an inactive row is not an edit on OFF days."""
    for day in sorted(before.keys() | after.keys()):
        old, new = before.get(day, {}), after.get(day, {})
        for i in sorted(old.keys() | new.keys()):
            if old.get(i, "OFF") != new.get(i, "OFF"):
                yield day, i


def changes(ctx, before, after):
    months = {m: 0 for m in ctx.months}
    people = set()
    for day, employee in changed_cells(before, after):
        months[day[:7]] += 1
        people.add(employee)
    return {
        "EDIT_COUNT": sum(months.values()),
        "affected_people": len(people),
        "monthly": months,
        "affected_ids": sorted(people),
    }
