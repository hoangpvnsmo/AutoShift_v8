"""8.6: coupled OT forecast, ADMIN fairness, change density.

An incumbent repair neighborhood is optimized over the whole remaining horizon.
The allocator is a live projection of day variables, not a detached promise.
No blanket early-month penalty, no SQL writes, no automatic OT consumption.
"""

from copy import deepcopy
from fractions import Fraction
from math import floor
from time import monotonic

from autoshift.domain.objective_policy import (
    YEAR_BALANCE_ORDER,
    announced_changes,
    expand_order,
    fairness_scales,
)
from autoshift.domain.schedule import changes, fixed_cells
from autoshift.metrics import calculate_metrics, resource_counts
from autoshift.metrics.admin_support import score_support, support_profile
from autoshift.metrics.annual_ot_gate import audit_gate, make_gate, task_minutes
from autoshift.metrics.balance_work import MINUTES, prepare_balance
from autoshift.metrics.change_density import score_density
from autoshift.metrics.monthly_fairness import MonthlyPolicy
from autoshift.metrics.participation import annual_scores, fair_rows
from autoshift.metrics.participation_monthly import monthly_scores, monthly_spec
from autoshift.metrics.year_forecast import forecast
from autoshift.rules import validate
from autoshift.rules.admin_policy import activate_admin_policy
from autoshift.rules.definitions import SHIFTS
from autoshift.rules.seed_validator import check_seed
from autoshift.seeds.balance_seed import live_seed
from autoshift.seeds.year_balance_warm_start import refine_live_seed
from autoshift.solver.admin_objectives import admin_expressions, density_expressions
from autoshift.solver.annual_ot_gate import compile_gate
from autoshift.solver.budget import TimeBudget
from autoshift.solver.constraints import build_model
from autoshift.solver.engine import solve_prepared
from autoshift.solver.objective_registry import (
    check_announced,
    outcome,
    validate_inputs,
)
from autoshift.solver.participation_fairness import compile_fairness
from autoshift.solver.structural_baseline import structural_baseline
from autoshift.solver.year_allocation import compile_allocation

VERSION = "8.6"


def minutes(value, name):
    v = Fraction(str(value)) * MINUTES
    if v < 0 or v.denominator != 1:
        raise ValueError(f"{name} must be a nonnegative whole number of minutes")
    return int(v)


from .scope import remaining_context


def score_candidate(
    ctx,
    reference,
    schedule,
    plan,
    allocation,
    *,
    annual_band,
    work_band,
    window_days,
    profile,
    use_limits=None,
    fairness=None,
):
    f = forecast(ctx, schedule, plan, allocation, use_limits)
    a = score_support(ctx, schedule, profile=profile)
    days = [d for d in ctx.days if d[:7] in plan["future"]]
    density = score_density(reference, schedule, days, window_days)
    s = {
        **f["scores"],
        **{
            k: a[k]
            for k in (
                "ADMIN_FAIR",
                "ADMIN_YEAR_ERROR",
                "ADMIN_MONTH_ERROR",
                "ADMIN_NIGHT_ERROR",
            )
        },
        **{k: density[k] for k in ("EDIT_COUNT", "EDIT_CLUSTER", "EDIT_DAILY")},
    }
    s["ADMIN_USE"] = sum(
        ctx.staff[d][i]["role"] == "ADMIN" and c in SHIFTS
        for d in days
        if d not in ctx.holidays
        for i, c in schedule[d].items()
    )
    from autoshift.metrics.holiday import holiday_score

    s.update(holiday_score(ctx, schedule, {d: reference[d] for d in days}))
    fair_report = None
    if fairness is not None:
        tasks, rows, scale, spec, policy = fairness
        fair_report = annual_scores(ctx, schedule, tasks, rows, scale, annual_band)
        monthly = monthly_scores(
            ctx,
            schedule,
            tasks,
            spec,
            scale,
            policy,
            fair_report["night_deviation_scaled"],
        )
        s.update(fair_report["scores"])
        s.update(monthly["scores"])
        fair_report["monthly"] = monthly
    return {
        "scores": s,
        "forecast": f,
        "fairness": fair_report,
        "admin": a,
        "density": density,
    }


