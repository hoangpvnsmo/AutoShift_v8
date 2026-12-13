"""Feasibility and lexicographic minimization. Strict mode remains default.
Optional bounded stages protect incumbents even without an optimality proof.
"""

from dataclasses import dataclass, field
from time import monotonic

from autoshift.rules import validate
from autoshift.rules.seed_validator import check_seed

from .budget import TimeBudget
from .constraints import build_model
from .solver_config import SolveConfig


@dataclass
class SolveResult:
    status: str
    schedule: dict | None = None
    stages: list = field(default_factory=list)
    message: str = ""
    validation: dict | None = None


def solve(
    ctx,
    *,
    objectives=(),
    locked_cells=None,
    require_future=False,
    time_limit=30.0,
    workers=1,
    initial_schedule=None,
    stage_time_limit=None,
    continue_on_feasible=False,
    on_stage=None,
    planning_targets=None,
):
    """Convenience entry point using the same 8.6 catalogue and live projection.

    Workflow adapters add history, annual OT gates and operational input checks.
    This function never freezes a resource-stage roster or invents OT inputs.
    """
    if (
        not isinstance(time_limit, (int, float))
        or not 0 < time_limit < float("inf")
        or type(workers) is not int
        or workers < 1
    ):
        raise ValueError("Positive finite time_limit and workers required")
    if stage_time_limit is not None and not 0 < stage_time_limit < float("inf"):
        raise ValueError("Positive finite stage_time_limit required")
    from .projection import compile_projection

    started = monotonic()
    model, x, p = build_model(ctx, locked_cells, require_future)
    bundle = compile_projection(
        model,
        x,
        ctx,
        p,
        order=tuple(objectives),
        reference=ctx.reference or None,
        planning_targets=planning_targets,
    )
    if (
        initial_schedule is not None
        and not validate(
            ctx,
            initial_schedule,
            locked_cells=locked_cells,
            require_future=require_future,
        ).valid
    ):
        raise ValueError("Initial schedule failed independent validation")
    if initial_schedule is not None:
        check_seed(ctx, initial_schedule, x)
    return solve_prepared(
        ctx,
        model,
        x,
        bundle["expressions"],
        bundle["names"],
        scales=bundle["scales"],
        locked_cells=locked_cells,
        require_future=require_future,
        initial_schedule=initial_schedule,
        time_limit=time_limit,
        workers=workers,
        stage_time_limit=stage_time_limit,
        continue_on_feasible=continue_on_feasible,
        on_stage=on_stage,
        started=started,
        candidate_check=bundle["check"],
        verify_seed=initial_schedule is not None,
        tighten=True,
        hint_all_variables=True,
    )


def _supply_hint(model, x, roster, values):
    model.ClearHints()
    if values is not None:
        for j, value in enumerate(values):
            model.AddHint(model.GetIntVarFromProtoIndex(j), value)
    elif roster is not None:
        for (d, i, c), var in x.items():
            model.AddHint(var, int(roster.get(d, {}).get(i) == c))


