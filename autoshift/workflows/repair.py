"""8.6 monthly repair with shared live goals and physical-time protection.

Normal repair first finds a small legal edit set on a CLONE, then optimizes
within N+extra_changes cells. Its minimum-edit bound never leaks into the main
model. Tet repair explicitly opens the chosen month, not any neighboring month.
"""

from copy import deepcopy
from time import monotonic

from autoshift.context import SchedulingContext
from autoshift.domain.objective_policy import REPAIR_ORDER, TET_REPAIR_ORDER
from autoshift.domain.options import RepairOptions
from autoshift.metrics.change_density import score_density
from autoshift.metrics.credit import WORK
from autoshift.metrics.monthly_fairness import MonthlyPolicy
from autoshift.rules import validate
from autoshift.rules.admin_policy import activate_admin_policy
from autoshift.rules.definitions import SHIFTS
from autoshift.solver.constraints import build_model
from autoshift.solver.engine import solve_prepared
from autoshift.solver.objective_registry import check_announced, outcome, unmet_targets
from autoshift.solver.projection import compile_projection

from .repair_inputs import (
    SPECIAL,
    RequestConflict,
    code_start,
    parse_as_of,
    prepare_repair,
)


def run_repair(
    ctx: SchedulingContext,
    reference: dict,
    *,
    options: RepairOptions | None = None,
    **kwargs,
):
    """Run with typed options or the equivalent individual keyword settings."""
    if options is not None and kwargs:
        raise ValueError("Pass either options or keyword settings")
    return RepairRun(ctx, reference, options or RepairOptions(**kwargs)).run()