from autoshift.context import SchedulingContext
from autoshift.domain.options import BalanceOptions


def run_balance(
    ctx: SchedulingContext,
    reference: dict,
    *,
    options: BalanceOptions | None = None,
    **kwargs,
):
    """Run with typed options or the equivalent individual keyword settings."""
    if options is not None and kwargs:
        raise ValueError("Pass either options or keyword settings")
    return BalanceRun(ctx, reference, options or BalanceOptions(**kwargs)).run()


class BalanceRun:
    """One instance owns one run. The methods below follow the order in run()."""

    def __init__(
        self, ctx: SchedulingContext, reference: dict, options: BalanceOptions
    ):
        self.ctx = ctx
        self.reference = reference
        self.options = options

    def run(self):
        self.initialize()
        self.prepare_scope()
        self.build_constraints()
        self.limit_reassignment()
        self.prepare_baseline()
        self.prepare_candidates()
        self.compile_goals()
        self.refine_seed()
        self.choose_seed()
        self.optimize()
        self.reconcile()
        self.audit()
        return self.report()

    def initialize(self):
        self.public_order = tuple(
            YEAR_BALANCE_ORDER if self.options.order is None else self.options.order
        )
        validate_inputs(self.public_order, reference=True, annual_ot=True)
        self.goals = expand_order(self.public_order)
        self.started = monotonic()
        self.budget = TimeBudget(self.options.time_limit, self.started)
        self.announced = set(self.options.announced_days)
        if type(self.options.workers) is not int or self.options.workers < 1:
            raise ValueError("Positive integer workers required")
        if not 0 < self.options.stage_seconds < float(
            "inf"
        ) or not 0 < self.options.time_limit < float("inf"):
            raise ValueError("Positive finite solver budgets required")
        if (
            type(self.options.window_days) is not int
            or not 1 <= self.options.window_days <= 31
        ):
            raise ValueError("window_days must be 1..31")
        if (
            self.options.max_change_fraction is not None
            and not 0 <= self.options.max_change_fraction <= 1
        ):
            raise ValueError("Invalid monthly change fraction")
        if type(self.options.allow_shift_reassignment) is not bool:
            raise ValueError("allow_shift_reassignment must be boolean")
        if not 0 <= self.options.seed_seconds < float("inf"):
            raise ValueError("Nonnegative finite seed budget required")
        self.year_band, self.month_band = (
            minutes(self.options.annual_band, "annual_band"),
            minutes(self.options.work_band, "work_band"),
        )
        if not validate(self.ctx, self.reference).valid:
            raise ValueError(
                "YEAR BALANCE requires a validated current annual or replanned schedule"
            )
        self.plan = prepare_balance(self.ctx, self.reference, self.options.start_month)
        if self.options.opening_ot_minutes is not None:
            if set(self.options.opening_ot_minutes) != set(self.plan["ids"]) or any(
                type(v) is not int or v < 0
                for v in self.options.opening_ot_minutes.values()
            ):
                raise ValueError(
                    "Opening OT balance requires nonnegative integer minutes for every SHIFT"
                )
            self.plan["opening_ot_minutes"] = dict(self.options.opening_ot_minutes)
        else:
            self.plan["opening_ot_minutes"] = dict(self.plan["total"])
        if any(
            self.ctx.months[m].get("v1_approved_at")
            or self.ctx.months[m].get("v1_id") is not None
            or self.ctx.months[m].get("v2_id") is not None
            for m in self.plan["future"]
        ):
            raise ValueError("Published month cannot be adjusted")
        for m, rows in (self.options.planning_use_limits or {}).items():
            if (
                m not in self.plan["future"]
                or set(rows) - set(self.plan["ids"])
                or any(m not in self.plan["shift_months"][i] for i in rows)
            ):
                raise ValueError("Planning use limit outside remaining SHIFT scope")
            if any(type(v) is not int or v < 0 for v in rows.values()):
                raise ValueError("Invalid planning use limit")

    def prepare_scope(self):
        self.ctx = activate_admin_policy(self.ctx, self.plan["future"][0] + "-01")
        self.local = remaining_context(
            self.ctx, self.reference, self.plan["future"][0] + "-01"
        )
        check_announced(self.goals, self.announced, self.local.days)
        self.original = {d: deepcopy(self.reference[d]) for d in self.local.days}
        self.locked = fixed_cells(self.local, self.original)
        self.profile = support_profile(
            self.ctx,
            fixed_cells(self.ctx, self.reference),
            eligible_from=self.local.start,
        )

    def build_constraints(self):
        self.model, self.assignments, self.inputs = build_model(
            self.local, self.locked, minimum_as_exact=False
        )
        for d in self.local.days:
            for c in SHIFTS:
                # A valid legacy incumbent may exceed a minimum. Allow removing
                # that surplus, never manufacture new excess staffing to look fair.
                self.model.Add(
                    sum(self.assignments.get((d, i, c), 0) for i in self.local.staff[d])
                    <= sum(v == c for v in self.original[d].values())
                )
        # Migrate a legacy future roster to the newly requested hard ADMIN policy.
        # Reassignment is opened only for this necessary minimal-edit repair. Its
        # changed SHIFT types become additional options in the normal neighborhood.
        self.policy_seed = self.original
        self.policy_repair = None
        if not validate(self.local, self.original, locked_cells=self.locked).valid:
            migration = self.model.Clone()
            migration_edits = sum(
                1 - self.assignments.get((d, i, c), 0)
                for d, row in self.original.items()
                for i, c in row.items()
            )
            migration.Minimize(migration_edits)
            migrated = solve_prepared(
                self.local,
                migration,
                self.assignments,
                {"POLICY_EDITS": migration_edits},
                ("POLICY_EDITS",),
                scales={"POLICY_EDITS": 1},
                locked_cells=self.locked,
                initial_schedule=self.original,
                time_limit=min(
                    max(0.1, self.options.time_limit - (monotonic() - self.started)),
                    max(30, 3 * self.options.stage_seconds),
                ),
                stage_time_limit=max(15, self.options.stage_seconds),
                workers=self.options.workers,
                tighten=True,
                continue_on_feasible=True,
                on_stage=self.options.log,
            )
            if migrated.schedule is None or migrated.status in (
                "MODEL_ERROR",
                "MODEL_INVALID",
                "VALIDATION_FAILED",
                "INFEASIBLE",
            ):
                raise ValueError(
                    f"ADMIN hard-policy repair: {migrated.status}: {migrated.message}"
                )
            self.policy_seed = migrated.schedule
            self.policy_repair = {
                "stages": migrated.stages,
                "changed_cells": sum(
                    self.policy_seed[d][i] != c
                    for d, row in self.original.items()
                    for i, c in row.items()
                ),
                "reason": "legacy future ADMIN policy conflicts; original reference still anchors all edit scores",
            }

    def limit_reassignment(self):
        # Default neighborhood keeps original SHIFT type or releases that cell.
        # ADMIN may substitute anywhere eligible. It is not a fresh-year rebuild.
        if not self.options.allow_shift_reassignment:
            for (d, i, c), v in self.assignments.items():
                if self.local.staff[d][i]["role"] == "SHIFT" and c not in (
                    self.original[d][i],
                    self.policy_seed[d][i],
                    "OFF",
                ):
                    self.model.Add(v == 0)
        if self.options.max_change_fraction is not None:
            for m in self.plan["future"]:
                ds = [d for d in self.local.days if d[:7] == m]
                cap = floor(
                    self.options.max_change_fraction
                    * sum(len(self.original[d]) for d in ds)
                )
                self.model.Add(
                    sum(
                        1 - self.assignments.get((d, i, c), 0)
                        for d in ds
                        for i, c in self.original[d].items()
                    )
                    <= cap
                )

    def prepare_baseline(self):
        # Neutral entitlement repair should not randomize the published night
        # pattern while trying to reduce ADMIN. These locks belong only to this
        # baseline clone; the actual balance model remains free to rebalance nights.
        neutral_model = self.model.Clone()
        for (day, employee, code), variable in self.assignments.items():
            if code == "1":
                neutral_model.Add(
                    variable == int(self.policy_seed[day][employee] == "1")
                )
        self.base_local, self.base_report = structural_baseline(
            neutral_model,
            self.assignments,
            self.local,
            self.original,
            self.policy_seed,
            locked=self.locked,
            stage_seconds=self.options.stage_seconds,
            time_limit=min(
                max(0.1, self.options.time_limit - (monotonic() - self.started)),
                4 * self.options.stage_seconds + 5,
            ),
            log=self.options.log,
        )
        self.base_report["night_positions"] = "preserved in neutral baseline only"
        self.base_full = {**deepcopy(self.reference), **self.base_local}
        self.tasks = task_minutes(self.ctx, {}, self.local.start)
        self.gate = make_gate(
            self.ctx, self.base_full, self.local.start, self.tasks, self.plan["ids"]
        )
        self.plan["annual_ot_gate"] = self.gate
        self.plan["allocation"] = {
            m: dict.fromkeys(self.plan["ids"], 0) for m in self.plan["future"]
        }
        # A neutral baseline must not manufacture surplus staffing for OT relief.
        for d in self.local.days:
            for c in SHIFTS:
                self.model.Add(
                    sum(self.assignments.get((d, i, c), 0) for i in self.local.staff[d])
                    <= sum(v == c for v in self.base_local[d].values())
                )

    def prepare_candidates(self):
        self.seed_budget = self.options.seed_seconds if "EXCESS" in self.goals else 0
        warm, self.seed_report = live_seed(
            self.ctx,
            self.base_full,
            self.plan,
            self.profile,
            annual_band=self.year_band,
            width=self.options.window_days,
            seconds=self.budget.optional(self.seed_budget),
            max_change_fraction=self.options.max_change_fraction,
            change_reference=self.reference,
            log=self.options.log,
        )
        self.seed = {d: warm[d] for d in self.local.days}

    def compile_goals(self):
        _, fair_entries, self.fair_scale = fair_rows(
            self.ctx, self.reference, self.local.start, self.tasks
        )
        fair_policy = MonthlyPolicy.create(
            self.options.work_band,
            self.options.month_night_band,
            1,
            self.options.year_night_band,
        )
        fair_spec = monthly_spec(
            self.ctx,
            self.reference,
            self.base_full,
            self.local.start,
            self.tasks,
            fair_entries,
            self.fair_scale,
        )
        self.fairness = (
            self.tasks,
            fair_entries,
            self.fair_scale,
            fair_spec,
            fair_policy,
        )
        self.live = compile_allocation(
            self.model,
            self.assignments,
            self.local,
            self.ctx,
            self.plan,
            self.year_band,
            self.month_band,
            self.options.planning_use_limits,
        )
        compile_gate(
            self.model,
            self.assignments,
            self.local,
            self.ctx,
            self.reference,
            self.tasks,
            self.gate,
            {
                m: {i: self.live["allocation"][m, i] for i in self.plan["ids"]}
                for m in self.plan["future"]
            },
        )
        # Keep the warm-start model small: it needs the same hard rules, live OT
        # allocator and annual gate, without later fairness/density auxiliaries.
        self.warm_model = self.model.Clone()
        self.warm_expr = {
            **self.live["expressions"],
            "HOLIDAY_KEEP": sum(
                1 - self.assignments.get((d, i, c), 0)
                for d, row in self.original.items()
                if d in self.ctx.holidays
                for i, c in row.items()
            ),
            "EDIT_COUNT": sum(
                1 - self.assignments.get((d, i, c), 0)
                for d, row in self.original.items()
                for i, c in row.items()
            ),
        }
        self.history = {
            d: self.reference[d] for d in self.ctx.days if d not in self.local.days
        }
        self.expressions = {
            **self.live["expressions"],
            **(
                admin_expressions(
                    self.model,
                    self.assignments,
                    self.local,
                    history=self.history,
                    full_ctx=self.ctx,
                    profile=self.profile,
                )
                if "ADMIN_FAIR" in self.goals
                else {}
            ),
            **(
                density_expressions(
                    self.model,
                    self.assignments,
                    self.original,
                    self.local.days,
                    self.options.window_days,
                )
                if "EDIT_COUNT" in self.goals
                else {}
            ),
            **(
                compile_fairness(
                    self.model,
                    self.assignments,
                    self.ctx,
                    self.ctx,
                    self.reference,
                    self.local.start,
                    self.tasks,
                    fair_entries,
                    self.fair_scale,
                    self.year_band,
                    fair_spec,
                    fair_policy,
                    include_mix=bool(
                        set(self.public_order) & {"MIX_YEAR", "MIX_MONTH"}
                    ),
                )
                if set(self.goals)
                & {
                    "WORK_YEAR",
                    "WORK_MONTH",
                    "NIGHT_YEAR",
                    "NIGHT_MONTH",
                    "MIX_YEAR",
                    "MIX_MONTH",
                }
                else {}
            ),
        }
        from autoshift.solver.holiday import holiday_expressions

        if set(self.goals) & {"HOLIDAY_FAIR", "HOLIDAY_KEEP"}:
            self.expressions.update(
                holiday_expressions(
                    self.model, self.assignments, self.ctx, self.reference
                )
            )
        if "ANNOUNCED_KEEP" in self.goals:
            self.expressions["ANNOUNCED_KEEP"] = sum(
                1 - self.assignments.get((d, i, c), 0)
                for d in self.announced
                for i, c in self.original[d].items()
            )
        from autoshift.solver.objective_registry import extend_objectives

        self.optional_scores, self.extra_scales = extend_objectives(
            self.model,
            self.assignments,
            self.local,
            self.inputs,
            self.goals,
            self.expressions,
            resource_counts(self.local, self.base_local),
        )

    def extra_scores(self, roster):
        scores = self.optional_scores(roster)
        if "ANNOUNCED_KEEP" in self.goals:
            scores["ANNOUNCED_KEEP"] = announced_changes(
                self.original, roster, self.announced
            )
        return scores

    def allocations(self, solver):
        return {
            m: {
                i: solver.Value(self.live["allocation"][m, i]) for i in self.plan["ids"]
            }
            for m in self.plan["future"]
        }

    def check(self, solver, roster, checked_expressions=None):
        full = {**self.reference, **roster}
        if not validate(
            self.ctx, full, locked_cells=fixed_cells(self.ctx, self.reference)
        ).valid:
            raise ValueError("Full-year Validator rejected live repair")
        audit_gate(
            self.ctx,
            full,
            self.local.start,
            self.tasks,
            self.gate,
            self.allocations(solver),
        )
        actual = score_candidate(
            self.ctx,
            self.reference,
            full,
            self.plan,
            self.allocations(solver),
            annual_band=self.year_band,
            work_band=self.month_band,
            window_days=self.options.window_days,
            profile=self.profile,
            use_limits=self.options.planning_use_limits,
            fairness=self.fairness,
        )
        actual["scores"].update(self.extra_scores(roster))
        for n, e in (
            self.expressions if checked_expressions is None else checked_expressions
        ).items():
            compiled = e if isinstance(e, int) else solver.Value(e)
            if compiled != actual["scores"][n]:
                raise ValueError(
                    f"Independent metric parity: {n}: {compiled} != {actual['scores'][n]}"
                )
        for m in self.plan["future"]:
            for i in self.plan["ids"]:
                ledger = actual["forecast"]["ledger"][m][i]
                if solver.Value(self.live["earned"][m, i]) != ledger["earned_forecast"]:
                    raise ValueError("Earned OT differs from live roster")
                if solver.Value(self.live["closing"][m, i]) != ledger["closing"]:
                    raise ValueError("OT balance conservation failed")

    def admissible_seed(self, roster):
        check_seed(
            self.local,
            roster,
            self.assignments,
            minimum_as_exact=False,
            ceilings=self.base_local,
        )
        full = {**self.reference, **roster}
        if not validate(
            self.ctx, full, locked_cells=fixed_cells(self.ctx, self.reference)
        ).valid:
            raise ValueError("Seed violates calendar/permissions/fixed cells")
        audit_gate(
            self.ctx,
            full,
            self.local.start,
            self.tasks,
            self.gate,
            self.zero_allocation,
        )
        if self.options.max_change_fraction is not None:
            for m in self.plan["future"]:
                ds = [d for d in self.local.days if d[:7] == m]
                count = sum(
                    roster[d][i] != c for d in ds for i, c in self.original[d].items()
                )
                if count > floor(
                    self.options.max_change_fraction
                    * sum(len(self.original[d]) for d in ds)
                ):
                    raise ValueError("Seed exceeds monthly edit limit")

    def seed_scores(self, roster):
        self.scored = score_candidate(
            self.ctx,
            self.reference,
            {**self.reference, **roster},
            self.plan,
            self.zero_allocation,
            annual_band=self.year_band,
            work_band=self.month_band,
            window_days=self.options.window_days,
            profile=self.profile,
            use_limits=self.options.planning_use_limits,
            fairness=self.fairness,
        )["scores"]
        self.scored.update(self.extra_scores(roster))
        return self.scored

    def refine_seed(self):
        # The structural baseline above freezes OT entitlement, not the final
        # resource objective. Improve a separate hint on the full live model so
        # SHIFT redistribution and ADMIN quota compensation can be solved jointly.
        seed_forecast = forecast(self.ctx, {**self.reference, **self.seed}, self.plan)
        self.seed, cp_seed_report = refine_live_seed(
            self.warm_model,
            self.assignments,
            self.local,
            self.seed,
            self.warm_expr,
            locked=self.locked,
            seconds=min(
                max(0, self.seed_budget - self.seed_report["seconds"]),
                self.budget.optional(self.seed_budget),
            ),
            workers=self.options.workers,
            candidate_check=lambda solver, roster: self.check(
                solver, roster, self.warm_expr
            ),
            order=self.goals,
            seed_excess=seed_forecast["scores"]["EXCESS"],
            log=self.options.log,
        )
        self.seed_report["live_refinement"] = cp_seed_report
        self.seed_report["total_seconds"] = self.seed_report[
            "seconds"
        ] + cp_seed_report.get("seconds", 0)

    def choose_seed(self):
        # A warm-start objective is a search aid, not a replacement for public ORDER.
        # In particular, a zero-holiday-error reference must not be discarded for
        # an OT-relief hint with worse holiday fairness when HOLIDAY_FAIR is first.
        from autoshift.seeds.seed_selection import select_seed

        self.zero_allocation = {
            m: dict.fromkeys(self.plan["ids"], 0) for m in self.plan["future"]
        }

        self.seed, selection = select_seed(
            [
                ("ORIGINAL_REFERENCE", self.original),
                ("POLICY_REPAIR", self.policy_seed),
                ("STRUCTURAL_BASELINE", self.base_local),
                ("OT_WARM_START", self.seed),
            ],
            self.goals,
            admissible=self.admissible_seed,
            evaluate=self.seed_scores,
        )
        self.seed_report["selection"] = selection
        self.options.log(
            {
                "phase": "MAIN_SEED_SELECTION",
                "selected": selection["selected"],
                "order": selection["order"],
                "vector": selection["selected_vector"],
            }
        )

    def optimize(self):
        # During pinned HARD only, choose consistent low planning credit. No roster
        # priority is changed; the first public objective replaces this objective.
        self.model.Minimize(self.expressions["EXCESS"])
        if self.goals and self.goals[0] == "EXCESS":
            # Re-verifying the roster leaves planning-credit variables free.
            # Preserve its independently feasible zero-allocation EXCESS as well,
            # so an arbitrary HARD allocation cannot worsen the primary incumbent.
            seed_ceiling = forecast(
                self.ctx, {**self.reference, **self.seed}, self.plan
            )["scores"]["EXCESS"]
            self.model.Add(self.expressions["EXCESS"] <= seed_ceiling)
            self.seed_report["main_excess_ceiling_minutes"] = seed_ceiling

        # Resource tiers may improve at the expense of edits. Once EDIT_COUNT is reached,
        # lower tiers cannot increase it, ADMIN count, excess or annual-band error.
        from autoshift.solver.objective_registry import validate_selection

        validate_selection(self.goals, self.expressions)
        self.solved = solve_prepared(
            self.local,
            self.model,
            self.assignments,
            self.expressions,
            self.goals,
            scales={
                **fairness_scales(self.goals, self.fair_scale),
                **self.extra_scales,
            },
            time_limit=self.budget.reserve(min(8, self.options.time_limit * 0.1)),
            workers=self.options.workers,
            locked_cells=self.locked,
            initial_schedule=self.seed,
            stage_time_limit=self.options.stage_seconds,
            verify_seed=True,
            tighten=True,
            continue_on_feasible=True,
            candidate_check=self.check,
            lower_bounds={n: 0 for n in self.goals if n != "REST_WEEKEND"},
            on_stage=self.options.log,
            solver_parameters={"cp_model_presolve": False},
            hint_all_variables=True,
        )
        if self.solved.schedule is None or self.solved.status in (
            "MODEL_ERROR",
            "MODEL_INVALID",
            "VALIDATION_FAILED",
            "INFEASIBLE",
        ):
            raise ValueError(f"8.6: {self.solved.status}: {self.solved.message}")

    def reconcile(self):
        # solve_prepared does not expose the last auxiliary variables. Re-solve the
        # final fixed roster for a bounded, consistent monthly planning allocation.
        from ortools.sat.python import cp_model

        for (d, i, c), v in self.assignments.items():
            self.model.Add(v == int(self.solved.schedule[d][i] == c))
        self.solver = None
        self.reconciliation = []
        for name in ("OT_CARRY",):
            self.model.Minimize(self.expressions[name])
            trial = cp_model.CpSolver()
            trial.parameters.max_time_in_seconds = min(
                self.budget.remaining(), max(2, self.options.stage_seconds)
            )
            trial.parameters.num_search_workers = self.options.workers
            trial.parameters.cp_model_presolve = False
            code = trial.Solve(self.model)
            row = {
                "name": name,
                "status": trial.StatusName(code),
                "seconds": trial.WallTime(),
            }
            if code in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                self.solver = trial
                row["value"] = trial.Value(self.expressions[name])
                self.model.Add(self.expressions[name] <= row["value"])
            self.reconciliation.append(row)
        if self.solver is None:
            raise ValueError(
                "Final fixed-roster OT reconciliation timed out; no successful result exported"
            )
        self.check(self.solver, self.solved.schedule)
        self.allocation = self.allocations(self.solver)

    def audit(self):
        self.schedule = {**deepcopy(self.reference), **self.solved.schedule}
        if any(self.schedule[d] != self.reference[d] for d in self.history):
            raise ValueError("Past changed")
        self.scored = score_candidate(
            self.ctx,
            self.reference,
            self.schedule,
            self.plan,
            self.allocation,
            annual_band=self.year_band,
            work_band=self.month_band,
            window_days=self.options.window_days,
            profile=self.profile,
            use_limits=self.options.planning_use_limits,
            fairness=self.fairness,
        )
        self.scored["scores"].update(self.extra_scores(self.solved.schedule))
        zeros = {m: dict.fromkeys(self.plan["ids"], 0) for m in self.plan["future"]}
        self.baseline = score_candidate(
            self.ctx,
            self.reference,
            self.reference,
            self.plan,
            zeros,
            annual_band=self.year_band,
            work_band=self.month_band,
            window_days=self.options.window_days,
            profile=self.profile,
            fairness=self.fairness,
        )
        self.baseline["scores"].update(self.extra_scores(self.original))
        # Reference work and exact final projections, not detached allocation targets.
        self.plan.update(
            allocation_mode="LIVE_OT_FORECAST",
            allocation=self.allocation,
            targets={
                m: {
                    i: self.solver.Value(self.live["work"][m, i])
                    for i in self.plan["ids"]
                }
                for m in self.plan["future"]
            },
            shift_targets={
                m: {
                    i: {
                        c: self.solver.Value(self.live["counts"][m, i, c])
                        for c in SHIFTS
                    }
                    for i in self.plan["ids"]
                }
                for m in self.plan["future"]
            },
            admin_targets={
                m: sum(
                    self.ctx.staff[d][i]["role"] == "ADMIN" and c in SHIFTS
                    for d in self.local.days
                    if d[:7] == m
                    for i, c in self.schedule[d].items()
                )
                for m in self.plan["future"]
            },
        )
        from autoshift.solver.objective_registry import unmet_targets

        self.residual = unmet_targets(self.scored["scores"], self.public_order)
        self.validation = validate(
            self.ctx, self.schedule, locked_cells=fixed_cells(self.ctx, self.reference)
        ).to_dict()

    def report(self):
        return {
            "context": self.ctx.to_dict(),
            "version": VERSION,
            "order": list(self.public_order),
            "status": outcome(self.scored["scores"], self.public_order),
            "solver_status": self.solved.status,
            "message": self.solved.message,
            "plan": self.plan,
            "reference": deepcopy(self.reference),
            "schedule": self.schedule,
            "baseline": self.baseline,
            "result": self.scored,
            "validation": self.validation,
            "changes": changes(self.ctx, self.reference, self.schedule),
            "stages": self.solved.stages,
            "reconciliation_stages": self.reconciliation,
            "seed_report": self.seed_report,
            "structural_baseline": self.base_report,
            "admin_policy_repair": self.policy_repair,
            "ot_baseline_schedule": self.base_full,
            "annual_ot_gate": audit_gate(
                self.ctx,
                self.schedule,
                self.local.start,
                self.tasks,
                self.gate,
                self.allocation,
            ),
            "residual": self.residual,
            "metrics": calculate_metrics(
                self.ctx,
                self.schedule,
                resources=resource_counts(self.ctx, self.schedule),
            ),
            "settings": {
                "annual_band": self.options.annual_band,
                "work_band": self.options.work_band,
                "window_days": self.options.window_days,
                "max_change_fraction": self.options.max_change_fraction,
                "planning_use_limits": self.options.planning_use_limits,
                "participation_scale": self.fair_scale,
                "fairness_policy": "quota-weighted active-day Q; permission-based nights; normalized day-shift mix; personal bands",
                "annual_ot_policy": "annual surplus before OT relief; no next-year settlement",
                "opening_balance_source": (
                    "explicit"
                    if self.options.opening_ot_minutes is not None
                    else "demo assumes all past OT is unused"
                ),
                "allow_shift_reassignment": self.options.allow_shift_reassignment,
                "scope": "all remaining months jointly; neighborhood optimality only",
                "fairness_capacity": "eligible employee-days, not guaranteed schedulable capacity",
            },
            "database_written": False,
            "elapsed_seconds": monotonic() - self.started,
        }
