"""REPLAN: protect tolerated night fairness before OT and work refinements."""

from copy import deepcopy
from fractions import Fraction
from time import monotonic

from ortools.sat.python import cp_model

from autoshift.context import SchedulingContext
from autoshift.domain.objective_policy import (
    REPLAN_ORDER,
    expand_order,
    fairness_scales,
)
from autoshift.domain.options import ReplanOptions
from autoshift.domain.overtime import SHIFT_MINUTES, WORKDAY_MINUTES
from autoshift.metrics.admin_support import score_support, support_profile
from autoshift.metrics.annual_ot_gate import (
    audit_gate,
    make_gate,
    task_minutes,
)
from autoshift.metrics.monthly_fairness import MonthlyPolicy
from autoshift.metrics.night_fairness import night_summary
from autoshift.metrics.participation import fair_rows
from autoshift.metrics.participation_monthly import monthly_spec
from autoshift.metrics.replan_scores import ReplanScoring
from autoshift.rules import validate
from autoshift.rules.admin_policy import activate_admin_policy
from autoshift.rules.definitions import SHIFTS, can_assign_shift
from autoshift.seeds.annual_relief_seed import annual_relief_seed
from autoshift.seeds.seed_selection import select_seed
from autoshift.solver.annual_ot_gate import compile_gate
from autoshift.solver.audit import pinned_audit, verify_scores
from autoshift.solver.budget import TimeBudget
from autoshift.solver.constraints import build_model
from autoshift.solver.engine import solve_prepared
from autoshift.solver.objective_registry import (
    check_announced,
    outcome,
    validate_inputs,
)
from autoshift.solver.replan_model import compile_replan
from autoshift.solver.structural_baseline import structural_baseline

# Re-export stable public helpers used by callers of REPLAN 1/2.
from .replan_inputs import apply_changes, cell_changes
from .scope import remaining_context


def run_replan(
    ctx: SchedulingContext,
    reference: dict,
    *,
    options: ReplanOptions | None = None,
    **kwargs,
):
    """Run with typed options or the equivalent individual keyword settings."""
    if options is not None and kwargs:
        raise ValueError("Pass either options or keyword settings")
    return ReplanRun(ctx, reference, options or ReplanOptions(**kwargs)).run()


