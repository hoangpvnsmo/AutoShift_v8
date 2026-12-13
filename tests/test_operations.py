"""Employee workflows, publication boundaries and operational policy."""

from io import BytesIO

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from openpyxl import load_workbook
from test_web import OP, action, draft, exchange_cells, publish_current
from test_web import web as web

from autoshift_web.operations.planning import solver_changes

REG = "/api/months/2027-01/registrations"
POLICY = "/api/operations/policy"
INDEX = "/api/operations/index"
LIVE = OP + "/official"
PLAN = OP + "/proposed"


def add_user(c, i):
    data = dict(
        username=f"staff{i}",
        password="test-staff-123",
        name=f"Staff {i}",
        role="employee",
        employee_id=i,
    )
    assert c.post("/api/accounts", json=data).is_success


def login(c, i):
    assert c.post("/api/auth/logout").is_success
    auth = c.post(
        "/api/auth/login", json=dict(username=f"staff{i}", password="test-staff-123")
    )
    c.headers["x-csrf-token"] = auth.json()["csrf"]


def start(web):
    c = web[0]
    _, jid = draft(web)
    assert action(c, "preview", jid).is_success
    return publish_current(c)


@pytest.mark.parametrize("employee_id", [1, 17])
def test_employee_extra_hours_shared_and_only_full_time_enters_planning(
    web, employee_id
):
    c, app, *_ = web
    url = "/api/years/2027/tasks"
    data = dict(
        employee_id=2, day="2027-01-10", minutes=90, description="Outside shift"
    )
    assert c.post(url, json=data).is_success
    add_user(c, employee_id)
    login(c, employee_id)
    assert c.post(url, json=data).status_code == 403
    assert c.get("/api/years/2027/statistics").status_code == 403

    def planning():
        with app.state.store.connection() as conn:
            year = app.state.store.year(conn, 2027)
            return year["generation"], app.state.service.context(
                conn, 2027
            ).overtime_entries

    generation, entries = planning()
    own = dict(data, employee_id=employee_id)
    assert c.post(url, json=own).is_success
    rows = c.get(url).json()
    assert {employee_id, 2} <= {t["employee_id"] for t in rows}
    assert all("created_by" not in t for t in rows)
    stats = c.get("/api/years/2027/overtime-statistics").json()
    assert {employee_id, 2} <= {r["employee_id"] for r in stats}
    assert all(set(r) == {"employee_id", "name", "shift_ot_minutes"} for r in stats)
    task = next(
        t
        for t in rows
        if t["employee_id"] == employee_id and t["description"] == "Outside shift"
    )
    assert task["status"] == "confirmed" and task["minutes"] == 90
    assert (
        c.post(
            f"/api/tasks/{task['id']}/status", json={"action": "cancelled"}
        ).status_code
        == 403
    )
    if employee_id == 17:
        assert planning() == (generation, entries)
    else:
        current, updated = planning()
        assert current == generation + 1
        assert len(updated) == len(entries) + 1
        assert updated[-1]["employee_id"] == 1 and updated[-1]["minutes"] == 90


def test_employee_registration_rules_and_dates(web):
    c = web[0]
    add_user(c, 7)
    assert c.put(
        "/api/operations/windows", json=dict(months=["2027-01"], opened=True)
    ).is_success
    login(c, 7)
    assert c.get("/api/months/2027-01").status_code == 403
    body = dict(day="2027-01-12", until="2027-01-13", employee_id=7, code="CT")
    for code in ("CT", "DT"):
        for note in ("   ", "a\nb"):
            assert c.post(REG, json=dict(body, code=code, note=note)).status_code == 400
        assert c.post(REG, json=dict(body, code=code, note="  Lớp A ")).is_success
        regs = c.get(PLAN).json()["registrations"]
        assert [x["note"] for x in regs] == ["Lớp A"] * 2
    assert c.post(REG, json=dict(body, code="BKD")).is_success
    assert all(not x["note"] for x in c.get(PLAN).json()["registrations"])
    assert c.post(REG, json=dict(body, code="DELETE")).is_success
    assert not c.get(PLAN).json()["registrations"]


def test_closed_window_employee(web):
    c = web[0]
    add_user(c, 7)
    login(c, 7)
    assert (
        c.post(REG, json=dict(day="2027-01-12", employee_id=7, code="BKD")).status_code
        == 409
    )


