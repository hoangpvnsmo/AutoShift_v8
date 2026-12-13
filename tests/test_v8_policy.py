"""Public ORDER contracts, independent of web UI and time-based optimality."""

from pathlib import Path

import pytest

from autoshift.domain.options import RepairOptions
from autoshift.domain.schedule import changed_cells
from autoshift.metrics.replan_scores import InsufficientMonthlyOT
from autoshift.rules.demo import example
from autoshift.rules import validate
from autoshift.seeds.seed_selection import select_seed
from autoshift.snapshots import load_snapshot
from autoshift.solver import solve
from autoshift.solver.budget import TimeBudget
from autoshift.solver.constraints import build_model
from autoshift.solver.engine import solve_prepared
from autoshift.workflows.repair import run_repair
from autoshift.workflows.replan import run_replan
from autoshift_web.run_report import stage_rows

FIXTURE = Path(__file__).parent / "fixtures/january_valid.json"


def quiet(_):
    pass


def test_off_on_staff_change_is_not_an_edit():
    assert list(
        changed_cells({"d": {1: "OFF", 2: "2"}}, {"d": {3: "OFF", 4: "3"}})
    ) == [("d", 2), ("d", 4)]


@pytest.mark.parametrize("code", ["CT", "DT", "BKD", "1"])
def test_calendar_valid_but_incompatible_seed_has_actionable_error(code):
    ctx, _ = example()
    roster = solve(ctx).schedule
    person = next(
        i
        for i, c in roster[ctx.start].items()
        if c == "OFF" and ctx.staff[ctx.start][i]["role"] == "SHIFT"
    )
    roster[ctx.start][person] = code
    assert validate(ctx, roster).valid
    with pytest.raises(ValueError, match="Seed"):
        solve(ctx, initial_schedule=roster)


def test_candidate_with_insufficient_monthly_ot_is_skipped():
    def evaluate(row):
        if row["blocked"]:
            raise InsufficientMonthlyOT("Unavailable in April")
        return {"WORK_MONTH": 1}

    _, report = select_seed(
        [("old", {"blocked": True}), ("new", {"blocked": False})],
        ("WORK_MONTH",),
        admissible=quiet,
        evaluate=evaluate,
    )
    assert report["selected"] == "new"
    with pytest.raises(ValueError, match="scoring mismatch"):
        select_seed(
            [("bad", {})],
            ("WORK_MONTH",),
            admissible=quiet,
            evaluate=lambda row: (_ for _ in ()).throw(ValueError("scoring mismatch")),
        )


def test_timeout_and_skipped_stages_have_distinct_outcomes():
    ctx, _ = example()
    m, x, _ = build_model(ctx)
    s = solve(ctx).schedule
    cost = sum(1 - x[d, i, c] for d, row in s.items() for i, c in row.items())
    result = solve_prepared(
        ctx,
        m,
        x,
        {"EDIT_COUNT": cost},
        ("EDIT_COUNT",),
        scales={"EDIT_COUNT": 1},
        time_limit=10,
        workers=1,
        initial_schedule=s,
        verify_seed=True,
        tighten=True,
        stage_time_limits={"EDIT_COUNT": 0.000001},
    )
    rows = list(stage_rows(["STABILITY"], result.stages, {}))
    assert result.schedule == s and result.status == "FEASIBLE"
    assert [r["status"] for r in rows] == [
        "TIMEOUT_WITH_INCUMBENT",
        "NOT_RUN",
        "NOT_RUN",
    ]
    assert rows[0]["before"] == rows[0]["after"] == 0


def test_budget_reserves_remaining_priorities():
    b = TimeBudget(60)
    assert b.stage(60, 5) < b.stage(60, 1)
    assert b.stage(5, 2) <= 5
    assert b.optional(100) <= 20


@pytest.mark.parametrize(
    "order,mandatory,expected",
    [
        (("PREFERENCES",), False, (0, 2)),
        (("STABILITY", "PREFERENCES"), True, (1, 2)),
        (("PREFERENCES", "STABILITY"), True, (0, 4)),
    ],
)
def test_order_controls_real_tradeoff_and_unselected_bands_are_not_failures(
    order, mandatory, expected
):
    ctx, r = load_snapshot(FIXTURE, full_year=False)
    ctx.requests.append(
        dict(
            id=12345,
            day="2027-01-11",
            employee_id=1,
            kind="PREFER",
            status="APPROVED",
            code="OFF",
            weight=1,
        )
    )
    options = RepairOptions(
        month="2027-01",
        changes=[dict(day=ctx.start, employee_id=7, code="BKD")] if mandatory else [],
        as_of="2026-12-20T09:00:00+07:00",
        order=order,
        workers=1,
        stage_seconds=5,
        hard_seconds=8,
        time_limit=40,
        log=quiet,
    )
    out = run_repair(ctx, r, options=options)
    assert out["validation"]["valid"]
    assert out["status"] == "VALIDATED" and not out["residual"]
    scores = out["result"]["scores"]
    assert (scores["PREFERENCES"], scores["EDIT_COUNT"]) == expected
    assert all("initial_value" in s for s in out["main_stages"] if s["name"] != "HARD")


def test_ot_eligibility_precedes_seed_and_order():
    ctx, r = load_snapshot(FIXTURE, full_year=False)
    change = dict(
        employee_id=999,
        name="TEST",
        role="SHIFT",
        leader=False,
        can_night=True,
        can_morning=True,
        can_afternoon=True,
    )
    results = []
    for seconds, order in [
        (0, ("STABILITY", "WORK_MONTH")),
        (3, ("WORK_MONTH", "STABILITY")),
    ]:
        a = run_replan(
            ctx,
            r,
            effective_from=ctx.start,
            changes=[change],
            workers=1,
            planned_ot_use={"2027-01": {4: 300}},
            opening_ot_minutes={4: 500},
            time_limit=36,
            stage_seconds=2,
            hard_seconds=5,
            warm_start_seconds=seconds,
            ot_seed_seconds=0,
            log=quiet,
            order=order,
        )
        assert (
            a["validation"]["valid"]
            and a["annual_ot_gate"]["people"][4]["allocated_minutes"] == 300
        )
        results.append(a)
    assert results[0]["ot_baseline_schedule"] == results[1]["ot_baseline_schedule"]
    assert (
        results[0]["annual_ot_gate"]["people"][4]["eligible_relief_minutes"]
        == results[1]["annual_ot_gate"]["people"][4]["eligible_relief_minutes"]
    )
