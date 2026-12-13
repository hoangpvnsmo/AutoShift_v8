"""Operational checks only. No solver constraints."""

from ..operations.codes import DUTIES
from ..service import Conflict
from .policy import CHECK_ROWS, CHECK_RULES, policy
from .requirements import adjacent, day_inputs, shift_day


def check_staffing(n, q):
    exact = q["exact"]
    if exact is not None and n != exact:
        return f"Có {n} người, cần đúng {exact}."
    if exact is None and n < q["minimum"]:
        return f"Có {n} người, tối thiểu {q['minimum']}."


def check_leader(ids, leaders, required):
    n = len(ids.intersection(leaders))
    if n < required:
        return f"Phụ trách {n}/{required} người."


def check_overlap(ids, prior, partners):
    n = sum(prior.get(i) in DUTIES for i in ids)
    if n < partners:
        return f"Gối ca {n}/{partners} người."


def check(store, conn, ctx, roster, channel, *, days=None, rules=None):
    rules = rules or getattr(policy(conn), channel)
    if not roster:
        raise Conflict("Chưa có lịch để kiểm tra.")
    if days is None:
        days = [day_inputs(ctx, d, rules) for d in sorted(roster)]
    previous = adjacent(store, conn, ctx, shift_day(days[0]["date"], -1), channel)
    following = shift_day(days[-1]["date"], 1)
    next_row = adjacent(store, conn, ctx, following, channel)
    diagnostics, counts = [], {}

    def issue(day, shift, rule, reason):
        mode = getattr(rules, rule)
        if reason and mode != "off":
            diagnostics.append(
                {
                    "day": day,
                    "shift": shift,
                    "rule": rule,
                    "level": "warn" if not shift else mode,
                    "message": reason,
                }
            )

    prior = previous
    for day in days:
        d = day["date"]
        row = roster[d]
        counts[d] = []
        if prior is None:
            issue(d, 0, "overlap", "Chưa có lịch ngày trước để kiểm tra gối ca.")
        for shift, q in enumerate(day["staffing"], 1):
            ids = {i for i, c in row.items() if str(shift) in DUTIES.get(c, ())}
            counts[d].append(len(ids))
            messages = {
                "staffing": check_staffing(len(ids), q),
                "leader": check_leader(ids, day["leader_ids"], q["leaders"]),
                "overlap": check_overlap(ids, prior, rules.partners)
                if prior is not None
                else None,
            }
            for key in CHECK_RULES:
                issue(d, shift, key, messages[key])
        prior = row
    if next_row:
        for shift in (1, 2, 3):
            ids = {i for i, c in next_row.items() if str(shift) in DUTIES.get(c, ())}
            issue(
                following, shift, "overlap", check_overlap(ids, prior, rules.partners)
            )
    return {
        "issues": diagnostics,
        "counts": counts,
        "rules": rules.model_dump(),
        "previous": previous or {},
        "rows": CHECK_ROWS,
        "following": next_row or {},
    }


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