def test_employee_can_exchange_colleagues_and_restore_without_affecting_repair(web):
    c, app, *_ = web
    assert c.get(INDEX).json()["latest"] is None
    live = start(web)
    assert c.get(INDEX).json()["latest"] == "2027-01"
    cells = exchange_cells(live)
    add_user(c, 1)
    login(c, 1)
    body = dict(revision=live["revision"], pairs=[cells], accept=True)
    assert c.post(LIVE + "/edit", json=body).is_success
    assert c.post(LIVE + "/edit", json=body).status_code == 409
    changed = c.get(LIVE).json()
    assert len(changed["changed"]) == 2
    assert all(row["actor"] == "staff1" for row in changed["changed"].values())
    assert c.get(PLAN).json()["schedule"] == live["schedule"]
    sheet = load_workbook(BytesIO(c.get(LIVE + "/export").content)).active
    for cell in cells:
        row = next(
            r
            for r in range(3, sheet.max_row + 1)
            if sheet.cell(r, 1).value == cell["employee_id"]
        )
        assert sheet.cell(row, int(cell["day"][-2:]) + 2).fill.fgColor.rgb == "FFFFF2CC"
        assert isinstance(sheet.cell(row, 34).value, int)
    with app.state.store.connection() as conn:
        assert app.state.store.compose(conn, 2027)[1]["2027-01"] == live["version_id"]
    assert c.post(
        LIVE + "/edit", json=dict(body, revision=changed["revision"])
    ).is_success
    assert not c.get(LIVE).json()["changed"]


def test_confirmations_can_preview_warnings_and_commit_only_after_both(web):
    c = web[0]
    live = start(web)
    cells = exchange_cells(live)
    for cell in cells:
        add_user(c, cell["employee_id"])
    policy = c.get(POLICY).json()
    policy.update(confirm_swaps=True)
    policy["official"].update(leader="warn", leaders=3)
    assert c.put(POLICY, json=policy).is_success
    assert c.post(
        LIVE + "/edit", json=dict(revision=live["revision"], pairs=[cells], accept=True)
    ).is_success
    rid = c.get(LIVE).json()["pending"][0]["id"]
    url = LIVE + f"/requests/{rid}"
    for cell in cells:
        login(c, cell["employee_id"])
        response = c.post(url, json=dict(approve=True, preview=True))
        assert response.json()["checks"]["issues"]
        assert c.get(LIVE).json()["schedule"] == live["schedule"]
        assert c.post(url, json=dict(approve=True, accept=True)).is_success
    after = c.get(LIVE).json()
    assert not after["pending"] and len(after["changed"]) == 2


def test_channels_independent_and_republication_starts_new_baseline(web):
    c = web[0]
    live = start(web)
    policy = c.get(POLICY).json()
    policy["proposed"].update(staffing="warn", headcount=70)
    policy["official"].update(leader="off", overlap="off", leaders=70)
    assert c.put(POLICY, json=policy).is_success
    assert c.put(POLICY, json=policy).status_code == 409
    assert any(x["rule"] == "staffing" for x in c.get(PLAN).json()["checks"]["issues"])
    assert not c.get(LIVE).json()["checks"]["issues"]
    sheet = load_workbook(BytesIO(c.get(LIVE + "/export").content)).active
    assert sheet.cell(len(live["employees"]) + 3, 3).value == "Tắt"
    assert c.post(
        LIVE + "/edit",
        json=dict(revision=live["revision"], pairs=[exchange_cells(live)], accept=True),
    ).is_success
    live = c.get(LIVE).json()
    assert c.post(
        OP + "/recall", json=dict(revision=live["revision"], keep=True)
    ).is_success
    assert c.get(INDEX).json()["latest"] is None
    new = publish_current(c)
    assert new["schedule"] == live["schedule"] and not new["changed"]


def test_cancellation_reaches_worker_after_reopening(web):
    c, app, *_ = web
    key = dict(day="2027-01-12", employee_id=7)
    assert c.post(REG, json=dict(key, code="CT", note="CT")).is_success
    _, jid = draft(web)
    assert action(c, "preview", jid).is_success
    assert c.post(REG, json=dict(key, code="DELETE")).is_success
    store = app.state.store
    with store.connection() as conn:
        assert solver_changes(store, conn, "2027-01", {"2027-01-12": {7: "CT"}}) == [
            dict(key, code=None)
        ]
    plan = c.get(PLAN).json()
    assert plan["stale"]
    assert (
        c.post(
            OP + "/publish", json=dict(revision=plan["revision"], accept=True)
        ).status_code
        == 409
    )


def test_withdraw_twice_recovers_first_source(web):
    c = web[0]
    for _ in range(2):
        assert action(c, "preview", draft(web)[1]).is_success
    for temporary in [True, False]:
        rev = c.get(PLAN).json()["revision"]
        assert c.post(
            "/api/months/2027-01/action", json=dict(action="withdraw", revision=rev)
        ).is_success
        assert c.get(PLAN).json()["temporary"] is temporary