class ReplanRun:
    """One instance owns one run. The methods below follow the order in run()."""

    def __init__(self, ctx: SchedulingContext, reference: dict, options: ReplanOptions):
        self.ctx = ctx
        self.reference = reference
        self.options = options

    def run(self):
        self.initialize()
        self.prepare_scope()
        failure = self.build_constraints()
        if failure is not None:
            return failure
        failure = self.find_feasible()
        if failure is not None:
            return failure
        self.prepare_baseline()
        failure = self.freeze_entitlement()
        if failure is not None:
            return failure
        failure = self.fund_plans()
        if failure is not None:
            return failure
        self.prepare_candidates()
        self.compile_goals()
        self.choose_seed()
        self.optimize()
        self.audit()
        return self.report()

    def initialize(self):
        self.public_order = tuple(
            REPLAN_ORDER if self.options.order is None else self.options.order
        )
        validate_inputs(self.public_order, reference=True, annual_ot=True)
        self.started = monotonic()
        self.budget = TimeBudget(self.options.time_limit, self.started)
        self.goals = expand_order(self.public_order)
        self.effective_from = self.options.effective_from
        if not validate(self.ctx, self.reference).valid:
            raise ValueError("Invalid original reference")
        if (
            type(self.options.admin_allowance) is not int
            or self.options.admin_allowance < 0
        ):
            raise ValueError("Explicit nonnegative ADMIN allowance required")
        if self.options.max_edits is not None and (
            type(self.options.max_edits) is not int or self.options.max_edits < 0
        ):
            raise ValueError("Invalid edit budget")
        if (
            not 0 < self.options.stage_seconds < float("inf")
            or not 0 < self.options.time_limit < float("inf")
            or type(self.options.workers) is not int
            or self.options.workers < 1
        ):
            raise ValueError("Invalid solve budget")
        self.hard_seconds = (
            self.options.stage_seconds
            if self.options.hard_seconds is None
            else self.options.hard_seconds
        )
        if not 0 < self.hard_seconds < float("inf"):
            raise ValueError("Invalid HARD budget")
        if (
            type(self.options.window_days) is not int
            or not 1 <= self.options.window_days <= 31
        ):
            raise ValueError("Invalid density window")
        if not 0 <= self.options.warm_start_seconds < float("inf"):
            raise ValueError("Invalid warm start budget")
        if not 0 <= self.options.ot_seed_seconds < float("inf"):
            raise ValueError("Invalid annual OT seed budget")
        self.band = Fraction(str(self.options.work_band)) * WORKDAY_MINUTES
        if self.band < 0:
            raise ValueError("Invalid work tolerance")
        self.policy = MonthlyPolicy.create(
            self.options.month_work_band,
            self.options.month_night_band,
            self.options.month_mix_band,
            self.options.year_night_band,
        )

    def prepare_scope(self):
        self.updated = activate_admin_policy(
            apply_changes(
                self.ctx,
                self.options.changes,
                self.effective_from,
                staff_per_shift=self.options.staff_per_shift,
            ),
            self.effective_from,
        )
        self.days = [d for d in self.updated.days if d >= self.effective_from]
        self.announced = set(self.options.announced_days)
        check_announced(self.goals, self.announced, self.days)
        self.plans = self.options.planned_ot_use or {}
        self.opening = self.options.opening_ot_minutes or {}
        for m, rs in self.plans.items():
            if m not in {d[:7] for d in self.days}:
                raise ValueError("OT use outside remaining months")
            for i, v in rs.items():
                if (
                    type(v) is not int
                    or v < 0
                    or self.updated.staff[m + "-01"].get(i, {}).get("role") != "SHIFT"
                ):
                    raise ValueError(
                        "Planned OT use requires a SHIFT and integer minutes"
                    )
        if any(
            i not in self.updated.employees or type(v) is not int or v < 0
            for i, v in self.opening.items()
        ):
            raise ValueError("Invalid opening OT balance")
        self.tasks = task_minutes(self.updated, {}, self.effective_from)
        self.ids, self.rows, self.scale = fair_rows(
            self.updated, self.reference, self.effective_from, self.tasks
        )
        if not self.ids:
            raise ValueError("No remaining SHIFT; check staffing changes")
        # Preserve explicit mandatory requests and special duties. Conflicting role changes must be resolved explicitly.
        self.locks = {
            (d, i): c
            for d in self.days
            for i, c in self.reference[d].items()
            if c in ("CT", "DT", "BKD")
        }
        for key, v in (self.options.locked_cells or {}).items():
            if key[0] not in self.days:
                raise ValueError("Lock outside editable horizon")
            if key in self.locks and self.locks[key] != v:
                raise ValueError("Explicit lock conflicts with preserved special duty")
            self.locks[key] = v
        self.local = remaining_context(
            self.updated, self.reference, self.effective_from
        )

    def build_constraints(self):
        self.model, self.assignments, self.inputs = build_model(
            self.local, self.locks
        )  # existing minimum-as-exact policy: never add surplus
        blockers = []
        for d in self.days:
            for c in SHIFTS:
                candidates = [
                    i
                    for i, v in self.inputs["people"][d].items()
                    if can_assign_shift(v, c, d, self.updated.months[d[:7]]["rules"])
                    and self.inputs["fixed"].get((d, i)) in (None, c)
                ]
                needed = self.updated.demands[d][int(c)]
                if (
                    len(candidates) < needed["min_staff"]
                    or sum(self.inputs["people"][d][i]["leader"] for i in candidates)
                    < needed["min_leaders"]
                ):
                    blockers.append(
                        {
                            "day": d,
                            "shift": c,
                            "eligible": len(candidates),
                            "required": needed["min_staff"],
                            "eligible_leaders": sum(
                                self.inputs["people"][d][i]["leader"]
                                for i in candidates
                            ),
                            "required_leaders": needed["min_leaders"],
                        }
                    )
        if blockers:
            return {
                "version": "8.6",
                "status": "NO_SOLUTION",
                "schedule": None,
                "stages": [],
                "blockers": blockers,
                "message": "Insufficient qualified staff/leaders after permissions and fixed cells",
                "database_written": False,
            }

    def cell(self, d, i, c):
        return (
            self.assignments.get((d, i, c), 0)
            if d >= self.effective_from
            else int(self.reference[d].get(i) == c)
        )

    def find_feasible(self):
        self.edit_ref = cell_changes(self.ctx, self.updated, self.reference, self.days)
        # Find a hard-feasible repair before adding the larger fairness auxiliaries.
        # This keeps presolve of fairness from consuming the feasibility budget.
        from ortools.sat.python import cp_model

        self.edit_cost = sum(
            1 - self.assignments.get((d, i, c), 0)
            for d, row in self.edit_ref.items()
            for i, c in row.items()
        )
        if self.options.max_edits is not None:
            self.model.Add(self.edit_cost <= self.options.max_edits)
        started = monotonic()
        remaining = min(self.hard_seconds, self.budget.remaining())
        if self.options.staff_per_shift is not None and self.options.max_edits is None:
            from autoshift.seeds.staffing_seed import staffing_seed

            candidate = staffing_seed(
                self.updated,
                self.reference,
                self.effective_from,
                self.locks,
                remaining * 0.85,
                self.options.log,
            )
            if candidate is not None:
                self.candidate = candidate
                self.hard_seed = deepcopy(candidate)
                self.hard_stage = dict(
                    name="HARD",
                    status="FEASIBLE",
                    seconds=monotonic() - started,
                    purpose="validated monthly staffing seed",
                )
                self.options.log(self.hard_stage)
                return

        for (d, i, c), v in self.assignments.items():
            self.model.AddHint(v, int(self.reference[d].get(i, "OFF") == c))
        self.model.Minimize(self.edit_cost)
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = min(
            max(0.001, remaining - (monotonic() - started)),
            max(0.001, self.budget.remaining()),
        )
        solver.parameters.num_search_workers = 1
        solver.parameters.max_deterministic_time = 5.0
        solver.parameters.random_seed = 42
        code = solver.Solve(self.model)
        self.hard_stage = {
            "name": "HARD",
            "status": solver.StatusName(code),
            "seconds": solver.WallTime(),
            "purpose": "find feasible repair; edit cost is only a search aid",
        }
        self.options.log(self.hard_stage)
        if code not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return {
                "version": "8.6",
                "status": (
                    "NO_SOLUTION"
                    if code == cp_model.INFEASIBLE
                    else "NO_VALIDATED_CANDIDATE"
                ),
                "solver_status": solver.StatusName(code),
                "stages": [self.hard_stage],
                "schedule": None,
                "database_written": False,
                "message": "No validated candidate. INFEASIBLE is a proof; UNKNOWN means increase HARD budget or review inputs.",
            }
        candidate = {d: {} for d in self.days}
        for (d, i, c), v in self.assignments.items():
            if solver.Value(v):
                candidate[d][i] = c
        self.candidate = {**deepcopy(self.reference), **candidate}
        if not validate(self.updated, self.candidate, locked_cells=self.locks).valid:
            raise ValueError("Independent hard repair validation failed")
        self.hard_seed = deepcopy(self.candidate)
        self.model.ClearObjective()
        self.model.ClearHints()

    def prepare_baseline(self):
        self.base_local, self.base_report = structural_baseline(
            self.model,
            self.assignments,
            self.local,
            self.edit_ref,
            {d: self.candidate[d] for d in self.days},
            locked=self.locks,
            stage_seconds=self.options.stage_seconds,
            time_limit=min(
                max(0.1, self.options.time_limit - (monotonic() - self.started)),
                5 * self.options.stage_seconds + 5,
            ),
            log=self.options.log,
        )
        self.candidate = {**deepcopy(self.reference), **self.base_local}
        self.night_checkpoints = []
        self.seed_candidates = [("HARD_REPAIR", self.hard_seed)]

        self.seed_candidates.append(("STRUCTURAL_BASELINE", self.candidate))
        self.checkpoint("STRUCTURAL_BASELINE", self.candidate)
        self.profile = support_profile(
            self.updated, self.inputs["fixed"], eligible_from=self.effective_from
        )
        self.pre_stages = [
            self.hard_stage,
            *[
                {**v, "phase": "STRUCTURAL_BASELINE"}
                for v in self.base_report["stages"]
            ],
        ]
        month_spec = monthly_spec(
            self.updated,
            self.reference,
            self.candidate,
            self.effective_from,
            self.tasks,
            self.rows,
            self.scale,
        )

        self.scoring = ReplanScoring(
            self.updated,
            self.reference,
            self.effective_from,
            self.tasks,
            self.rows,
            self.scale,
            self.profile,
            self.edit_ref,
            self.announced,
            self.options.window_days,
            self.plans,
            self.opening,
            self.band,
            month_spec,
            self.policy,
        )
        # Entitlement is frozen before any optional hint or user-selected objective.

    def freeze_entitlement(self):
        self.ot_baseline = deepcopy(self.candidate)
        self.gate = make_gate(
            self.updated, self.ot_baseline, self.effective_from, self.tasks, self.ids
        )
        blocked = [
            {
                "employee_id": i,
                "requested_minutes": sum(v.get(i, 0) for v in self.plans.values()),
                "eligible_minutes": r["eligible_relief_minutes"],
            }
            for i, r in self.gate["people"].items()
            if sum(v.get(i, 0) for v in self.plans.values())
            > r["eligible_relief_minutes"]
        ]
        if blocked:
            return {
                "version": "8.6",
                "status": "OT_PLAN_REJECTED",
                "solver_status": "INPUT_POLICY_CONFLICT",
                "schedule": None,
                "stages": self.pre_stages,
                "blocked_ot_plans": blocked,
                "annual_ot_gate": self.gate,
                "database_written": False,
                "message": "Declared OT use exceeds annual surplus before relief. No plan applied; adjust declarations.",
            }
        self.gate_vars = compile_gate(
            self.model,
            self.assignments,
            self.local,
            self.updated,
            self.reference,
            self.tasks,
            self.gate,
            self.plans,
        )

    def fund_plans(self):
        # Prospective source constraints: current-month earnings are unavailable until next month.
        for i in self.updated.employees:
            balance = self.opening.get(
                i,
                sum(
                    SHIFT_MINUTES.get(self.reference[d].get(i), 0)
                    + self.tasks[d].get(i, 0)
                    for d in self.ctx.days
                    if d < self.effective_from
                    and self.updated.staff[d].get(i, {}).get("role") == "SHIFT"
                ),
            )
            for m in self.local.months:
                use = self.plans.get(m, {}).get(i, 0)
                self.model.Add(balance >= use)
                balance = (
                    balance
                    - use
                    + sum(
                        sum(SHIFT_MINUTES[c] * self.cell(d, i, c) for c in SHIFTS)
                        + self.tasks[d].get(i, 0)
                        for d in self.days
                        if d[:7] == m
                        and self.updated.staff[d].get(i, {}).get("role") == "SHIFT"
                    )
                )

        if any(v for rs in self.plans.values() for v in rs.values()):
            self.model.Minimize(self.edit_cost)
            self.model.ClearHints()
            for (d, i, c), v in self.assignments.items():
                self.model.AddHint(v, int(self.candidate[d].get(i) == c))
            repair = cp_model.CpSolver()
            repair.parameters.num_search_workers = self.options.workers
            repair.parameters.max_time_in_seconds = min(
                self.hard_seconds,
                max(0.001, self.options.time_limit - (monotonic() - self.started)),
            )
            code = repair.Solve(self.model)
            stage = {
                "name": "OT_PLAN_HARD",
                "status": repair.StatusName(code),
                "seconds": repair.WallTime(),
            }
            self.pre_stages.append(stage)
            self.options.log(stage)
            if code not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                return {
                    "version": "8.6",
                    "status": (
                        "NO_SOLUTION"
                        if code == cp_model.INFEASIBLE
                        else "NO_VALIDATED_CANDIDATE"
                    ),
                    "solver_status": repair.StatusName(code),
                    "schedule": None,
                    "stages": self.pre_stages,
                    "database_written": False,
                    "message": "Declared OT plan cannot be combined with annual eligibility, actual released work and next-month source constraints.",
                }
            candidate = {d: {} for d in self.days}
            for (d, i, c), v in self.assignments.items():
                if repair.Value(v):
                    candidate[d][i] = c
            self.candidate = {**deepcopy(self.reference), **candidate}
            if not validate(
                self.updated, self.candidate, locked_cells=self.locks
            ).valid:
                raise ValueError("OT plan repair Validator failed")
            self.model.ClearObjective()
            self.model.ClearHints()

    def prepare_candidates(self):
        self.warm_seconds = self.options.warm_start_seconds
        if (
            self.options.staff_per_shift is not None
            and self.warm_seconds
            and set(self.goals)
            & {
                "HOLIDAY_FAIR",
                "EXCESS",
                "WORK_YEAR",
                "WORK_MONTH",
                "NIGHT_MONTH",
                "NIGHT_YEAR",
            }
        ):
            from autoshift.seeds.staffing_seed import staffing_seed

            began = monotonic()
            trial = staffing_seed(
                self.updated,
                self.reference,
                self.effective_from,
                self.locks,
                self.budget.optional(self.warm_seconds),
                self.options.log,
                goals=self.goals,
                workers=self.options.workers,
            )
            self.warm_seconds = max(0, self.warm_seconds - (monotonic() - began))
            if trial is not None:
                self.seed_candidates.append(("STAFFING_TRIAL", trial))
        if self.options.ot_seed_seconds and "EXCESS" in self.goals:
            self.seed_candidates.append(("BEFORE_OT_RELIEF", self.candidate))
            current = self.scoring.evaluate(self.candidate)
            self.candidate, stage = annual_relief_seed(
                self.updated,
                self.candidate,
                self.effective_from,
                self.tasks,
                self.gate,
                self.plans,
                current["ot_ledger"],
                self.edit_ref,
                self.announced,
                self.inputs["fixed"],
                self.profile,
                seconds=self.budget.optional(self.options.ot_seed_seconds),
                max_edits=self.options.max_edits,
                log=self.options.log,
            )
            self.pre_stages.append(stage)
            audit_gate(
                self.updated,
                self.candidate,
                self.effective_from,
                self.tasks,
                self.gate,
                self.plans,
            )

    def compile_goals(self):
        self.expressions, self.extra_scores, extra_scales = compile_replan(
            self.model,
            self.assignments,
            self.local,
            self.inputs,
            self.scoring,
            self.gate_vars,
            self.gate,
            self.base_local,
            self.goals,
        )
        self.scales = {**fairness_scales(self.goals, self.scale), **extra_scales}

        self.seed_candidates.append(("FINAL_WARM_START", deepcopy(self.candidate)))

    def checkpoint(self, name, roster):
        if not set(self.goals) & {"NIGHT_MONTH", "NIGHT_YEAR"}:
            return
        summary = night_summary(
            self.updated, roster, self.rows, self.scale, self.policy.year_night_band
        )
        self.night_checkpoints.append({"stage": name, **summary})
        self.options.log(
            {
                "name": "NIGHT_CHECKPOINT",
                "stage": name,
                "outside": summary["outside"],
                "max_outside": summary["max_outside"],
                "counts": {
                    i: person["actual"] for i, person in summary["people"].items()
                },
            }
        )

    def admissible_seed(self, roster):
        from autoshift.rules.seed_validator import check_seed

        check_seed(self.local, roster, self.assignments)
        if not validate(self.updated, roster, locked_cells=self.locks).valid:
            raise ValueError("Seed violates calendar/permissions/fixed cells")
        audit_gate(
            self.updated, roster, self.effective_from, self.tasks, self.gate, self.plans
        )
        if self.options.max_edits is not None:
            edits = sum(
                roster[d].get(i) != c
                for d, row in self.edit_ref.items()
                for i, c in row.items()
            )
            if edits > self.options.max_edits:
                raise ValueError("Seed exceeds edit limit")

    def evaluate(self, roster):
        result = self.scoring.evaluate(roster)
        result["scores"].update(self.extra_scores({d: roster[d] for d in self.days}))
        return result

    def seed_scores(self, roster):
        return self.evaluate(roster)["scores"]

    def verify_candidate(self, solver, candidate):
        full = {**self.reference, **candidate}
        self.admissible_seed(full)
        verify_scores(solver, self.expressions, self.seed_scores(full))

    def choose_seed(self):
        self.candidate, self.seed_selection = select_seed(
            self.seed_candidates,
            self.goals,
            admissible=self.admissible_seed,
            evaluate=self.seed_scores,
        )
        # Refine on the already-compiled live model. All locks are local to the clone.
        from autoshift.seeds.seed_selection import combine_with_night_bands

        if self.warm_seconds and set(self.goals) & {
            "NIGHT_YEAR",
            "NIGHT_MONTH",
            "WORK_YEAR",
            "WORK_MONTH",
        }:
            candidate, self.priority_seed = combine_with_night_bands(
                self.model,
                self.assignments,
                self.local,
                self.candidate,
                self.goals,
                self.expressions,
                self.scales,
                evaluate=self.seed_scores,
                admissible=self.admissible_seed,
                reference=self.reference,
                locks=self.locks,
                seconds=self.budget.optional(self.warm_seconds),
                workers=self.options.workers,
                log=self.options.log,
            )
            if candidate != self.candidate:
                self.candidate = candidate
                self.seed_selection["selected"] = "ORDERED_REFINEMENT"
                scores = self.seed_scores(self.candidate)
                self.seed_selection["selected_vector"] = tuple(
                    scores[n] for n in self.goals
                )
                self.seed_selection["candidates"].append(
                    {
                        "name": "ORDERED_REFINEMENT",
                        "admissible": True,
                        "vector": self.seed_selection["selected_vector"],
                    }
                )
        else:
            self.priority_seed = {"status": "SKIPPED"}
        self.checkpoint("SELECTED_MAIN_SEED", self.candidate)
        self.options.log(
            {
                "phase": "MAIN_SEED_SELECTION",
                "selected": self.seed_selection["selected"],
                "order": self.seed_selection["order"],
                "vector": self.seed_selection["selected_vector"],
            }
        )

    def optimize(self):
        self.stages = self.pre_stages
        self.best_admin = None

        from autoshift.solver.objective_registry import validate_selection

        validate_selection(self.goals, self.expressions)
        self.solved = solve_prepared(
            self.local,
            self.model,
            self.assignments,
            self.expressions,
            self.goals,
            scales=self.scales,
            initial_schedule={d: self.candidate[d] for d in self.days},
            locked_cells=self.locks,
            verify_seed=True,
            tighten=True,
            hint_all_variables=True,
            time_limit=self.budget.reserve(min(15, self.options.time_limit * 0.1)),
            stage_time_limit=self.options.stage_seconds,
            workers=self.options.workers,
            candidate_check=self.verify_candidate,
            continue_on_feasible=True,
            lower_bounds={n: 0 for n in self.goals if n != "REST_WEEKEND"},
            objective_allowances=(
                {"ADMIN_USE": self.options.admin_allowance}
                if self.options.admin_allowance and "ADMIN_USE" in self.goals
                else {}
            ),
            lock_optimal=False,
            solver_parameters={
                "cp_model_presolve": False,
                "cp_model_probing_level": 0,
                "symmetry_level": 0,
            },
            on_stage=self.options.log,
        )
        self.stages.extend(self.solved.stages)
        if self.solved.schedule is None or self.solved.status in (
            "MODEL_ERROR",
            "MODEL_INVALID",
            "VALIDATION_FAILED",
            "INFEASIBLE",
        ):
            raise ValueError(
                f"REPLAN shared stage engine: {self.solved.status}: {self.solved.message}"
            )

    def audit(self):
        self.candidate = {**deepcopy(self.reference), **self.solved.schedule}
        for stage in self.solved.stages:
            if stage["name"] == "ADMIN_USE":
                self.best_admin = stage.get("value")
        if any(
            self.candidate[d] != self.reference[d]
            for d in self.ctx.days
            if d < self.effective_from
        ):
            raise ValueError("Past changed")
        self.final = self.evaluate(self.candidate)
        pinned_audit(
            self.model,
            self.assignments,
            self.expressions,
            self.candidate,
            self.final["scores"],
            self.options.workers,
            self.budget.remaining(),
        )
        self.checkpoint("FINAL", self.candidate)
        self.gate_report = audit_gate(
            self.updated,
            self.candidate,
            self.effective_from,
            self.tasks,
            self.gate,
            self.plans,
        )
        from autoshift.solver.objective_registry import unmet_targets

        self.residual = unmet_targets(self.final["scores"], self.public_order)
        if (
            self.best_admin is not None
            and self.final["scores"]["ADMIN_USE"]
            > self.best_admin + self.options.admin_allowance
        ):
            raise ValueError("ADMIN allowance exceeded")

    def report(self):
        return {
            "version": "8.6",
            "release": "8.6",
            "solver_status": self.solved.status,
            "status": outcome(self.final["scores"], self.public_order),
            "residual": self.residual,
            "model_audit": "PASS",
            "annual_ot_gate": self.gate_report,
            "ot_baseline_schedule": self.ot_baseline,
            "structural_baseline": self.base_report,
            "schedule": self.candidate,
            "reference": deepcopy(self.reference),
            "context": self.updated.to_dict(),
            "changes": deepcopy(self.options.changes),
            "staff_per_shift": self.options.staff_per_shift,
            "effective_from": self.effective_from,
            "announced_days": sorted(self.announced),
            "validation": validate(
                self.updated, self.candidate, locked_cells=self.locks
            ).to_dict(),
            "result": self.final,
            "admin_before": score_support(
                self.updated, self.reference, profile=self.profile
            ),
            "night_checkpoints": self.night_checkpoints,
            "seed_selection": self.seed_selection,
            "priority_seed": self.priority_seed,
            "stages": self.stages,
            "main_stages": self.solved.stages,
            "fairness_scale": self.scale,
            "admin_minimum_incumbent": self.best_admin,
            "settings": {
                "objective_order": list(self.public_order),
                "unattempted_stages": [
                    n
                    for n in self.goals
                    if n not in {v["name"] for v in self.stages if not v.get("phase")}
                ],
                "quality_scope": "hard rules plus cumulative and monthly participation bands, ADMIN_FAIR and original-reference edits; no MIX_BASIC_ERROR-PREFERENCES ceiling",
                "admin_allowance": self.options.admin_allowance,
                "ot_seed_seconds": self.options.ot_seed_seconds,
                "warm_start_seconds": self.options.warm_start_seconds,
                "work_band": self.options.work_band,
                "month_work_band": float(self.policy.work_band),
                "month_night_band": float(self.policy.night_band),
                "month_mix_band": float(self.policy.mix_band),
                "year_night_band": float(self.policy.year_night_band),
                "participation_targets": "daily quota-weighted Q; permission-based nights; normalized morning/afternoon error",
                "share_precision": "exact common denominator up to 100000; otherwise conserving largest-remainder scale 10000",
                "monthly_policy": "all scenarios; live daily resource shares; zero-sum bounded history correction among continuing SHIFT only",
                "edit_reference": "original input roster, including new-person OFF and removed-person non-OFF cells",
                "max_edits": self.options.max_edits,
                "ot_use": "explicit plans within annual surplus and actual basic relief only; no automatic approved leave",
                "annual_ot_policy": "annual surplus before relief; next-year settlement deferred",
                "past_ot_default": "unused unless explicit opening balance supplied",
            },
            "database_written": False,
            "elapsed_seconds": monotonic() - self.started,
        }