def solve_prepared(
    ctx, model, x, exprs, names, *, config: SolveConfig | None = None, **kwargs
):
    """Solve a feasibility stage then ordered tiers, preserving checked incumbents."""
    from ortools.sat.python import cp_model

    if config is not None and kwargs:
        raise ValueError("Pass either config or keyword settings")
    cfg = config or SolveConfig(**kwargs)
    budget = TimeBudget(
        cfg.time_limit, cfg.started if cfg.started is not None else monotonic()
    )
    lower_bounds = cfg.lower_bounds or {}
    scales = cfg.scales
    on_stage = cfg.on_stage
    allowances = dict(cfg.objective_allowances or {})
    if (
        set(names) - set(scales)
        or set(names) - set(exprs)
        or len(names) != len(set(names))
    ):
        raise ValueError("Each objective must have a unique name, expression and scale")
    stages = []
    initial_values = {}
    best = None
    all_optimal = True
    proven = []
    values = {}
    full_hint = None
    if any(
        n not in names or type(v) is not int or v < 0 for n, v in allowances.items()
    ):
        raise ValueError("Invalid objective allowance")
    protected_caps = {}

    def finish(status, message=""):
        if best is None:
            return SolveResult(status, stages=stages, message=message)
        for row in stages:
            key = row["name"]
            if key in values:
                row.update(initial_value=initial_values[key], final_value=values[key])
        check = validate(
            ctx, best, locked_cells=cfg.locked_cells, require_future=cfg.require_future
        )
        if not check.valid:
            return SolveResult(
                "VALIDATION_FAILED",
                stages=stages,
                message="Independent validation rejected candidate.",
                validation=check.to_dict(),
            )
        return SolveResult(status, best, stages, message, check.to_dict())

    for index, name in enumerate((None, *names)):
        remaining = budget.remaining()
        if remaining <= 0:
            return finish(
                "FEASIBLE" if best else "UNKNOWN",
                "Time budget exhausted before next stage.",
            )
        if name is not None and cfg.tighten and best is not None:
            if name not in allowances:
                model.Add(exprs[name] <= values[name])
            if name in lower_bounds and values[name] == lower_bounds[name]:
                record = {
                    "name": name,
                    "status": "OPTIMAL",
                    "seconds": 0.0,
                    "value": values[name],
                    "bound": values[name],
                    "scale": scales[name],
                    "proof": "INTEGER_LOWER_BOUND",
                }
                protected_caps[name] = values[name] + allowances.get(name, 0)
                model.Add(exprs[name] <= protected_caps[name])
                stages.append(record)
                proven.append(name)
                if on_stage:
                    on_stage(record.copy())
                continue
        if name is not None:
            model.Minimize(exprs[name])
        _supply_hint(
            model, x, best if best is not None else cfg.initial_schedule, full_hint
        )
        solver = cp_model.CpSolver()
        seconds = cfg.configure(solver, budget, name, names[index - 1 :], values)
        status = solver.Solve(model)
        record = {
            "name": name or "HARD",
            "status": solver.StatusName(status),
            "seconds": solver.WallTime(),
            "budget_seconds": seconds,
        }
        stages.append(record)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            if (
                status == cp_model.UNKNOWN
                and cfg.tighten
                and best is not None
                and name is not None
            ):
                record.update(
                    value=values[name],
                    scale=scales[name],
                    value_source="VERIFIED_INCUMBENT",
                    bound=solver.BestObjectiveBound(),
                )
            if on_stage is not None:
                on_stage(record.copy())
            if status in (cp_model.MODEL_INVALID, cp_model.INFEASIBLE) and (
                best is not None or cfg.verify_seed
            ):
                return SolveResult(
                    "MODEL_ERROR",
                    stages=stages,
                    message="A protected prior solution should still be feasible.",
                )
            if cfg.tighten and best is not None and status == cp_model.UNKNOWN:
                all_optimal = False
                # Current tier already bounded by the verified incumbent.
                protected_caps[name] = values[name] + allowances.get(name, 0)
                model.Add(exprs[name] <= protected_caps[name])
                proven.append(name)
                continue
            return finish(
                "FEASIBLE" if best else solver.StatusName(status),
                "No new incumbent at this stage.",
            )
        prior_best, prior_values, prior_hint = best, values, full_hint
        best = {d: {} for d in ctx.days}
        for (d, i, c), v in x.items():
            if solver.Value(v):
                best[d][i] = c
        if cfg.hint_all_variables:
            full_hint = [
                solver.Value(model.GetIntVarFromProtoIndex(j))
                for j in range(len(model.Proto().variables))
            ]
        if cfg.candidate_check is not None:
            try:
                cfg.candidate_check(solver, best)
            except ValueError as exc:
                return SolveResult("VALIDATION_FAILED", stages=stages, message=str(exc))
        values = {
            n: solver.Value(exprs[n]) if not isinstance(exprs[n], int) else exprs[n]
            for n in names
        }
        if name is None:
            initial_values = values.copy()
        if cfg.keep_best_vector and prior_best is not None:
            # Once an explicit allowance is active, its cap is a constraint
            # rather than a new priority that would nullify the allowance.
            ranked = [n for n in names if not (n in allowances and n in proven)]
            if tuple(prior_values[n] for n in ranked) <= tuple(
                values[n] for n in ranked
            ):
                best, values, full_hint = prior_best, prior_values, prior_hint
        if cfg.tighten and name is not None:
            for n in proven:
                if n not in allowances:
                    protected_caps[n] = values[n]
                model.Add(exprs[n] <= protected_caps[n])
        if name is not None:
            value = values[name]
            record.update(
                value=value, bound=solver.BestObjectiveBound(), scale=scales[name]
            )
            if on_stage is not None:
                on_stage(record.copy())
            protected_caps[name] = value + allowances.get(name, 0)
            if status != cp_model.OPTIMAL:
                all_optimal = False
                if not cfg.continue_on_feasible:
                    return finish(
                        "FEASIBLE", f"{name} not proven optimal; lower tiers not run."
                    )
                model.Add(exprs[name] <= protected_caps[name])
            elif cfg.lock_optimal and name not in allowances:
                model.Add(exprs[name] == value)
            else:
                model.Add(exprs[name] <= protected_caps[name])
            proven.append(name)
        elif on_stage is not None:
            on_stage(record.copy())
    return finish(
        "OPTIMAL" if names and all_optimal else "FEASIBLE",
        "All requested tiers completed.",
    )