def test_legacy_leader_workbook_is_staged_and_recoverable(web):
    c, app, _, _, base = web
    store = app.state.store
    with store.connection(write=True) as conn:
        rid = conn.execute(
            """INSERT INTO month_records(month,kind,version_id,created_at,created_by,filename,file_data)
        VALUES('2027-01','official',?,'2026-12-01','old','approved.xlsx',?)""",
            (base, b"previous"),
        ).lastrowid
        conn.execute(
            "INSERT INTO month_states(month,approved_id,official_record_id) VALUES('2027-01',?,?)",
            (base, rid),
        )
        conn.execute("UPDATE web_meta SET value='2' WHERE key='schema_version'")
    store.initialize()
    plan = c.get(PLAN).json()
    assert plan["imported"] and not plan["stale"]
    assert not c.get(LIVE).json()["schedule"]
    assert c.get(OP + f"/files/{plan['history'][0]['id']}").content == b"previous"
    assert c.post(
        REG, json=dict(day="2027-01-12", employee_id=7, code="BKD")
    ).is_success
    assert c.get(PLAN).json()["stale"]
    assert action(c, "preview", draft(web)[1]).is_success
    rev = c.get(PLAN).json()["revision"]
    assert c.post(
        "/api/months/2027-01/action", json=dict(action="withdraw", revision=rev)
    ).is_success
    assert c.get(PLAN).json()["imported"] and c.get(PLAN).json()["stale"]


def test_boundary_uses_published_neighbor_and_detects_break_on_following_day(web):
    c, app, ctx, schedule, _ = web
    from autoshift_web.schedule_checks.checker import check

    store = app.state.store
    with store.connection(write=True) as conn:
        row = {i: "OFF" for i in schedule["2027-01-31"]}
        vid = store.save_month(conn, "2027-02", {"2027-02-01": row}, "test")
        conn.execute(
            "INSERT INTO operation_months(month,proposal) VALUES('2027-02',?)", (vid,)
        )

        def warnings(channel):
            result = check(store, conn, ctx, schedule, channel)
            return [x for x in result["issues"] if x["day"] == "2027-02-01"]

        assert not warnings("official") and len(warnings("proposed")) == 3
        conn.execute(
            "UPDATE operation_months SET current=proposal WHERE month='2027-02'"
        )
        assert len(warnings("official")) == 3


def test_planning_shows_source_for_changed_requests_and_preserves_selected_comparison(
    web,
):
    c, app, _, _, base = web
    path = "/api/months/2027-01?view=planning"
    first = c.get(path).json()
    assert first["version_id"] == base and first["repair_job_id"] is None
    vid, jid = draft(web)
    assert c.get(path).json()["repair_job_id"] == jid
    assert c.post(
        REG, json=dict(day="2027-01-12", employee_id=7, code="CT", note="Meeting")
    ).is_success
    stale = c.get(path).json()
    assert stale["version_id"] == base and stale["schedule"] == first["schedule"]
    assert stale["registrations_changed"] and stale["repair_job_id"] is None
    assert stale["registrations"][0]["note"] == "Meeting"
    selected = c.get(path + f"&job_id={jid}").json()
    assert (
        selected["version_id"] == vid
        and selected["repair_job_id"] == jid
        and selected["registrations_changed"]
    )
    _, new_jid = draft(web)
    fresh = c.get(path).json()
    assert not fresh["registrations_changed"] and fresh["repair_job_id"] == new_jid
    assert c.get(path + f"&job_id={jid}").json()["registrations_changed"]
    assert action(c, "preview", new_jid).is_success
    assert c.get(path).json()["repair_job_id"] is None


def version_count(store):
    with store.connection() as db:
        return db.execute("SELECT count(*) FROM month_versions").fetchone()[0]


