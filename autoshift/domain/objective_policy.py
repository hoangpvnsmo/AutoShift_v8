"""8.6: edit ORDER here to experiment. Earlier goals protect their achieved score.

STABILITY expands into three ordered substeps (count, cluster, daily). These are
not weighted sums. Work and night tolerances are arguments to each runner.
Core/month and year scopes remain separate so users can reorder them.
"""

from autoshift.domain.overtime import WORKDAY_MINUTES

FRESH_ORDER = (
    "HOLIDAY_FAIR",
    "NIGHT_MONTH",
    "O01",
    "WORK_MONTH",
    "ADMIN_USE",
    "ADMIN_FAIR",
)
ANNUAL_ORDER = (
    "HOLIDAY_FAIR",
    "NIGHT_YEAR",
    "NIGHT_MONTH",
    "O01",
    "OT_PLAN_EXCESS",
    "WORK_YEAR",
    "WORK_MONTH",
    "ADMIN_USE",
    "ADMIN_FAIR",
    "REST_ISOLATED",
    "REST_WEEKEND",
    "ROTATION",
    "WEEKEND_FAIR",
)
YEAR_BALANCE_ORDER = (
    "HOLIDAY_FAIR",
    "NIGHT_YEAR",
    "NIGHT_MONTH",
    "EXCESS",
    "WORK_YEAR",
    "WORK_MONTH",
    "ADMIN_USE",
    "ADMIN_FAIR",
    "STABILITY",
)
REPLAN_ORDER = (
    "HOLIDAY_FAIR",
    "NIGHT_YEAR",
    "NIGHT_MONTH",
    "EXCESS",
    "WORK_YEAR",
    "WORK_MONTH",
    "ADMIN_USE",
    "ADMIN_FAIR",
    "STABILITY",
)
REPAIR_ORDER = (
    "HOLIDAY_KEEP",
    "NIGHT_MONTH",
    "WORK_MONTH",
    "ADMIN_USE",
    "STABILITY",
    "ADMIN_FAIR",
)
TET_REPAIR_ORDER = (
    "TET_CORE_FAIR",
    "HOLIDAY_FAIR",
    "NIGHT_MONTH",
    "WORK_MONTH",
    "ADMIN_USE",
    "STABILITY",
    "ADMIN_FAIR",
)
STABILITY_STEPS = ("EDIT_COUNT", "EDIT_CLUSTER", "EDIT_DAILY")


def expand_order(order):
    """Expand an explicit composite while keeping a single public ORDER."""
    if any(not isinstance(n, str) for n in order):
        raise ValueError("Objective identifiers must be strings")
    if len(set(order)) != len(order):
        raise ValueError("ORDER contains duplicate goals")
    result = tuple(
        step
        for name in order
        for step in (STABILITY_STEPS if name == "STABILITY" else (name,))
    )
    if len(set(result)) != len(result):
        raise ValueError("ORDER repeats a STABILITY component")
    return result


def fairness_scales(names, scale):
    work = {"WORK_YEAR", "WORK_YEAR_ERROR"}
    counts = {
        "NIGHT_YEAR",
        "NIGHT_YEAR_ERROR",
        "NIGHT_MONTH",
        "NIGHT_MONTH_ERROR",
        "WORK_MONTH",
        "MIX_YEAR",
        "MIX_MONTH",
        "MONTH_BAND_PEAK",
        "MONTH_BAND_TOTAL",
    }
    return {
        n: 1000
        if n == "ADMIN_FAIR"
        else WORKDAY_MINUTES * scale
        if n in work
        else scale
        if n in counts
        else WORKDAY_MINUTES
        if n in {"EXCESS", "YEAR_EXCESS", "MONTH_EXCESS", "OT_CARRY"}
        else 1
        for n in names
    }


def supported_order(order, supported):
    """A hint may implement a subset but may never reorder the selected goals."""
    return tuple(name for name in expand_order(order) if name in supported)


def announced_changes(reference, schedule, announced):
    return sum(
        schedule[day].get(i, "OFF") != code
        for day in announced
        for i, code in reference[day].items()
    )
