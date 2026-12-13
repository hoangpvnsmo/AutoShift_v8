"""Independent annual/work, ADMIN, edit-density and OT ledger scoring."""

from fractions import Fraction

from autoshift.domain.overtime import SHIFT_MINUTES, WORKDAY_MINUTES
from autoshift.metrics.admin_support import score_support
from autoshift.metrics.annual_ot_gate import annual_rows
from autoshift.metrics.change_density import score_density
from autoshift.metrics.credit import WORK
from autoshift.rules.definitions import SHIFTS

from .excess import score_excess
from .participation import annual_scores


class InsufficientMonthlyOT(ValueError):
    """A schedule can be legal on the calendar but cannot fund this plan."""


def independent_scores(
    ctx,
    reference,
    schedule,
    cut,
    tasks,
    rows,
    scale,
    profile,
    edit_ref,
    announced,
    window,
    plans,
    opening,
):
    fair = annual_scores(ctx, schedule, tasks, rows, scale)
    work_dev = fair["work_deviation_scaled"]
    night_dev = fair["night_deviation_scaled"]
    mix_dev = fair["mix_deviation_scaled"]
    duty = fair["duty"]
    ledger = {}
    excess = admin = 0
    monthly_inputs = {}
    carry = {}
    for m in sorted({d[:7] for d in ctx.days if d >= cut}):
        ds = [d for d in ctx.days if d[:7] == m]
        for i in {
            i for d in ds for i, p in ctx.staff[d].items() if p["role"] != "INACTIVE"
        }:
            role = ctx.staff[ds[0]][i]["role"]
            basic = sum(schedule[d].get(i) in WORK[role] for d in ds)
            use = plans.get(m, {}).get(i, 0)
            if role == "SHIFT":
                monthly_inputs[m, i] = (
                    WORKDAY_MINUTES * basic + use,
                    WORKDAY_MINUTES * ctx.standard_work[m][i],
                )
            admin += (
                sum(schedule[d].get(i) in SHIFTS for d in ds if d not in ctx.holidays)
                if role == "ADMIN"
                else 0
            )
    all_ids = set(ctx.employees)
    for i in all_ids:
        initial = sum(
            SHIFT_MINUTES.get(schedule[d].get(i), 0) + tasks[d].get(i, 0)
            for d in ctx.days
            if d < cut and ctx.staff[d].get(i, {}).get("role") == "SHIFT"
        )
        balance = opening.get(i, initial)
        start_balance = balance
        ledger[i] = []
        for m in sorted({d[:7] for d in ctx.days if d >= cut}):
            ds = [d for d in ctx.days if d[:7] == m]
            value = sum(
                SHIFT_MINUTES.get(schedule[d].get(i), 0) + tasks[d].get(i, 0)
                for d in ds
                if ctx.staff[d].get(i, {}).get("role") == "SHIFT"
            )
            use = plans.get(m, {}).get(i, 0)
            if use > balance:
                raise InsufficientMonthlyOT(f"OT unavailable until next month: {m}/{i}")
            ledger[i].append(
                {
                    "month": m,
                    "opening": balance,
                    "earned_forecast": value,
                    "planned_use": use,
                    "closing": balance + value - use,
                }
            )
            balance += value - use
        if initial or balance or i in rows:
            carry[i] = {
                "past_ot_minutes": initial,
                "opening_minutes": start_balance,
                "closing_minutes": balance,
            }
    effective = {
        d: {i: schedule[d].get(i, "ABSENT") for i in row} for d, row in edit_ref.items()
    }
    density = score_density(edit_ref, effective, list(edit_ref), window)
    a = score_support(ctx, schedule, profile=profile)
    scores = {
        "EXCESS": excess,
        "ADMIN_USE": admin,
        "ANNOUNCED_KEEP": sum(
            v != effective[d][i]
            for d, row in edit_ref.items()
            if d in announced
            for i, v in row.items()
        ),
        **{k: density[k] for k in ("EDIT_COUNT", "EDIT_CLUSTER", "EDIT_DAILY")},
        **{
            k: a[k]
            for k in (
                "ADMIN_FAIR",
                "ADMIN_YEAR_ERROR",
                "ADMIN_MONTH_ERROR",
                "ADMIN_NIGHT_ERROR",
            )
        },
        "WORK_YEAR_ERROR": sum(abs(v) for v in work_dev.values()),
        "NIGHT_YEAR_ERROR": sum(abs(v) for v in night_dev.values()),
        "MIX_YEAR": sum(abs(v) for v in mix_dev.values()),
    }
    from .holiday import holiday_score

    scores.update(holiday_score(ctx, schedule, edit_ref))
    yearly = annual_rows(ctx, schedule, tasks, rows)
    scores.update(
        score_excess(
            {i: (v["total_minutes"], v["standard_minutes"]) for i, v in yearly.items()},
            monthly_inputs,
        )
    )
    return {
        "annual": yearly,
        "mix_state": fair["mix_state"],
        "scores": scores,
        "duty": duty,
        "work_deviation_scaled": work_dev,
        "night_deviation_scaled": night_dev,
        "mix_deviation_scaled": mix_dev,
        "work_deviation_minutes": {
            i: float(Fraction(v, scale)) for i, v in work_dev.items()
        },
        "night_deviation": {i: float(Fraction(v, scale)) for i, v in night_dev.items()},
        "admin": a,
        "density": density,
        "ot_ledger": ledger,
        "ot_balances": carry,
    }


from dataclasses import dataclass

from autoshift.metrics.participation_monthly import monthly_scores


@dataclass(frozen=True)
class ReplanScoring:
    ctx: object
    reference: dict
    cut: str
    tasks: dict
    rows: dict
    scale: int
    profile: dict
    edit_ref: dict
    announced: set
    window_days: int
    plans: dict
    opening: dict
    band: Fraction
    month_spec: dict
    policy: object

    def evaluate(self, roster):
        result = independent_scores(
            self.ctx,
            self.reference,
            roster,
            self.cut,
            self.tasks,
            self.rows,
            self.scale,
            self.profile,
            self.edit_ref,
            self.announced,
            self.window_days,
            self.plans,
            self.opening,
        )
        result["scores"]["WORK_YEAR"] = sum(
            max(0, abs(v) - int(self.band * self.scale))
            for v in result["work_deviation_scaled"].values()
        )
        monthly = monthly_scores(
            self.ctx,
            roster,
            self.tasks,
            self.month_spec,
            self.scale,
            self.policy,
            result["night_deviation_scaled"],
        )
        result["scores"].update(monthly["scores"])
        result["monthly"] = monthly
        return result