def test_sparse_swaps_edits_undo_publication_and_recall(web):
    c, app, *_ = web
    store = app.state.store
    _, jid = draft(web)
    n = version_count(store)
    assert action(c, "preview", jid).is_success
    initial = c.get(PLAN).json()
    pair = exchange_cells(initial)

    def edit(path, **body):
        revision = c.get(path).json()["revision"]
        result = c.post(
            path + "/edit", json=dict(revision=revision, accept=True, **body)
        )
        assert result.is_success, result.text
        return c.get(path).json()

    def swap(path):
        return edit(path, pairs=[pair])

    for path in (PLAN, LIVE):
        original = c.get(path).json()
        start_n = version_count(store)
        swapped = swap(path)
        assert swapped["schedule"] != original["schedule"]
        assert swapped["version_id"] == original["version_id"]
        restored = edit(path, undo=swapped["history"][0]["id"])
        assert restored["schedule"] == original["schedule"] and not restored["changed"]
        day = pair[0]["day"]
        cells = [
            dict(x, code=swapped["schedule"][day][str(x["employee_id"])]) for x in pair
        ]
        modified = edit(path, cells=cells)
        assert modified["schedule"] == swapped["schedule"]
        assert not swap(path)["changed"]
        with store.connection() as db:
            col = "proposal_changes_json" if path == PLAN else "official_changes_json"
            assert (
                db.execute(f"SELECT {col} FROM operation_months").fetchone()[0] == "{}"
            )
            assert (
                db.execute(
                    "SELECT count(*) FROM operation_events WHERE before_id IS NULL AND after_id IS NULL"
                ).fetchone()[0]
                >= 4
            )
        again = swap(path)
        assert version_count(store) == start_n
        if path == PLAN:
            assert start_n == n
            live = publish_current(c)
            assert not live["changed"] and live["schedule"] == again["schedule"]
            assert version_count(store) == n + 1
        else:
            assert c.post(
                OP + "/recall", json=dict(revision=again["revision"], keep=True)
            ).is_success
            assert c.get(PLAN).json()["schedule"] == again["schedule"]
            assert version_count(store) == start_n
    assert not c.get(PLAN).json()["changed"]


def test_upgrade_v3_moves_old_live_version_to_delta_and_undo_uses_log(web):
    c, app, *_ = web
    store = app.state.store
    live = start(web)
    pair = exchange_cells(live)
    with store.connection(write=True) as db:
        prior = live["version_id"]
        row = store.version(db, prior)[1]
        d = pair[0]["day"]
        i, j = [x["employee_id"] for x in pair]
        row[d][i], row[d][j] = row[d][j], row[d][i]
        vid = store.save_month(db, "2027-01", row, "old")
        db.execute("UPDATE operation_months SET current=?", (vid,))
        from autoshift_web.operations.state import differences, record, state

        record(
            store,
            db,
            state(db, "2027-01"),
            "official",
            "Đổi ca",
            "old",
            prior,
            vid,
            differences(store.version(db, prior)[1], row),
        )
        for col in ("proposal_changes_json", "official_changes_json"):
            db.execute(f"ALTER TABLE operation_months DROP COLUMN {col}")
        db.execute("UPDATE web_meta SET value='3' WHERE key='schema_version'")
    n = version_count(store)
    store.initialize()
    store.initialize()
    new = c.get(LIVE).json()
    assert len(new["changed"]) == 2 and new["schedule"] != live["schedule"]
    assert c.post(
        LIVE + "/edit",
        json=dict(revision=new["revision"], undo=new["history"][0]["id"], accept=True),
    ).is_success
    assert c.get(LIVE).json()["schedule"] == live["schedule"]
    assert version_count(store) == n


def test_log_and_delta_are_atomic(web, monkeypatch):
    from autoshift_web.operations import swaps

    c, app, *_ = web
    live = start(web)

    def fail_update(*args, **kwargs):
        raise ValueError("simulated write failure")

    monkeypatch.setattr(swaps, "update", fail_update)
    result = c.post(
        LIVE + "/edit",
        json=dict(revision=live["revision"], pairs=[exchange_cells(live)], accept=True),
    )
    assert result.status_code == 400
    after = c.get(LIVE).json()
    assert after["history"] == live["history"] and after["schedule"] == live["schedule"]


@pytest.mark.parametrize("workflow", ["repair", "tet_repair"])
def test_selected_repair_totals_use_its_own_source(web, workflow):
    from autoshift_web.store import encode

    c, app, _, _, base = web
    vid, first = draft(web, code="CT")
    _, second = draft(web)
    with app.state.store.connection(write=True) as db:
        db.execute(
            "UPDATE jobs SET workflow=?,source_months_json=? WHERE id=?",
            (workflow, encode({"2027-01": base}), first),
        )
        db.execute(
            "UPDATE month_states SET draft_source_id=? WHERE draft_job_id=?",
            (vid, second),
        )
    path = "/api/months/2027-01?view="
    source = c.get(path + "latest").json()
    selected = c.get(path + f"repair&job_id={first}").json()
    assert selected["before"] == source["schedule"]
    assert selected["before_statistics"] == source["statistics"]
    assert not source["before_statistics"]
    assert selected["statistics"] != selected["before_statistics"]
    with app.state.store.connection(write=True) as db:
        db.execute("UPDATE jobs SET source_months_json='{}' WHERE id=?", (first,))
    missing = c.get(path + f"repair&job_id={first}").json()
    assert not missing["before_statistics"] and missing["statistics_warning"]
