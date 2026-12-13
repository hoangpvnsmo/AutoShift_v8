"""Run four real solvers with reversed ORDER. Add --generate for a new annual."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from autoshift.domain.objective_policy import expand_order
from autoshift.fixtures import demo_context
from autoshift.rules import validate
from autoshift.snapshots import load_snapshot, snapshot_from_data
from autoshift.workflows.annual import run_annual
from autoshift.workflows.repair import run_repair, run_tet_repair
from autoshift.workflows.replan import run_replan
from autoshift.workflows.year_balance import run_balance
from autoshift_web.config import available_goals
from autoshift_web.run_report import run_report


def run(generate):
    if generate:
        ctx = demo_context(holidays=True, shift_count=13)
        out = run_annual(
            ctx,
            workers=4,
            month_time_limit=35,
            stage_time_limit=2,
            order=("NIGHT_MONTH", "WORK_MONTH", "HOLIDAY_FAIR"),
            on_month=lambda *a: print(a[0], a[1]),
        )
        print(out["status"], out["elapsed_seconds"], out["message"][:190])
        ctx, ref = snapshot_from_data(out, year=2027)
    else:
        ctx, ref = load_snapshot(ROOT / "data/annual_runs/demo_2027/annual_seed.json")
    assert ref and len(ref) == 365 and validate(ctx, ref).valid
    print("365 days validated")
    for name, fn in [
        ("year_balance", run_balance),
        ("replan", run_replan),
        ("repair", run_repair),
        ("tet_repair", run_tet_repair),
    ]:
        day = ctx.end if name in ["year_balance", "replan"] else ctx.start
        order = [g["id"] for g in available_goals(name)][::-1]
        opts = dict(
            time_limit=48,
            stage_seconds=1.2,
            workers=2,
            log=lambda x: None,
            order=order,
            announced_days=[day],
        )
        if name == "year_balance":
            opts.update(start_month=12, seed_seconds=4)
        if name == "replan":
            opts.update(
                effective_from=day[:7] + "-01",
                changes=[
                    dict(
                        employee_id=999,
                        name="Additional",
                        role="SHIFT",
                        leader=False,
                        can_night=True,
                        can_morning=True,
                        can_afternoon=True,
                    )
                ],
                warm_start_seconds=4,
                hard_seconds=5,
                ot_seed_seconds=1,
            )
        if "repair" in name:
            opts.update(
                month="2027-01",
                changes=[],
                as_of="2026-12-15T06:00:00+07:00",
                hard_seconds=6,
            )
        if "tet" in name:
            opts.update(core_days=[day])
        result = fn(ctx, ref, **opts)
        print(name, result["status"], result.get("solver_status"))
        assert result["schedule"] and result["validation"]["valid"]
        report = run_report(
            result,
            {"config": {"order": order, "parameters": {}}, "options": {}},
            ref,
            result["validation"],
        )
        print(
            report["changed_cells"],
            [
                (s["name"], s["status"])
                for s in report["stages"]
                if s["status"] not in ("FEASIBLE", "OPTIMAL")
            ],
        )
        assert [s["name"] for s in report["stages"]] == list(expand_order(order))
        assert all(
            s["before"] is not None and s["after"] is not None for s in report["stages"]
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--generate", action="store_true")
    run(parser.parse_args().generate)