class RepairRun:
    """One instance owns one run. The methods below follow the order in run()."""

    def __init__(self, ctx: SchedulingContext, reference: dict, options: RepairOptions):
        self.ctx = ctx
        self.reference = reference
        self.options = options

    def run(self):
        self.initialize()
        failure = self.prepare_scope()
        if failure is not None:
            return failure
        self.build_constraints()
        failure = self.find_repair()
        if failure is not None:
            return failure
        self.compile_goals()
        self.set_limits()
        self.optimize()
        return self.report()

    def initialize(self):
        self.started = monotonic()
        if type(self.options.preserve_work_budget) is not bool:
            raise ValueError("preserve_work_budget must be boolean")
        self.optimize_unchanged = (
            self.options.order is not None
            if self.options.optimize_unchanged is None
            else self.options.optimize_unchanged
        )
        if (
            type(self.optimize_unchanged) is not bool
            or type(self.options.limit_extra_changes) is not bool
        ):
            raise ValueError("Repair options must be boolean")
        self.core = tuple(self.options.tet_core_days)
        if self.core and (
            len(set(self.core)) != len(self.core)
            or any(
                d[:7] != self.options.month or d not in self.ctx.holidays
                for d in self.core
            )
        ):
            raise ValueError(
                "Tet core dates must be unique configured holidays inside the selected month"
            )
        if not self.core and (
            type(self.options.extra_changes) is not int
            or not 0 <= self.options.extra_changes <= 2
        ):
            raise ValueError("Normal REPAIR extra_changes must be 0, 1 or 2")
        if self.options.max_edits is not None and (
            type(self.options.max_edits) is not int or self.options.max_edits < 0
        ):
            raise ValueError("max_edits must be a nonnegative integer")
        if (
            type(self.options.workers) is not int
            or self.options.workers < 1
            or any(
                not 0 < v < float("inf")
                for v in (
                    self.options.time_limit,
                    self.options.stage_seconds,
                    self.options.hard_seconds,
                )
            )
        ):
            raise ValueError("Positive finite solver budgets and workers required")
        if not validate(self.ctx, self.reference).valid:
            raise ValueError("Invalid source snapshot")
        self.stamp = parse_as_of(self.options.as_of)
        self.selected = tuple(
            (TET_REPAIR_ORDER if self.core else REPAIR_ORDER)
            if self.options.order is None
            else self.options.order
        )
        from autoshift.solver.objective_registry import (
            validate_inputs,
        )

        validate_inputs(
            self.selected, reference=True, tet_core=bool(self.core), year_scope=False
        )
        self.result = {
            "version": "8.6",
            "workflow": "TET_REPAIR" if self.core else "REPAIR",
            "month": self.options.month,
            "as_of": self.stamp.isoformat(),
            "order": list(self.selected),
            "changes": deepcopy(self.options.changes),
            "tet_core_days": list(self.core),
            "database_written": False,
            "schedule": None,
            "stages": [],
        }

    def prepare_scope(self):
        try:
            (
                self.updated,
                self.local,
                self.locks,
                self.events,
                self.announced,
                allowed,
            ) = prepare_repair(
                self.ctx,
                self.reference,
                self.options.month,
                self.options.changes,
                self.stamp,
                self.options.locked_cells,
                self.options.allowed_from,
                self.options.allowed_until,
                self.options.announced_days,
            )
        except RequestConflict as exc:
            return {
                **self.result,
                "status": "INPUT_CONFLICT",
                "conflicts": exc.conflicts,
                "message": "Requested cells conflict with elapsed, locked or protected scope",
            }
        self.updated = activate_admin_policy(
            self.updated,
            self.options.month,
            self.options.month,
            effective_at=self.stamp.isoformat(),
        )
        self.local = activate_admin_policy(
            self.local,
            self.options.month,
            self.options.month,
            effective_at=self.stamp.isoformat(),
        )
        check_announced(self.selected, self.announced, self.local.days)
        self.original = {d: deepcopy(self.reference[d]) for d in self.local.days}

    def build_constraints(self):
        self.model, self.assignments, self.inputs = build_model(
            self.local, self.locks, minimum_as_exact=False
        )
        for d in self.local.days:
            for c in SHIFTS:
                demand = self.local.demands[d][int(c)]
                target = (
                    demand["exact_staff"]
                    if demand["exact_staff"] is not None
                    else demand["min_staff"]
                )
                self.model.Add(
                    sum(
                        self.assignments.get((d, i, c), 0)
                        for i in self.inputs["people"][d]
                    )
                    <= max(target, sum(v == c for v in self.original[d].values()))
                )
            for i in self.inputs["people"][d]:
                for c in SHIFTS:
                    if (
                        self.original[d][i] != c
                        and code_start(
                            d, c, self.local.months[self.options.month]["rules"]
                        )
                        <= self.stamp
                    ):
                        self.model.Add(self.assignments.get((d, i, c), 0) == 0)
        # Feasibility is solved on the core model before adding fairness/density
        # auxiliaries. A request overlay must not wait for those large projections.
        self.count_expr = sum(
            1 - self.assignments.get((d, i, c), 0)
            for d, row in self.original.items()
            for i, c in row.items()
        )
        holiday_expr = sum(
            1 - self.assignments.get((d, i, c), 0)
            for d, row in self.original.items()
            if d in self.local.holidays
            for i, c in row.items()
        )
        self.base_expr = {"HOLIDAY_KEEP": holiday_expr, "EDIT_COUNT": self.count_expr}
        if self.options.max_edits is not None:
            self.model.Add(self.count_expr <= self.options.max_edits)

    def ensure(self, roster):
        full = {**deepcopy(self.reference), **roster}
        checked = validate(self.updated, full, locked_cells=self.locks)
        if not checked.valid:
            raise ValueError(
                "Full snapshot/neighbor validation failed: " + str(checked.to_dict())
            )
        for (d, i), code in self.events.items():
            if (
                code is None
                and self.reference[d][i] in SPECIAL
                and roster[d][i] in SPECIAL
            ):
                raise ValueError("Cancelled duty was retained or recreated")
        for d, row in roster.items():
            for i, c in row.items():
                if (
                    c != self.original[d][i]
                    and c in SHIFTS
                    and code_start(d, c, self.local.months[self.options.month]["rules"])
                    <= self.stamp
                ):
                    raise ValueError("Repair added elapsed work")
        return full

    def find_repair(self):
        self.stages = []
        legal = validate(
            self.local, self.original, locked_cells=self.locks
        ).valid and not any(
            code is None and self.original[d][i] in SPECIAL
            for (d, i), code in self.events.items()
        )
        self.stable = deepcopy(self.original) if legal else None
        if not legal:
            a = self.model.Clone()
            a.Minimize(self.count_expr)
            # First estimate the smallest edit budget. Respect the selected
            # priority of holiday protection only if it comes before stability.
            base_names = ("EDIT_COUNT",)
            if "HOLIDAY_KEEP" in self.selected and (
                "STABILITY" not in self.selected
                or self.selected.index("HOLIDAY_KEEP")
                < self.selected.index("STABILITY")
            ):
                base_names = ("HOLIDAY_KEEP", "EDIT_COUNT")
            repaired = solve_prepared(
                self.local,
                a,
                self.assignments,
                self.base_expr,
                base_names,
                scales=dict.fromkeys(base_names, 1),
                time_limit=min(
                    self.options.time_limit,
                    self.options.hard_seconds + 2 * self.options.stage_seconds,
                ),
                stage_time_limits={"HARD": self.options.hard_seconds},
                stage_time_limit=self.options.stage_seconds,
                workers=self.options.workers,
                initial_schedule=self.original,
                locked_cells=self.locks,
                candidate_check=lambda solver, roster: self.ensure(roster),
                continue_on_feasible=True,
                tighten=True,
                hint_all_variables=True,
                on_stage=lambda row: (
                    self.stages.append({**row, "phase": "FEASIBILITY"}),
                    self.options.log({**row, "phase": "FEASIBILITY"}),
                ),
                lower_bounds=dict.fromkeys(base_names, 0),
                lock_optimal=False,
            )
            if repaired.schedule is None or repaired.status in (
                "MODEL_ERROR",
                "MODEL_INVALID",
                "VALIDATION_FAILED",
                "INFEASIBLE",
            ):
                return {
                    **self.result,
                    "context": self.updated.to_dict(),
                    "status": "NO_VALIDATED_CANDIDATE",
                    "solver_status": repaired.status,
                    "message": repaired.message,
                    "stages": self.stages,
                }
            self.stable = repaired.schedule

    def compile_goals(self):
        self.bundle = compile_projection(
            self.model,
            self.assignments,
            self.local,
            self.inputs,
            order=self.selected,
            reference=self.original,
            policy=MonthlyPolicy.create(
                self.options.work_band, self.options.night_band, self.options.mix_band
            ),
            announced_days=self.announced,
            tet_core_days=self.core,
            holiday_ctx=self.updated,
            holiday_reference=self.reference,
        )
        self.expressions = self.bundle["expressions"]
        if self.options.max_edits is not None:
            self.model.Add(self.expressions["EDIT_COUNT"] <= self.options.max_edits)

    def check(self, solver, roster):
        self.ensure(roster)
        self.bundle["check"](solver, roster)

    def set_limits(self):
        self.ensure(self.stable)
        from autoshift.metrics.credit import WORK

        self.work_budget = sum(
            self.stable[d][i] in WORK["SHIFT"]
            for d in self.local.days
            for i, person in self.local.staff[d].items()
            if person["role"] == "SHIFT"
        )
        group_work = sum(
            self.assignments.get((d, i, c), 0)
            for d in self.local.days
            for i, person in self.local.staff[d].items()
            if person["role"] == "SHIFT"
            for c in WORK["SHIFT"]
        )
        if self.options.preserve_work_budget:
            self.model.Add(group_work <= self.work_budget)
        self.base_edits = sum(
            self.stable[d][i] != c
            for d, row in self.original.items()
            for i, c in row.items()
        )
        self.edit_limit = (
            self.options.max_edits
            if self.core or not self.options.limit_extra_changes
            else min(
                self.base_edits + self.options.extra_changes,
                self.options.max_edits
                if self.options.max_edits is not None
                else self.base_edits + self.options.extra_changes,
            )
        )
        if self.edit_limit is not None:
            self.model.Add(self.expressions["EDIT_COUNT"] <= self.edit_limit)

    def optimize(self):
        self.final = self.stable
        self.solver_status = "NO_CHANGE"
        if self.base_edits or self.core or self.optimize_unchanged:
            solved = solve_prepared(
                self.local,
                self.model,
                self.assignments,
                self.expressions,
                self.bundle["names"],
                scales=self.bundle["scales"],
                initial_schedule=self.stable,
                locked_cells=self.locks,
                verify_seed=True,
                tighten=True,
                hint_all_variables=True,
                candidate_check=self.check,
                continue_on_feasible=True,
                keep_best_vector=True,
                lock_optimal=False,
                lower_bounds={
                    v: 0 for v in self.bundle["names"] if v != "REST_WEEKEND"
                },
                time_limit=max(
                    0.1, self.options.time_limit - (monotonic() - self.started)
                ),
                stage_time_limit=self.options.stage_seconds,
                workers=self.options.workers,
                solver_parameters={"cp_model_presolve": False},
                on_stage=lambda row: (
                    self.stages.append({**row, "phase": "IMPROVE"}),
                    self.options.log({**row, "phase": "IMPROVE"}),
                ),
            )
            if solved.schedule is None or solved.status in (
                "MODEL_ERROR",
                "MODEL_INVALID",
                "VALIDATION_FAILED",
                "INFEASIBLE",
            ):
                raise ValueError(
                    "Repair refinement rejected: "
                    + solved.status
                    + ": "
                    + solved.message
                )
            self.stages = [s for s in self.stages if s.get("phase") != "IMPROVE"] + [
                {**s, "phase": "IMPROVE"} for s in solved.stages
            ]
            self.final = solved.schedule
            self.solver_status = solved.status

    def report(self):
        full = self.ensure(self.final)
        scored = self.bundle["evaluate"](self.final)
        density = score_density(self.original, self.final, self.local.days, 7)
        event_keys = set(self.events)
        bkd_keys = {k for k, v in self.events.items() if v == "BKD"}
        without_events = sum(
            self.final[d][i] != c
            for d, row in self.original.items()
            for i, c in row.items()
            if (d, i) not in event_keys
        )
        changed = [
            (d, i)
            for d, row in self.original.items()
            for i, c in row.items()
            if self.final[d][i] != c
        ]
        people = {i for d, i in changed}
        residual = unmet_targets(scored["scores"], self.selected)
        outside = bool(residual)
        self.result.update(
            context=self.updated.to_dict(),
            reference=deepcopy(self.reference),
            schedule=full,
            status=outcome(scored["scores"], self.selected, unchanged=not changed)
            if self.solver_status != "NO_CHANGE"
            else "NO_CHANGE",
            residual=residual,
            main_stages=[s for s in self.stages if s.get("phase") == "IMPROVE"],
            solver_status=self.solver_status,
            validation=validate(self.updated, full, locked_cells=self.locks).to_dict(),
            model_audit="PASS",
            stages=self.stages,
            result=scored,
            before=self.bundle["evaluate"](self.original),
            stable=self.bundle["evaluate"](self.stable),
            changes_summary={
                "changed_cells": len(changed),
                "affected_people": len(people),
                "affected_ids": sorted(people),
                "fraction": len(changed) / sum(map(len, self.original.values())),
                "changed_excluding_bkd_cells": sum(
                    self.final[d][i] != c
                    for d, row in self.original.items()
                    for i, c in row.items()
                    if (d, i) not in bkd_keys
                ),
                "fraction_excluding_bkd_cells": sum(
                    self.final[d][i] != c
                    for d, row in self.original.items()
                    for i, c in row.items()
                    if (d, i) not in bkd_keys
                )
                / (sum(map(len, self.original.values())) - len(bkd_keys)),
                "changed_excluding_request_cells": without_events,
                "fraction_excluding_request_cells": without_events
                / (sum(map(len, self.original.values())) - len(event_keys))
                if sum(map(len, self.original.values())) > len(event_keys)
                else 0,
            },
            density=density,
            settings={
                "base_edits": self.base_edits,
                "preserve_work_budget": self.options.preserve_work_budget,
                "shift_basic_budget": self.work_budget,
                "shift_basic_after": sum(
                    self.final[d][i] in WORK["SHIFT"]
                    for d in self.local.days
                    for i, person in self.local.staff[d].items()
                    if person["role"] == "SHIFT"
                ),
                "extra_changes": None
                if self.core or not self.options.limit_extra_changes
                else self.options.extra_changes,
                "optimize_unchanged": self.optimize_unchanged,
                "edit_limit": self.edit_limit,
                "work_band": self.options.work_band,
                "night_band": self.options.night_band,
                "scope": "selected month only; outside dates and physical-time locks unchanged",
                "tet_core_policy": "equal eligible-person exposure; normal holidays outside core"
                if self.core
                else None,
            },
            monthly_targets_met=not outside,
            database_written=False,
            elapsed_seconds=monotonic() - self.started,
        )
        return self.result


def run_tet_repair(ctx, reference, *, month, core_days, as_of, changes=(), **kwargs):
    """Explicit exception for chosen Tet core dates; normal holiday rules elsewhere.

    All dates must already be holidays in the selected month. Eligibility and
    hard shift permissions are never bypassed. Use max_edits to bound disruption.
    """
    if not core_days:
        raise ValueError("Declare at least one Tet core date")
    return run_repair(
        ctx,
        reference,
        month=month,
        changes=list(changes),
        as_of=as_of,
        tet_core_days=core_days,
        **kwargs,
    )
