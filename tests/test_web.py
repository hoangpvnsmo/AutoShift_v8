"""Web lifecycle and authorization contracts; no browser or long annual solve."""

import sqlite3
from copy import deepcopy
from io import BytesIO
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from autoshift.snapshots import load_snapshot
from autoshift_web.api import create_app
from autoshift_web.config import defaults
from autoshift_web.service import Conflict
from autoshift_web.store import encode, now


@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "autoshift_web.service.now", lambda: "2026-12-20T09:00:00+07:00"
    )
    monkeypatch.setattr(
        "autoshift_web.catalog.now", lambda: "2026-12-20T09:00:00+07:00"
    )
    for module in (
        "operations.state",
        "operations.planning",
        "operations.swaps",
        "operations.schedules",
        "routes.operations",
    ):
        monkeypatch.setattr(
            "autoshift_web." + module + ".now", lambda: "2026-12-20T09:00:00+07:00"
        )
    app = create_app(tmp_path / "web.sqlite3", bootstrap=False, run_workers=False)
    with TestClient(app) as client:
        store = app.state.store
        # The checked-in, independently validated January fixture is enough for
        # monthly contracts. Its year manifest has January only in this fixture.
        ctx, schedule = load_snapshot(
            Path(__file__).parent / "fixtures/january_valid.json", full_year=False
        )
        with store.connection(write=True) as conn:
            conn.execute(
                "INSERT INTO years(year,context_json,demo) VALUES(2027,?,1)",
                (encode(ctx.to_dict()),),
            )
            vid = store.save_month(conn, "2027-01", schedule, "fixture")
            rid = conn.execute(
                "INSERT INTO year_revisions(year,workflow,name,created_at,created_by) VALUES(2027,'annual','Fixture',?,'fixture')",
                (now(),),
            ).lastrowid
            conn.execute(
                "INSERT INTO revision_months VALUES(?,'2027-01',?)", (rid, vid)
            )
            conn.execute(
                "UPDATE years SET base_revision_id=?,current_revision_id=?", (rid, rid)
            )
        response = client.post(
            "/api/auth/setup",
            json={
                "username": "manager",
                "password": "test-only-12345",
                "name": "Manager",
            },
        )
        assert response.status_code == 200
        csrf = response.json()["csrf"]
        client.headers["x-csrf-token"] = csrf
        yield client, app, ctx, schedule, vid


def draft(web, *, code="OFF", generation=None):
    client, app, ctx, schedule, source_id = web
    store = app.state.store
    candidate = deepcopy(schedule)
    # Version/lifecycle tests use a saved candidate; core legality is separately
    # covered by the worker test below and existing validator/solver tests.
    day = next(iter(candidate))
    candidate[day][1] = code
    with store.connection(write=True) as conn:
        year = store.year(conn, 2027)
        state = store.state(conn, "2027-01")
        vid = store.save_month(conn, "2027-01", candidate, "manager")
        jid = conn.execute(
            "INSERT INTO jobs(workflow,year,month,status,actor,created_at,request_json,source_generation,request_generation,result_id) "
            "VALUES('repair',2027,'2027-01','succeeded','manager',?,'{}',?,?,?)",
            (
                now(),
                year["generation"] if generation is None else generation,
                state["request_generation"],
                vid,
            ),
        ).lastrowid
        conn.execute("INSERT OR IGNORE INTO month_states(month) VALUES('2027-01')")
        conn.execute(
            "UPDATE month_states SET draft_id=?,draft_source_id=?,draft_job_id=? WHERE month='2027-01'",
            (vid, source_id, jid),
        )
    return vid, jid


def action(client, name, jid=None, vid=None):
    return client.post(
        "/api/months/2027-01/action",
        json={"action": name, "expected_job_id": jid, "expected_version": vid},
    )


def test_auth_setup_only_once_and_session_revocable(web):
    client, app, *_ = web
    assert (
        client.post(
            "/api/auth/setup",
            json={"username": "other", "password": "test-only-12345", "name": "Other"},
        ).status_code
        == 409
    )
    assert client.get("/api/auth/me").status_code == 200
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/bootstrap").status_code == 401


def test_mutations_require_csrf_and_same_origin(web):
    client, *_ = web
    headers = {"x-csrf-token": "wrong"}
    assert (
        client.post(
            "/api/years/2027/clear", json={"confirmation": "XOA 2027"}, headers=headers
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/years/2027/clear",
            json={"confirmation": "XOA 2027"},
            headers={"origin": "https://external.example"},
        ).status_code
        == 403
    )


