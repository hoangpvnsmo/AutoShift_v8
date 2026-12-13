"""Use an isolated 2027 demo, real HTTP routes and two worker subprocesses."""

import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from autoshift.snapshots import snapshot_from_data
from autoshift_web.api import create_app
from autoshift_web.config import defaults


def checked(response):
    assert response.is_success, response.text[:900]
    return response.json()


def exercise(c):
    profile = checked(
        c.post(
            "/api/auth/setup",
            json=dict(
                name="Pipeline", username="pipeline", password="isolated-test-only"
            ),
        )
    )
    c.headers["x-csrf-token"] = profile["csrf"]
    year = "/api/years/2027"
    raw = (ROOT / "data/annual_runs/demo_2027/annual_seed.json").read_bytes()
    checked(c.post(year + "/snapshot", content=raw))
    original = checked(c.get(year + "/snapshot"))["schedule"]
    checked(
        c.post(
            year + "/personnel",
            json=dict(
                employee_id=999,
                name="Demo new staff",
                effective_from="2027-12-01",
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
    checked(
        c.put(
            year + "/priority-inputs",
            json=dict(revision=0, announced_days=["2027-12-24"]),
        )
    )
    for workflow, options, limits in [
        (
            "replan",
            dict(effective_from="2027-12-01"),
            dict(warm_start_seconds=2, ot_seed_seconds=0, hard_seconds=6),
        ),
        ("year_balance", dict(start_month=12), dict(seed_seconds=2)),
    ]:
        config = defaults(workflow)
        config["order"] = ["ANNOUNCED_KEEP", "NIGHT_MONTH", "STABILITY"]
        config["parameters"].update(time_limit=45, stage_seconds=2, workers=2, **limits)
        checked(c.put("/api/config/" + workflow, json=config))
        jid = checked(
            c.post("/api/jobs", json=dict(workflow=workflow, year=2027, **options))
        )["id"]
        path = f"/api/jobs/{jid}"
        for _ in range(180):
            row = checked(c.get(path))
            if row["status"] not in ("queued", "running"):
                break
            time.sleep(0.5)
        assert row["status"] == "succeeded", row["log"][-1000:]
        assert row["report"]["stages"][0]["name"] == "ANNOUNCED_KEEP"
        assert checked(c.get(path + "/audit"))["inputs"]["announced_days"] == [
            "2027-12-24"
        ]
        checked(c.post(path + "/apply"))
        current = checked(c.get(year + "/snapshot"))
        ctx, roster = snapshot_from_data(current, year=2027)
        assert 999 in ctx.employees and len(roster) == 365
        for day, old in original.items():
            if day < "2027-12-01":
                now = current["schedule"][day]
                assert all(
                    now.get(i, "OFF") == old.get(i, "OFF") for i in set(now) | set(old)
                )
        print(
            workflow, "applied, audit verified, calendar validated, Jan-Nov unchanged"
        )


if __name__ == "__main__":
    with (
        TemporaryDirectory() as temp,
        TestClient(create_app(Path(temp) / "test.db", bootstrap=False)) as client,
    ):
        exercise(client)
