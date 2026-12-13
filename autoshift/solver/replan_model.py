"""Build only requested objective families. Hard OT and edit limits live in the core."""

from autoshift.domain.overtime import WORKDAY_MINUTES as DAY
from autoshift.metrics.credit import WORK
from autoshift.rules.definitions import active_staff

from .admin_objectives import admin_expressions, density_expressions
from .excess import compile_excess
from .holiday import holiday_expressions
from .objective_registry import extend_objectives
from .participation_fairness import compile_fairness


def compile_replan(model, x, local, p, s, gate_vars, gate, baseline, order):
    goals = set(order)
    expr = {}
    if "EDIT_COUNT" in goals:
        expr.update(
            density_expressions(model, x, s.edit_ref, local.days, s.window_days)
        )
    if "ANNOUNCED_KEEP" in goals:
        expr["ANNOUNCED_KEEP"] = sum(
            1 - x.get((d, i, c), 0)
            for d in s.announced
            for i, c in s.edit_ref[d].items()
        )
    if "ADMIN_FAIR" in goals:
        expr.update(
            admin_expressions(
                model,
                x,
                local,
                history={d: r for d, r in s.reference.items() if d < s.cut},
                full_ctx=s.ctx,
                profile=s.profile,
            )
        )
    if "ADMIN_USE" in goals:
        expr["ADMIN_USE"] = gate_vars["admin"]
    if goals & {
        "WORK_YEAR",
        "WORK_MONTH",
        "NIGHT_YEAR",
        "NIGHT_MONTH",
        "MIX_YEAR",
        "MIX_MONTH",
    }:
        expr.update(
            compile_fairness(
                model,
                x,
                s.ctx,
                s.ctx,
                s.reference,
                s.cut,
                s.tasks,
                s.rows,
                s.scale,
                s.band,
                s.month_spec,
                s.policy,
                include_mix=bool(goals & {"MIX_YEAR", "MIX_MONTH"}),
            )
        )
    if "EXCESS" in goals:
        monthly = {}
        for m in local.months:
            days = [d for d in local.days if d[:7] == m]
            for i, person in active_staff(local.staff[days[0]]).items():
                if person["role"] != "SHIFT":
                    continue
                work = sum(x.get((d, i, c), 0) for d in days for c in WORK["SHIFT"])
                monthly[m, i] = (
                    DAY * work + s.plans.get(m, {}).get(i, 0),
                    DAY * local.standard_work[m][i],
                    10**13,
                )
        annual = {
            i: (q, gate["people"][i]["standard_minutes"], 10**13)
            for i, q in gate_vars["annual"].items()
        }
        expr.update(compile_excess(model, annual, monthly))
    if goals & {"HOLIDAY_KEEP", "HOLIDAY_FAIR"}:
        expr.update(holiday_expressions(model, x, s.ctx, {**s.reference, **s.edit_ref}))
    extra, scales = extend_objectives(model, x, local, p, order, expr)
    return expr, extra, scales