def test_month_versions_are_deduplicated_and_immutable(web):
    _, app, _, schedule, vid = web
    with app.state.store.connection(write=True) as conn:
        assert app.state.store.save_month(conn, "2027-01", schedule, "manager") == vid
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            conn.execute(
                "UPDATE month_versions SET schedule_json='{}' WHERE id=?", (vid,)
            )


def test_draft_does_not_leak_to_read_only_schedule(web):
    client, _, _, _, base = web
    candidate, _ = draft(web, code="CT")
    assert client.get("/api/months/2027-01").json()["version_id"] == base
    assert (
        client.get("/api/months/2027-01?view=repair").json()["version_id"] == candidate
    )


OP = "/api/operations/2027-01"


def publish_current(client):
    revision = client.get(OP + "/proposed").json()["revision"]
    response = client.post(OP + "/publish", json=dict(revision=revision, accept=True))
    assert response.status_code == 200, response.text
    return client.get(OP + "/official").json()


def test_publish_and_recall_keep_history(web):
    client, app, *_ = web
    candidate, jid = draft(web)
    assert action(client, "preview", jid).status_code == 200
    assert client.get("/api/months/2027-01").json()["status"] == "published"
    assert client.get(OP + "/official").json()["schedule"] == {}
    live = publish_current(client)
    assert live["version_id"] == candidate
    assert client.post(OP + "/recall", json={"revision": live["revision"]}).is_success
    assert not client.get(OP + "/official").json()["schedule"]
    assert client.get(OP + "/proposed").json()["version_id"] == candidate
    assert len(client.get(OP + "/official").json()["history"]) == 2
    with app.state.store.connection() as conn:
        assert app.state.store.compose(conn, 2027)[1]["2027-01"] == candidate


def test_stale_source_and_wrong_result_cannot_publish(web):
    client, *_ = web
    _, jid = draft(web, generation=-1)
    assert action(client, "preview", jid).status_code == 409
    assert action(client, "preview", jid + 1).status_code == 409


def test_changed_registration_requires_new_repair_before_chot(web):
    client, app, *_ = web
    _, jid = draft(web)
    with app.state.store.connection(write=True) as conn:
        conn.execute("UPDATE month_states SET request_generation=request_generation+1")
    assert action(client, "preview", jid).status_code == 409


def test_staff_cannot_register_for_colleague_or_publish(web):
    client, *_ = web
    result = client.post(
        "/api/accounts",
        json={
            "username": "staff",
            "password": "staff-test-12345",
            "name": "Staff",
            "role": "employee",
            "employee_id": 1,
        },
    )
    assert result.status_code == 200
    client.post("/api/auth/logout")
    result = client.post(
        "/api/auth/login", json={"username": "staff", "password": "staff-test-12345"}
    )
    client.headers["x-csrf-token"] = result.json()["csrf"]
    assert (
        client.post(
            "/api/months/2027-01/registrations",
            json={"day": "2027-01-12", "employee_id": 2, "code": "CT"},
        ).status_code
        == 403
    )
    assert action(client, "preview").status_code == 403
    assert client.put("/api/config/repair", json=defaults("repair")).status_code == 403
    assert client.get("/api/config").status_code == 403


def test_registration_is_saved_without_changing_schedule_and_chot_blocks_it(web):
    client, _, _, schedule, base = web
    r = client.post(
        "/api/months/2027-01/registrations",
        json={"day": "2027-01-12", "employee_id": 1, "code": "BKD"},
    )
    assert r.status_code == 200, r.text
    view = client.get("/api/months/2027-01").json()
    assert view["version_id"] == base
    assert view["schedule"]["2027-01-12"]["1"] == schedule["2027-01-12"][1]
    assert view["registrations"][0]["code"] == "BKD"
    _, jid = draft(web)
    assert action(client, "preview", jid).status_code == 200
    publish_current(client)
    assert (
        client.post(
            "/api/months/2027-01/registrations",
            json={
                "day": "2027-01-13",
                "employee_id": 1,
                "code": "CT",
                "note": "Working",
            },
        ).status_code
        == 409
    )


