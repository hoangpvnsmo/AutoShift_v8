"""8.6 ANNUAL: sequential live monthly models with cumulative fairness."""

from datetime import date
from time import monotonic

from autoshift.domain.objective_policy import ANNUAL_ORDER, expand_order
from autoshift.metrics import calculate_metrics
from autoshift.metrics.planning import annual_targets
from autoshift.rules import validate
from autoshift.rules.admin_policy import activate_admin_policy
from autoshift.solver.inputs import prepare

from .fresh import run_fresh
from .scope import block_context, event_blocks, month_context, prefix_context

__all__ = [
    "run_annual",
    "month_context",
    "block_context",
    "event_blocks",
    "prefix_context",
]


def run_annual(
    ctx,
    *,
    month_time_limit=240,
    stage_time_limit=20,
    workers=4,
    on_stage=None,
    on_month=None,
    monthly_shift_relief=1,
    order=None,
    work_band=1,
    night_band=0,
    year_work_band=1,
    year_night_band=1,
):
    """Produce annual_seed.json content. Every month must complete and validate."""
    y = date.fromisoformat(ctx.start).year
    months = [f"{y}-{m:02d}" for m in range(1, 13)]
    if (
        ctx.start != f"{y}-01-01"
        or ctx.end != f"{y}-12-31"
        or sorted(ctx.months) != months
    ):
        raise ValueError("ANNUAL requires one complete calendar year")
    if (
        ctx.reference
        or ctx.reference_versions
        or any(
            c.get("v1_approved_at")
            or any(c.get(k) is not None for k in ("v0_id", "v1_id", "v2_id"))
            for c in ctx.months.values()
        )
    ):
        raise ValueError("ANNUAL cannot replace an existing or approved schedule")
    selected = tuple(ANNUAL_ORDER if order is None else order)
    from autoshift.solver.objective_registry import validate_public_order

    validate_public_order(selected)
    ctx = activate_admin_policy(ctx, ctx.start)
    targets = annual_targets(ctx, monthly_shift_relief)
    prepare(ctx)
    started = monotonic()
    schedule, resources, reports = {}, {}, {}

    def result(status, message, failed_month=None, failed_report=None):
        return dict(
            version="8.6",
            context=ctx.to_dict(),
            status=status,
            message=message,
            year=y,
            failed_month=failed_month,
            failed_report=failed_report,
            completed_months=list(reports),
            monthly_reports=reports,
            schedule=schedule if status == "SEED_READY" else None,
            partial_schedule=None if status == "SEED_READY" else schedule,
            resources=resources,
            order=list(selected),
            database_written=False,
            planning={
                "policy": "EXPLICIT_MONTHLY_BASIC_RELIEF",
                "monthly_shift_relief": monthly_shift_relief,
                "targets": targets,
                "standard_work_unchanged": True,
                "forecast_only": True,
            },
            elapsed_seconds=monotonic() - started,
        )

    for block in event_blocks(ctx):
        local = block_context(ctx, block, schedule)
        prefix = prefix_context(ctx, local.end)
        label = "+".join(block)
        if on_month:
            on_month(label, "START", None)
        try:
            monthly = run_fresh(
                local,
                time_limit=month_time_limit,
                stage_time_limit=stage_time_limit,
                workers=workers,
                order=selected,
                planning_targets={m: targets[m] for m in block},
                full_ctx=prefix,
                history=schedule,
                allow_event_block=len(block) > 1,
                work_band=work_band,
                night_band=night_band,
                year_work_band=year_work_band,
                year_night_band=year_night_band,
                on_stage=(lambda row: on_stage(label, "MAIN", row))
                if on_stage
                else None,
            )
        except (ValueError, RuntimeError) as exc:
            return result("MONTH_FAILED", str(exc), label)
        if monthly.get("schedule") is None or monthly["status"] not in (
            "FEASIBLE",
            "OPTIMAL",
        ):
            return result("MONTH_FAILED", monthly["message"], label, monthly)
        if tuple(monthly["attempted_stages"]) != expand_order(selected):
            return result(
                "MONTH_INCOMPLETE",
                "Increase monthly time budget; a stage did not complete",
                label,
                monthly,
            )
        schedule.update(monthly["schedule"])
        resources.update(monthly["resources"])
        for m in block:
            reports[m] = dict(
                order=list(selected),
                stages=monthly["stages"],
                block=block,
                elapsed_seconds=monthly["elapsed_seconds"],
                schedule={
                    d: row for d, row in monthly["schedule"].items() if d[:7] == m
                },
            )
        if on_month:
            on_month(label, "DONE", monthly)
    check = validate(ctx, schedule)
    if not check.valid:
        return result("VALIDATION_FAILED", str(check.to_dict()))
    out = result(
        "SEED_READY", "Validated complete annual seed; no approval or database write"
    )
    out.update(
        validation=check.to_dict(),
        metrics=calculate_metrics(ctx, schedule, planning_targets=targets),
    )
    return out
