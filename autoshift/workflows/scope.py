"""Local months and immutable edges for annual and repair workflows."""

from copy import deepcopy
from dataclasses import replace
from datetime import date, timedelta


def offset(day, n):
    return (date.fromisoformat(day) + timedelta(days=n)).isoformat()


def history_length(ctx):
    configs = [*ctx.months.values(), *ctx.boundary_months.values()]
    return max(
        6,
        *(
            max(
                c["rules"]["max_consecutive_nights"],
                c["rules"]["max_consecutive_shift_days"],
            )
            for c in configs
            if c is not None
        ),
    )


def month_context(ctx, month, completed, *, include_future=False):
    """Slice the already-loaded year. Only known generated days become history.

    include_future=True is for final scoring/export, not the sequential solve.
    External boundary rows always retain their original source labels.
    """
    days = [d for d in ctx.days if d[:7] == month]
    if not days:
        raise ValueError(f"Month outside annual context: {month}")
    start, end = days[0], days[-1]
    n = history_length(ctx)
    edges = [offset(start, -i) for i in range(n, 0, -1)] + [
        offset(end, i) for i in range(1, n + 1)
    ]
    boundary, staff, sources, configs = {}, {}, {}, {}
    for d in edges:
        if d in ctx.staff:
            staff[d] = ctx.staff[d]
            known = d in completed and (d < start or include_future)
            boundary[d] = completed[d] if known else {}
            sources[d] = "ANNUAL_SEED" if known else "MISSING"
            configs[d[:7]] = ctx.months[d[:7]]
        else:
            boundary[d] = ctx.boundary.get(d, {})
            staff[d] = ctx.boundary_staff.get(d, {})
            sources[d] = ctx.boundary_sources.get(d, "MISSING")
            configs[d[:7]] = ctx.boundary_months.get(d[:7])
    return deepcopy(
        replace(
            ctx,
            start=start,
            end=end,
            days=days,
            staff={d: ctx.staff[d] for d in days},
            months={month: ctx.months[month]},
            standard_work={month: ctx.standard_work[month]},
            demands={d: ctx.demands[d] for d in days},
            holidays={d: v for d, v in ctx.holidays.items() if start <= d <= end},
            requests=[r for r in ctx.requests if start <= r["day"] <= end],
            overtime_entries=[
                r for r in ctx.overtime_entries if start <= r["day"] <= end
            ],
            reference={},
            reference_versions={},
            boundary=boundary,
            boundary_staff=staff,
            boundary_months=configs,
            boundary_sources=sources,
            warnings=[
                "Final monthly scoring uses known adjacent annual days."
                if include_future
                else "Annual seed: future internal dates are unknown until solved."
            ],
        )
    )


def event_blocks(ctx):
    """Adjacent months in one holiday event must be solved together."""
    from autoshift.metrics.holiday import groups

    spans = [(min(ds)[:7], max(ds)[:7]) for ds in groups(ctx).values()]
    blocks = []
    for month in sorted(ctx.months):
        if blocks and any(a <= blocks[-1][-1] and month <= b for a, b in spans):
            blocks[-1].append(month)
        else:
            blocks.append([month])
    return blocks


def block_context(ctx, months, completed):
    from copy import deepcopy
    from dataclasses import replace

    first = month_context(ctx, months[0], completed)
    last = month_context(ctx, months[-1], completed)
    days = [d for d in ctx.days if d[:7] in months]
    boundary = {
        d: v
        for local in (first, last)
        for d, v in local.boundary.items()
        if d < days[0] or d > days[-1]
    }
    return replace(
        deepcopy(ctx),
        start=days[0],
        end=days[-1],
        days=days,
        months={m: deepcopy(ctx.months[m]) for m in months},
        standard_work={m: deepcopy(ctx.standard_work[m]) for m in months},
        staff={d: deepcopy(ctx.staff[d]) for d in days},
        demands={d: deepcopy(ctx.demands[d]) for d in days},
        holidays={d: v for d, v in ctx.holidays.items() if d in days},
        requests=[r for r in ctx.requests if r["day"] in days],
        overtime_entries=[r for r in ctx.overtime_entries if r["day"] in days],
        reference={},
        reference_versions={},
        boundary=boundary,
        boundary_staff={
            d: (first.boundary_staff if d < days[0] else last.boundary_staff)[d]
            for d in boundary
        },
        boundary_sources={
            d: (first.boundary_sources if d < days[0] else last.boundary_sources)[d]
            for d in boundary
        },
        boundary_months={**first.boundary_months, **last.boundary_months},
    )


def prefix_context(ctx, end):
    """Only completed dates and the block under solve enter cumulative targets."""
    days = [d for d in ctx.days if d <= end]
    months = {m: deepcopy(v) for m, v in ctx.months.items() if m <= end[:7]}
    return replace(
        deepcopy(ctx),
        end=end,
        days=days,
        months=months,
        staff={d: deepcopy(ctx.staff[d]) for d in days},
        demands={d: deepcopy(ctx.demands[d]) for d in days},
        standard_work={m: deepcopy(ctx.standard_work[m]) for m in months},
        holidays={d: v for d, v in ctx.holidays.items() if d in days},
        requests=[deepcopy(r) for r in ctx.requests if r["day"] in days],
        overtime_entries=[
            deepcopy(r) for r in ctx.overtime_entries if r["day"] in days
        ],
    )


def remaining_context(ctx, reference, first):
    days = [d for d in ctx.days if d >= first]
    if not days:
        raise ValueError("Empty remaining horizon")
    edge = [offset(first, -j) for j in range(history_length(ctx), 0, -1)]
    boundary = {d: deepcopy(reference[d]) for d in edge if d in reference}
    staff = {d: deepcopy(ctx.staff[d]) for d in boundary}
    sources = {d: "YEAR_BALANCE_LOCKED_HISTORY" for d in boundary}
    for d, row in ctx.boundary.items():
        if d not in ctx.days:
            boundary[d] = deepcopy(row)
            staff[d] = deepcopy(ctx.boundary_staff[d])
            sources[d] = ctx.boundary_sources[d]
    months = {m: deepcopy(v) for m, v in ctx.months.items() if m >= first[:7]}
    configs = {
        **deepcopy(ctx.boundary_months),
        **{m: deepcopy(v) for m, v in ctx.months.items() if m < first[:7]},
    }
    return replace(
        deepcopy(ctx),
        start=days[0],
        end=days[-1],
        days=days,
        staff={d: deepcopy(ctx.staff[d]) for d in days},
        months=months,
        standard_work={m: deepcopy(ctx.standard_work[m]) for m in months},
        demands={d: deepcopy(ctx.demands[d]) for d in days},
        holidays={d: v for d, v in ctx.holidays.items() if d in days},
        requests=[deepcopy(r) for r in ctx.requests if r["day"] in days],
        overtime_entries=[
            deepcopy(r) for r in ctx.overtime_entries if r["day"] in days
        ],
        reference={d: deepcopy(reference[d]) for d in days},
        reference_versions={},
        boundary=boundary,
        boundary_staff=staff,
        boundary_sources=sources,
        boundary_months=configs,
    )
