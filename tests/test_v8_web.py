import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_web import web as web

from autoshift_web.api import create_app
from autoshift_web.config import defaults
from autoshift_web.priority_inputs import scoped_inputs


def test_year_inputs_and_job_scope(web):
    client, app, *_ = web
    path = "/api/years/2027/priority-inputs"
    data = client.get(path).json()["data"]
    data["announced_days"] = ["2027-01-01"]
    data["preferences"] = [
        {
            "day": "2027-01-05",
            "employee_id": 1,
            "kind": "PREFER",
            "code": "OFF",
            "weight": 1,
        }
    ]
    data["planned_use"] = [{"month": "2027-01", "employee_id": 4, "minutes": 300}]
    assert client.put(path, json=data).status_code == 200
    assert client.put(path, json=data).status_code == 409
    with app.state.store.connection() as conn:
        a = scoped_inputs(
            conn, 2027, "2027-01", "repair", {}, ["ANNOUNCED_KEEP", "PREFERENCES"]
        )
        assert len(a["preferences"]) == 1 and a["announced_days"] == ["2027-01-01"]
        assert not a["planned_use"]
        b = scoped_inputs(
            conn, 2027, None, "replan", {"effective_from": "2027-01-01"}, ["STABILITY"]
        )
        assert b["planned_use"]["2027-01"][4] == 300
        with pytest.raises(ValueError, match="công bố"):
            scoped_inputs(
                conn, 2027, None, "year_balance", {"start_month": 2}, ["ANNOUNCED_KEEP"]
            )


def test_unsupported_or_missing_inputs_rejected(web):
    client, app, *_ = web
    path = "/api/years/2027/priority-inputs"
    assert (
        client.put(
            path, json={"revision": 0, "announced_days": ["2026-12-31"]}
        ).status_code
        == 400
    )
    assert (
        client.put(
            path,
            json={
                "revision": 0,
                "planned_use": [{"month": "2027-01", "employee_id": 1, "minutes": -1}],
            },
        ).status_code
        == 422
    )
    with app.state.store.connection() as conn:
        with pytest.raises(ValueError, match="nguyện vọng"):
            scoped_inputs(conn, 2027, "2027-01", "repair", {}, ["PREFERENCES"])


def test_save_and_reload_order(web):
    client, *_ = web
    data = defaults("year_balance")
    data["order"] = ["ANNOUNCED_KEEP", "STABILITY", "NIGHT_MONTH"]
    assert client.put("/api/config/year_balance", json=data).status_code == 200
    saved = client.get("/api/config").json()["workflows"]
    assert saved["year_balance"]["order"] == data["order"]
    assert saved["repair"]["parameters"]["optimize_unchanged"] is True
    assert saved["repair"]["order"] == defaults("repair")["order"]


def test_import_roundtrip_and_reject_overwrite(tmp_path):
    path = Path(__file__).parents[1] / "data/annual_runs/demo_2027/annual_seed.json"
    with TestClient(
        create_app(tmp_path / "test.db", bootstrap=False, run_workers=False)
    ) as client:
        r = client.post(
            "/api/auth/setup",
            json={
                "name": "Test",
                "username": "admin",
                "password": "temporary-test-only",
            },
        )
        client.headers["x-csrf-token"] = r.json()["csrf"]
        url = "/api/years/2027/snapshot"
        assert client.post(url, content=b"{}").status_code == 400
        raw = path.read_bytes()
        assert client.post(url, content=raw).status_code == 200
        assert client.post(url, content=raw).status_code == 409
        assert client.get(url).json()["schedule"] == json.loads(raw)["schedule"]


def test_staffing_change_is_scoped_and_preserves_source():
    from autoshift.snapshots import load_snapshot
    from autoshift.workflows.replan_inputs import apply_changes

    path = Path(__file__).parents[1] / "data/annual_runs/demo_2027/annual_seed.json"
    ctx, _ = load_snapshot(path)
    updated = apply_changes(ctx, [], "2027-07-01", staff_per_shift=4)
    for day, demands in updated.demands.items():
        if day < "2027-07-01":
            assert demands == ctx.demands[day]
        else:
            for s, q in demands.items():
                assert q["min_staff"] == q["exact_staff"] == 4
                assert q["min_leaders"] == ctx.demands[day][s]["min_leaders"]
    assert ctx.demands["2027-07-01"][1]["min_staff"] == 3
    for n in (True, 0, -1, 3.5):
        with pytest.raises(ValueError):
            apply_changes(ctx, [], "2027-07-01", staff_per_shift=n)
    with pytest.raises(ValueError):
        apply_changes(ctx, [], "2027-07-02", staff_per_shift=4)


def test_staffing_api_validates_mode_and_type(web):
    client, *_ = web
    for bad in (0, False, 4.5, "4"):
        response = client.post(
            "/api/jobs",
            json=dict(
                year=2027,
                workflow="replan",
                effective_from="2027-07-01",
                staff_per_shift=bad,
            ),
        )
        assert response.status_code == 422