def test_export_is_real_excel_with_matching_cells(web):
    client, _, _, schedule, _ = web
    response = client.get("/api/months/2027-01/export")
    assert response.status_code == 200
    book = load_workbook(BytesIO(response.content))
    sheet = book.active
    assert sheet.title == "2027-01"
    assert sheet.freeze_panes == "C3"
    assert sheet.cell(3, 1).value == 1
    assert schedule["2027-01-01"][1] == "OFF"
    assert sheet.cell(3, 3).value is None
    previous = web[2].boundary["2026-12-31"]
    assert book["Quy tắc Excel"].cell(2, 4).value == previous[1]


def test_excel_colors_calendar_days_instead_of_shift_codes():
    from autoshift_web.excel.writer import export_month

    days = [
        {"date": "2027-01-04", "day": 4, "weekday": 0, "holiday": None},
        {"date": "2027-01-09", "day": 9, "weekday": 5, "holiday": None},
        {"date": "2027-01-10", "day": 10, "weekday": 6, "holiday": "Test holiday"},
        {"date": "2027-01-11", "day": 11, "weekday": 0, "holiday": "Test holiday"},
    ]
    view = {
        "month": "2027-01",
        "kind": "year",
        "status": "planned",
        "days": days,
        "employees": [
            {"id": 1, "name": "Leader", "role": "SHIFT", "leader": True},
            {"id": 2, "name": "Staff", "role": "SHIFT", "leader": False},
            {"id": 3, "name": "Admin", "role": "ADMIN", "leader": True},
        ],
        "statistics": [],
        "schedule": {
            day["date"]: {i: code for i in (1, 2, 3)}
            for day, code in zip(days, ("1", "OFF", "CT", "1"))
        },
    }
    for day in days:
        day["leader_ids"] = [1]
        day["staffing"] = [
            {"minimum": 3, "exact": None, "leaders": 1} for _ in range(3)
        ]
    sheet = load_workbook(BytesIO(export_month(view))).active
    assert sheet["B2"].value == "Điều độ viên"
    for row, color in ((3, "F0EBF8"), (4, "FBECEE"), (5, "E9F3FB")):
        for column in ("B", "C", "E", "F"):
            assert sheet[f"{column}{row}"].fill.fgColor.rgb == f"00{color}"
    for row in (2, 3, 4, 5):
        assert sheet[f"D{row}"].fill.fgColor.rgb == "00E9F3FB"
    for column in ("E", "F"):
        assert sheet[f"{column}2"].fill.fgColor.rgb == "00FDEBEC"
        assert sheet[f"{column}2"].font.color.rgb == "00B43B44"
    assert sheet["D3"].value is None  # empty-duty days still share their column color
    assert sheet["C3"].value == 1 and sheet["C3"].data_type == "n"
    assert not sheet["C3"].font.bold and not sheet["E3"].font.bold


def test_settings_reject_unsupported_goals_and_budget(web):
    client, *_ = web
    config = defaults("repair")
    config["order"] = ["EXCESS"]
    assert client.put("/api/config/repair", json=config).status_code == 400
    config = defaults("repair")
    config["parameters"]["workers"] = 1000
    assert client.put("/api/config/repair", json=config).status_code == 400
    config = defaults("repair")
    config["order"] = ["HOLIDAY_KEEP"]
    assert client.put("/api/config/repair", json=config).status_code == 200


def test_extra_tasks_count_immediately_and_confirm_is_idempotent(web):
    client, app, *_ = web
    payload = {
        "employee_id": 1,
        "day": "2027-01-12",
        "minutes": 120,
        "description": "Test task",
    }
    with app.state.store.connection() as conn:
        before = sum(
            t["minutes"] for t in app.state.service.context(conn, 2027).overtime_entries
        )
    assert client.post("/api/years/2027/tasks", json=payload).status_code == 200
    task = client.get("/api/years/2027/tasks").json()[0]
    assert task["status"] == "confirmed"
    with app.state.store.connection() as conn:
        assert (
            sum(
                t["minutes"]
                for t in app.state.service.context(conn, 2027).overtime_entries
            )
            == before + 120
        )
    for _ in range(2):
        assert (
            client.post(
                f"/api/tasks/{task['id']}/status", json={"action": "confirmed"}
            ).status_code
            == 200
        )
    with app.state.store.connection() as conn:
        after = sum(
            t["minutes"] for t in app.state.service.context(conn, 2027).overtime_entries
        )
    assert after - before == 120
    assert (
        client.post(
            f"/api/tasks/{task['id']}/status", json={"action": "cancelled"}
        ).status_code
        == 200
    )
    with app.state.store.connection() as conn:
        assert (
            sum(
                t["minutes"]
                for t in app.state.service.context(conn, 2027).overtime_entries
            )
            == before
        )


