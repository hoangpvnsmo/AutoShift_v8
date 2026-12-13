"""Find a feasible starting point after a change in the number of occupied slots."""

from fractions import Fraction
from math import ceil, floor
from time import monotonic

from ortools.sat.python import cp_model

from autoshift.metrics.credit import WORK
from autoshift.rules import validate
from autoshift.solver.constraints import build_model
from autoshift.solver.holiday import holiday_expressions
from autoshift.workflows.scope import month_context


def _try_shares(model, x, part, goals, completed, first, shares):
    """Trial constraints on a disposable month only. Main ORDER still ranks the result."""
    month = part.start[:7]
    if "HOLIDAY_FAIR" in goals:
        model.Add(holiday_expressions(model, x, part)["HOLIDAY_FAIR"] == 0)
    pools = {
        d: [i for i, person in part.staff[d].items() if person["role"] == "SHIFT"]
        for d in part.days
    }
    has_relief = any(
        person["role"] == "ADMIN"
        and (person.get("admin_support") or person.get("admin_holiday_support"))
        for staff in part.staff.values()
        for person in staff.values()
    )
    for i in sorted(set().union(*pools.values())):
        if set(goals) & {"EXCESS", "WORK_MONTH", "WORK_YEAR"}:
            basic = sum(
                x.get((d, i, c), 0) for d in part.days for c in sorted(WORK["SHIFT"])
            )
            if has_relief:
                model.Add(basic == part.standard_work[month][i])
            else:
                # All required slots must be shared by SHIFT. A standard-work
                # equality can be impossible even when the roster is feasible.
                target = sum(
                    (
                        Fraction(
                            sum(q["min_staff"] for q in part.demands[d].values()),
                            len(pools[d]),
                        )
                        for d in part.days
                        if i in pools[d]
                    ),
                    Fraction(0),
                )
                model.AddLinearConstraint(basic, floor(target), ceil(target))
                key = ("work", i)
                shares[key] = shares.get(key, 0) + target
                past = sum(
                    row.get(i) in WORK["SHIFT"]
                    for d, row in completed.items()
                    if d >= first
                )
                model.AddLinearConstraint(
                    basic + past, floor(shares[key]), ceil(shares[key])
                )
        if set(goals) & {"NIGHT_MONTH", "NIGHT_YEAR"}:
            nights = sum(x.get((d, i, "1"), 0) for d in part.days)
            target = sum(
                (
                    Fraction(part.demands[d][1]["min_staff"], len(pools[d]))
                    for d in part.days
                    if i in pools[d]
                ),
                Fraction(0),
            )
            if "NIGHT_MONTH" in goals:
                model.AddLinearConstraint(nights, floor(target), ceil(target))
            if "NIGHT_YEAR" in goals:
                shares[i] = shares.get(i, 0) + target
                past = sum(
                    row.get(i) == "1" for d, row in completed.items() if d >= first
                )
                model.AddLinearConstraint(
                    nights + past, floor(shares[i]), ceil(shares[i])
                )


def staffing_seed(ctx, reference, first, locks, seconds, log, *, goals=(), workers=1):
    """Carry each solved month into the next. Fall back to the full model on failure.

    No month is pinned in the main search. A failed slice does not prove the
    horizon infeasible because a different preceding month can change its edge.
    """
    deadline = monotonic() + seconds
    completed = {d: row for d, row in reference.items() if d < first}
    months = sorted(m for m in ctx.months if m >= first[:7])
    shares = {}
    for month in months:
        part = month_context(ctx, month, completed)
        fixed = {key: c for key, c in locks.items() if key[0][:7] == month}
        model, assignments, _ = build_model(part, fixed)
        if goals:
            _try_shares(model, assignments, part, goals, completed, first, shares)
        solver = cp_model.CpSolver()
        p = solver.parameters
        p.num_search_workers = workers
        p.cp_model_presolve = False
        p.cp_model_probing_level = 0
        p.linearization_level = 1 if goals else 0
        p.symmetry_level = 0
        p.stop_after_first_solution = True
        for attempt in range(1, 13):
            remaining = deadline - monotonic()
            if remaining <= 0:
                return None
            p.random_seed = attempt
            p.max_time_in_seconds = min(1.5, remaining)
            status = solver.Solve(model)
            if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                break
            if status != cp_model.UNKNOWN:
                return None
        else:
            return None
        log(
            dict(
                phase="STAFFING_TRIAL" if goals else "STAFFING_SEED",
                month=month,
                attempts=attempt,
            )
        )
        for (day, employee, code), var in assignments.items():
            if solver.Value(var):
                completed.setdefault(day, {})[employee] = code
    if validate(ctx, completed, locked_cells=locks).valid:
        return completed
    return None
