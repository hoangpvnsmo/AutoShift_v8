"""End-to-end 2027 staffing change. Each run uses an isolated temporary DB."""

import argparse
import json
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from run_web_pipeline import checked

from autoshift.rules import validate
from autoshift.snapshots import snapshot_from_data
from autoshift_web.api import create_app
from autoshift_web.config import defaults

FIRST = "2027-07-01"
YEAR = "/api/years/2027"
MONTH = "/api/months/2027-07"


def verify(snapshot, original, count):
    ctx, roster = snapshot_from_data(snapshot, year=2027)
    assert validate(ctx, roster).valid and len(roster) == 365
    admin = {str(s): 0 for s in (1, 2, 3)}
    totals = {i: [0, 0] for i in range(1, count + 1)}
    for day, row in roster.items():
        future = day >= FIRST
        if not future:
            assert row == original[day], day
        assert sum(p["role"] == "SHIFT" for p in ctx.staff[day].values()) == (
            count if future else 13
        )
        for s in admin:
            ids = [i for i, c in row.items() if c == s]
            expected = (
                4 if future else sum(code == s for code in original[day].values())
            )
            assert len(ids) == expected, (day, s, len(ids))
            assert any(ctx.staff[day][i]["leader"] for i in ids)
            if future:
                assert ctx.demands[day][int(s)]["exact_staff"] == 4
                for i in ids:
                    if ctx.staff[day][i]["role"] == "ADMIN":
                        admin[s] += 1
                    else:
                        totals[i][0] += 1
                        totals[i][1] += int(s == "1")
    assert sum(admin.values()) + sum(v[0] for v in totals.values()) == 2208
    return dict(
        admin=admin,
        shift_counts_and_nights=totals,
        verified_shifts=1095,
        unchanged_days=181,
    )


def run(c, output, count, resume, shift_only):
    output.mkdir(exist_ok=True, parents=True)
    profile = checked(
        c.post(
            "/api/auth/setup",
            json=dict(name="Demo", username="demo", password="demo-temporary-pass"),
        )
    )
    c.headers["x-csrf-token"] = profile["csrf"]
    raw = (ROOT / "data/annual_runs/demo_2027/annual_seed.json").read_bytes()
    _, original = snapshot_from_data(json.loads(raw), year=2027)
    start = (output / (resume + ".json")).read_bytes() if resume else raw
    checked(c.post(YEAR + "/snapshot", content=start))
    if not resume:
        for i in range(14, count + 1):
            checked(
                c.post(
                    YEAR + "/personnel",
                    json=dict(
                        employee_id=i,
                        name=f"Demo {i}",
                        effective_from=FIRST,
                        role="SHIFT",
                        leader=False,
                        can_night=True,
                        can_morning=True,
                        can_afternoon=True,
                        admin_support=False,
                        admin_holiday_support=False,
                    ),
                )
            )
        if shift_only:
            for i in range(17, 22):
                checked(
                    c.post(
                        YEAR + "/personnel",
                        json=dict(
                            employee_id=i,
                            name=f"Demo {i}",
                            role="ADMIN",
                            effective_from=FIRST,
                            leader=False,
                            can_night=False,
                            can_morning=False,
                            can_afternoon=False,
                            admin_support=False,
                            admin_holiday_support=False,
                        ),
                    )
                )
    steps = [
        (
            "replan",
            dict(effective_from=FIRST, staff_per_shift=4),
            dict(hard_seconds=50, warm_start_seconds=8, ot_seed_seconds=4),
        ),
        ("year_balance", dict(start_month=7), dict(seed_seconds=6)),
        ("repair", dict(month="2027-07"), dict(hard_seconds=20)),
    ]
    for workflow, options, extra in steps:
        if resume:
            if resume == workflow:
                resume = None
            continue
        before = checked(c.get(YEAR + "/snapshot"))["schedule"]
        if workflow == "repair":
            day = "2027-07-15"
            emp = next(
                i
                for i in range(count, 0, -1)
                if before[day].get(str(i)) in ("1", "2", "3")
            )
            registration = dict(day=day, employee_id=emp, code="BKD")
            print("Mandatory change", registration, before[day][str(emp)])
            checked(c.post(MONTH + "/registrations", json=registration))
        cfg = defaults(workflow)
        cfg["parameters"].update(time_limit=190, stage_seconds=5, workers=4, **extra)
        checked(c.put("/api/config/" + workflow, json=cfg))
        path = "/api/jobs"
        jid = checked(c.post(path, json=dict(workflow=workflow, year=2027, **options)))[
            "id"
        ]
        path += f"/{jid}"
        print("Starting", workflow, time.strftime("%H:%M:%S"))
        for t in range(320):
            row = checked(c.get(path))
            if t % 15 == 0:
                print(t, row["log"][-140:])
            if row["status"] not in ("running", "queued"):
                break
            time.sleep(1)
        (output / (workflow + ".log")).write_text(row["log"], encoding="utf-8")
        assert row["status"] == "succeeded", row["log"][-1100:]
        if workflow == "repair":
            checked(
                c.post(
                    MONTH + "/action", json=dict(action="preview", expected_job_id=jid)
                )
            )
        else:
            checked(c.post(path + "/apply"))
        snapshot = checked(c.get(YEAR + "/snapshot"))
        summary = verify(snapshot, original, count)
        if shift_only:
            assert not sum(summary["admin"].values())
        if workflow == "repair":
            assert snapshot["schedule"][day][str(emp)] == "BKD"
            assert all(
                snapshot["schedule"][d] == r
                for d, r in before.items()
                if not d.startswith("2027-07")
            )
            summary["registration"] = registration
        report = row["report"]
        summary.update(report=report)
        print(
            workflow,
            report["target_status"],
            report["solver_status"],
            report["changed_cells"],
            report["residual"],
            summary["admin"],
            time.strftime("%H:%M:%S"),
        )
        for key, value in [(workflow, snapshot), (workflow + "_report", summary)]:
            (output / (key + ".json")).write_text(
                json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8"
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, choices=(13, 16), default=16)
    parser.add_argument("--resume", choices=("replan", "year_balance"))
    parser.add_argument(
        "--shift-only",
        action="store_true",
        help="Disable ADMIN support in the last six months.",
    )
    args = parser.parse_args()
    suffix = "_shift_only" if args.shift_only else ""
    with (
        TemporaryDirectory() as temp,
        TestClient(create_app(Path(temp) / "midyear.db", bootstrap=False)) as client,
    ):
        run(
            client,
            ROOT / f"data/validation/midyear_{args.count}{suffix}",
            args.count,
            args.resume,
            args.shift_only,
        )