def test_clear_requires_exact_text_and_preserves_log(web):
    client, app, *_ = web
    assert (
        client.post("/api/years/2027/clear", json={"confirmation": "yes"}).status_code
        == 400
    )
    assert (
        client.post(
            "/api/years/2027/clear", json={"confirmation": "XOA 2027"}
        ).status_code
        == 200
    )
    with app.state.store.connection() as conn:
        assert conn.execute("SELECT count(*) FROM month_versions").fetchone()[0] == 0
        assert app.state.store.year(conn, 2027)["current_revision_id"] is None
        assert conn.execute("SELECT count(*) FROM events").fetchone()[0] > 0


@pytest.mark.parametrize("merged", [False, True])
def test_worker_calls_real_core_and_saves_candidate_only(web, merged):
    from autoshift_web.worker import execute

    client, app, _, _, base = web
    if merged:
        base, candidate = draft(web)
        assert action(client, "preview", candidate).is_success
        url = OP + "/proposed"
        revision = client.get(url).json()["revision"]
        cells = [{"day": "2027-01-01", "employee_id": pid} for pid in (4, 2)]
        assert client.post(
            url + "/edit",
            json={"revision": revision, "pairs": [cells + ["1,3"]], "accept": True},
        ).is_success
    config = defaults("repair")
    config["order"] = ["HOLIDAY_KEEP"]
    config["parameters"].update(
        time_limit=12, stage_seconds=1, hard_seconds=4, workers=1
    )
    with app.state.store.connection(write=True) as conn:
        jid = conn.execute(
            "INSERT INTO jobs(workflow,year,month,status,actor,created_at,request_json,source_generation,source_months_json) "
            "VALUES('repair',2027,'2027-01','queued','manager',?,?,?,?)",
            (
                now(),
                encode(
                    {
                        "config": config,
                        "options": {"as_of": "2026-12-20T09:00:00+07:00"},
                    }
                ),
                app.state.store.year(conn, 2027)["generation"],
                encode({"2027-01": base}),
            ),
        ).lastrowid
    execute(app.state.store, jid)
    with app.state.store.connection() as conn:
        job = app.state.store.one(conn, "SELECT * FROM jobs WHERE id=?", (jid,))
        assert job["status"] == "succeeded", job["log"]
        assert not job["applied"]
        if merged:
            result = app.state.store.version(conn, job["result_id"])[1]
            assert all("1,3" not in day.values() for day in result.values())
            assert client.get(url).json()["schedule"]["2027-01-01"]["4"] == "1,3"
        assert app.state.store.state(conn, "2027-01")["draft_id"]
        assert app.state.store.compose(conn, 2027)[1]["2027-01"] == base


def test_year_manifest_shares_unchanged_months_instead_of_copying(web):
    _, app, _, _, _ = web
    store = app.state.store
    schedule = {f"2028-{m:02}-01": {1: "OFF"} for m in range(1, 13)}
    with store.connection(write=True) as conn:
        conn.execute("INSERT INTO years(year,context_json) VALUES(2028,'{}')")
        original = store.save_year(conn, 2028, schedule, "manager", "annual", "Base")
        schedule["2028-08-01"][1] = "CT"
        repaired = store.save_year(
            conn, 2028, schedule, "manager", "repair", "Repair", original
        )
        first, second = store.month_map(conn, original), store.month_map(conn, repaired)
        assert len(first) == len(second) == 12
        assert first["2028-08"] != second["2028-08"]
        assert all(first[m] == second[m] for m in first if m != "2028-08")
        assert (
            conn.execute(
                "SELECT count(*) FROM month_versions WHERE month LIKE '2028-%'"
            ).fetchone()[0]
            == 13
        )


