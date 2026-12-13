"""Only staffing, leaders and previous-day overlap. No scheduling solver imports."""

from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from ..service import Conflict
from ..store import Store, decode
from . import deltas

Mode = Literal["block", "warn", "off"]
Channel = Literal["official", "proposed"]


class RuleSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    staffing: Mode = "block"
    leader: Mode = "block"
    overlap: Mode = "block"
    leaders: StrictInt | None = Field(default=None, ge=0, le=100)
    partners: StrictInt = Field(default=1, ge=1, le=100)
    headcount: StrictInt | None = Field(default=None, ge=1, le=100)


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    official: RuleSet = Field(default_factory=RuleSet)
    proposed: RuleSet = Field(default_factory=RuleSet)
    confirm_swaps: bool = False
    revision: int = 0


def policy(conn):
    result = conn.execute(
        "SELECT value FROM web_meta WHERE key='operating_policy'"
    ).fetchone()
    return Policy.model_validate(decode(result[0])) if result else Policy()


def requirements(ctx, day, rules):
    return [
        dict(
            minimum=q["min_staff"],
            exact=rules.headcount or q["exact_staff"],
            leaders=rules.leaders if rules.leaders is not None else q["min_leaders"],
        )
        for q in (ctx.demands[day][i] for i in (1, 2, 3))
    ]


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


def check(store, conn, ctx, roster, channel):
    rules = getattr(policy(conn), channel)
    days = sorted(roster)
    if not days:
        raise Conflict("Chưa có lịch để kiểm tra.")
    previous = adjacent(store, conn, ctx, shift_day(days[0], -1), channel)
    first_previous = previous or {}
    diagnostics = []
    counts = {}

    def issue(day, shift, rule, reason, missing=False):
        mode = getattr(rules, rule)
        if mode != "off":
            diagnostics.append(
                dict(
                    day=day,
                    shift=shift,
                    rule=rule,
                    level="warn" if missing else mode,
                    message=reason,
                )
            )

    def overlap(day, row, prior):
        if prior is None:
            issue(
                day, 0, "overlap", "Chưa có lịch ngày trước để kiểm tra gối ca.", True
            )
            return
        for shift in (1, 2, 3):
            n = sum(
                code == str(shift) and prior.get(i) in ("1", "2", "3")
                for i, code in row.items()
            )
            if n < rules.partners:
                issue(day, shift, "overlap", f"Gối ca {n}/{rules.partners} người.")

    for day in days:
        row = roster[day]
        counts[day] = []
        for shift, q in enumerate(requirements(ctx, day, rules), 1):
            ids = [i for i, c in row.items() if c == str(shift)]
            n = len(ids)
            counts[day].append(n)
            required = q["exact"]
            if required is not None and n != required:
                issue(day, shift, "staffing", f"Có {n} người, cần đúng {required}.")
            elif required is None and n < q["minimum"]:
                issue(
                    day, shift, "staffing", f"Có {n} người, tối thiểu {q['minimum']}."
                )
            leaders = sum(bool(ctx.staff[day].get(i, {}).get("leader")) for i in ids)
            if leaders < q["leaders"]:
                issue(
                    day, shift, "leader", f"Phụ trách {leaders}/{q['leaders']} người."
                )
        overlap(day, row, previous)
        previous = row
    following = shift_day(days[-1], 1)
    next_row = adjacent(store, conn, ctx, following, channel)
    if next_row:
        overlap(following, next_row, previous)
    return dict(
        issues=diagnostics,
        counts=counts,
        rules=rules.model_dump(),
        previous=first_previous,
    )


def enforce(result, accept):
    errors = [x for x in result["issues"] if x["level"] == "block"]
    items = errors or result["issues"]
    if errors or (items and not accept):
        prefix = "Không thể lưu. " if errors else "Cần xác nhận cảnh báo. "
        raise ValueError(
            prefix
            + " · ".join(
                f"{x['day']} ca {x['shift']} {x['message']}" for x in items[:4]
            )
        )
