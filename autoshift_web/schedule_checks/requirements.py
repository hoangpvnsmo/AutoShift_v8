"""Day-level requirements shared by plans, live rosters and workbooks."""

from datetime import date, timedelta

from ..operations import deltas
from ..store import Store
from .policy import RuleSet


def day_inputs(ctx, day, rules=None):
    rules = rules or RuleSet()
    return {
        "date": day,
        "day": int(day[-2:]),
        "weekday": date.fromisoformat(day).weekday(),
        "holiday": ctx.holidays.get(day),
        "leader_ids": [
            pid for pid, person in ctx.staff[day].items() if person.get("leader")
        ],
        "staffing": [
            {
                "minimum": q["min_staff"],
                "exact": rules.headcount or q["exact_staff"],
                "leaders": rules.leaders
                if rules.leaders is not None
                else q["min_leaders"],
            }
            for q in (ctx.demands[day][i] for i in (1, 2, 3))
        ],
    }


def adjacent(store, conn, ctx, day, channel):
    month = day[:7]
    row = Store.one(conn, "SELECT * FROM operation_months WHERE month=?", (month,))
    if row and (row["current"] or (channel == "proposed" and row["proposal"])):
        active = "official" if row["current"] else "proposed"
        return deltas.load(store, conn, row, active)[1].get(day)
    # At the first boundary of a loaded year an explicit history row can
    # substitute for an older month not managed by the web app.
    if (
        day < ctx.start
        and not conn.execute(
            "SELECT 1 FROM years WHERE year=?", (int(day[:4]),)
        ).fetchone()
    ):
        return ctx.boundary.get(day) or None
    return None


def shift_day(day, delta):
    return (date.fromisoformat(day) + timedelta(days=delta)).isoformat()