def test_balance_rejects_pending_personnel_before_launching_worker(web):
    from autoshift_web.jobs import Jobs

    _, app, *_ = web
    store = app.state.store
    with store.connection(write=True) as conn:
        conn.execute(
            "INSERT INTO personnel_changes(year,effective_from,employee_id,payload_json,created_by) "
            "VALUES(2027,'2027-07-01',22,'{}','manager')"
        )
    with pytest.raises(Conflict, match="REPLAN"):
        Jobs(store).submit("year_balance", 2027, None, {"start_month": 7}, "manager")
    with store.connection() as conn:
        assert conn.execute("SELECT count(*) FROM jobs").fetchone()[0] == 0


def test_publication_revalidates_candidate_instead_of_trusting_saved_status(web):
    client, _, _, _, _ = web
    _, jid = draft(web, code="T")  # SHIFT cannot be assigned an ADMIN work code
    response = action(client, "preview", jid)
    assert response.status_code == 400


def test_invalid_staffing_edit_rejected_without_changing_official(web):
    client, _, _, schedule, _ = web
    candidate, jid = draft(web)
    assert action(client, "preview", jid).is_success
    live = publish_current(client)
    d = "2027-01-12"
    i = next(i for i, v in schedule[d].items() if v in ("1", "2", "3"))
    payload = dict(
        revision=live["revision"],
        cells=[dict(day=d, employee_id=i, code="OFF")],
        accept=True,
    )
    result = client.post(OP + "/official/edit", json=payload)
    assert result.status_code == 400, result.text
    assert client.get(OP + "/official").json()["version_id"] == candidate


def test_confirmation_needs_affected_employee(web):
    client, *_ = web
    _, jid = draft(web)
    assert action(client, "preview", jid).is_success
    live = publish_current(client)
    policy = client.get("/api/operations/policy").json()
    policy.update(confirm_swaps=True)
    assert client.put("/api/operations/policy", json=policy).is_success
    cells = exchange_cells(live)
    result = client.post(
        OP + "/official/edit",
        json=dict(revision=live["revision"], pairs=[cells], accept=True),
    )
    assert result.is_success, result.text
    after = client.get(OP + "/official").json()
    assert after["schedule"] == live["schedule"]
    rid = after["pending"][0]["id"]
    assert (
        client.post(
            OP + f"/official/requests/{rid}", json={"approve": True}
        ).status_code
        == 403
    )


def exchange_cells(live):
    for day, row in live["schedule"].items():
        for i, c in row.items():
            for j, v in row.items():
                if (
                    c in ["1", "2", "3"]
                    and v in ["1", "2", "3"]
                    and c != v
                    and int(i) > 6
                    and int(j) > 6
                ):
                    # Keep the same overlap status on both employees.
                    n = int(day[-2:])
                    if n < 2:
                        continue
                    prev = live["schedule"][day[:-2] + f"{n - 1:02}"]
                    if (prev[i] in ["1", "2", "3"]) != (prev[j] in ["1", "2", "3"]):
                        continue
                    return [dict(day=day, employee_id=int(k)) for k in (i, j)]
    raise AssertionError("No exchangeable cells")


def test_new_admin_can_be_staged_without_rewriting_current_roster(web):
    client, _, _, _, base = web
    response = client.post(
        "/api/years/2027/personnel",
        json={
            "employee_id": 99,
            "name": "New admin",
            "effective_from": "2027-01-01",
            "role": "ADMIN",
            "leader": False,
            "can_night": False,
            "can_morning": True,
            "can_afternoon": True,
            "admin_support": True,
            "admin_holiday_support": True,
        },
    )
    assert response.status_code == 200, response.text
    data = client.get("/api/years/2027/personnel?month=2027-01").json()
    assert data["pending"][0]["person"]["employee_id"] == 99
    assert all(p["id"] != 99 for p in data["people"])
    assert client.get("/api/months/2027-01").json()["version_id"] == base


def test_withdraw_restores_source_and_requires_fresh_repair(web):
    client, _, _, _, base = web
    _, jid = draft(web)
    assert action(client, "preview", jid).is_success
    live = publish_current(client)
    assert action(client, "preview", jid).status_code == 409
    assert client.post(OP + "/recall", json=dict(revision=live["revision"])).is_success
    rev = client.get(OP + "/proposed").json()["revision"]
    assert client.post(
        "/api/months/2027-01/action", json=dict(action="withdraw", revision=rev)
    ).is_success
    assert action(client, "preview", jid).status_code == 409
    assert client.get("/api/months/2027-01").json()["version_id"] == base
    assert not client.get(OP + "/official").json()["schedule"]
