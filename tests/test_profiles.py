"""Profiles must not invalidate the scheduling context or pending work."""

from io import BytesIO

from openpyxl import load_workbook
from test_operations import LIVE, PLAN, add_user, login, start
from test_web import web as web  # noqa: PLC0414

from autoshift_web import profiles
from autoshift_web.store import encode, now

URL = "/api/years/2027/personnel"
NAME = "Nguyễn An"
EMAIL = "an+truc@example.org"


def form(c):
    p = c.get(URL).json()["people"][0]
    flags = {
        key: bool(p[key])
        for key in (
            "leader",
            "can_night",
            "can_morning",
            "can_afternoon",
            "admin_support",
            "admin_holiday_support",
        )
    }
    return dict(
        flags,
        employee_id=p["id"],
        role=p["role"],
        effective_from="2027-01-01",
        name=NAME,
        email=EMAIL,
    )


def test_profiles_migrate_and_rename_live_without_touching_plan(web):
    c, app, *_ = web
    store = app.state.store
    live = start(web)
    with store.connection(write=True) as db:
        db.execute("DROP TABLE employee_profiles")
        db.execute("UPDATE web_meta SET value='4' WHERE key='schema_version'")
        db.execute(
            "INSERT INTO years(year,context_json) VALUES(2028,?)",
            (encode({"employees": {"1": "Other"}}),),
        )
        source = store.year(db, 2027)
    store.initialize()
    payload = form(c)
    assert c.post(URL, json=payload).json()["schedule"] == "unchanged"
    store.initialize()
    assert c.post(URL, json=payload).json()["profile"] is False
    assert not c.get(URL).json()["pending"]
    assert c.get(URL).json()["people"][0]["email"] == EMAIL
    for url in (LIVE, PLAN, "/api/months/2027-01"):
        data = c.get(url).json()
        assert data["employees"][0]["name"] == NAME and EMAIL not in str(data)
    assert c.get(LIVE).json()["schedule"] == live["schedule"]
    assert c.get("/api/years/2027/statistics").json()[0]["name"] == NAME
    assert c.get("/api/years/2027/reports").json()["annual"][0]["name"] == NAME
    assert (
        load_workbook(BytesIO(c.get(LIVE + "/export").content)).active["B3"].value
        == NAME
    )
    with store.connection() as db:
        assert store.year(db, 2027) == source
        assert profiles.load_profiles(db, 2028)[1]["name"] == "Other"
        assert (
            db.execute(
                "SELECT count(*) FROM events WHERE action='Cập nhật hồ sơ nhân sự'"
            ).fetchone()[0]
            == 1
        )
    add_user(c, 1)
    login(c, 1)
    assert EMAIL not in c.get(URL).text
    assert c.post(URL, json=payload).status_code == 403


def test_profile_and_planning_changes_are_independent(web):
    c, app, *_ = web
    store = app.state.store
    body = form(c)
    for bad in ("bad", "x@domain", "a..b@test.vn", "a@test.vn,other@test.vn"):
        assert not c.post(URL, json=dict(body, email=bad, leader=False)).is_success
    assert not c.get(URL).json()["pending"]
    response = c.post(URL, json=dict(body, leader=False))
    assert response.json()["schedule"] == "pending"
    saved = c.get(URL).json()
    assert saved["people"][0]["leader"] and saved["people"][0]["name"] == NAME
    assert not saved["pending"][0]["person"]["leader"]
    with store.connection() as db:
        source = store.year(db, 2027)
        pending = store.one(db, "SELECT * FROM personnel_changes")
        assert EMAIL not in pending["payload_json"]
    assert (
        c.post(URL, json=dict(body, name="An", email="")).json()["schedule"]
        == "unchanged"
    )
    data = c.get(URL).json()
    assert (
        data["pending"][0]["person"]["name"] == "An" and not data["people"][0]["email"]
    )
    with store.connection(write=True) as db:
        assert source == store.year(db, 2027)
        assert pending == store.one(db, "SELECT * FROM personnel_changes")
        # A completed job from before the profile update still has its original names.
        jid = db.execute(
            """INSERT INTO jobs(workflow,year,status,actor,created_at,request_json,source_generation,result_id,result_context_patch)
        VALUES('replan',2027,'succeeded','manager',?,'{}',?,?,?)""",
            (
                now(),
                source["generation"],
                source["current_revision_id"],
                encode({"employees": {**web[2].employees, 1: "Old"}}),
            ),
        ).lastrowid
    assert (
        c.get(f"/api/months/2027-01?job_id={jid}").json()["employees"][0]["name"]
        == "An"
    )
    app.state.service.apply_year(jid, "manager")
    assert c.get(URL).json()["people"][0]["name"] == "An"
    assert c.get("/api/years/2027/statistics").json()[0]["name"] == "An"


def test_profile_only_in_past_month_and_before_first_plan(web, monkeypatch):
    c, app, *_ = web
    body = form(c)
    monkeypatch.setattr(
        "autoshift_web.catalog.now", lambda: "2027-09-01T12:00:00+07:00"
    )
    assert c.post(URL, json=body).json()["schedule"] == "unchanged"
    assert not c.post(URL, json=dict(body, name="Rejected", leader=False)).is_success
    assert c.get(URL).json()["people"][0]["name"] == NAME
    with app.state.store.connection(write=True) as db:
        db.execute("UPDATE years SET current_revision_id=NULL WHERE year=2027")
    monkeypatch.setattr(
        "autoshift_web.catalog.now", lambda: "2026-12-01T12:00:00+07:00"
    )
    assert c.post(URL, json=dict(body, leader=False)).json()["schedule"] == "applied"
    assert not c.get(URL).json()["pending"]
    assert c.get(URL).json()["people"][0]["email"] == EMAIL


def test_new_contact_is_removed_when_onboarding_is_cancelled(web):
    c, app, *_ = web
    body = dict(form(c), employee_id=99, leader=False)
    assert c.post(URL, json=body).json()["schedule"] == "pending"
    pending = c.get(URL).json()["pending"][0]
    with app.state.store.connection() as db:
        assert profiles.load_profiles(db, 2027)[99]["email"] == EMAIL
    assert c.delete(f"/api/personnel-changes/{pending['id']}").is_success
    with app.state.store.connection() as db:
        assert 99 not in profiles.load_profiles(db, 2027)


def test_directory_only_and_notifications(web):
    c, app, *_ = web
    live = start(web)
    store = app.state.store
    with store.connection() as db:
        source = store.year(db, 2027)
    body = dict(
        form(c),
        employee_id=99,
        name="Bình",
        role="INACTIVE",
        job_title="Trưởng phòng",
        notify_all_swaps=True,
        email="boss@example.org",
    )
    assert not c.post(URL, json=dict(body, email="")).is_success
    assert c.post(URL, json=body).json()["schedule"] == "unchanged"
    assert c.post(URL, json=form(c)).is_success
    data = c.get(URL).json()
    person = data["people"][-1]
    assert not data["pending"] and person["standalone"]
    assert person["job_title"] == body["job_title"] and person["notify_all_swaps"]
    assert c.get(LIVE).json()["schedule"] == live["schedule"]
    assert "Bình" not in c.get("/api/years/2027/reports").text
    with store.connection() as db:
        assert source == store.year(db, 2027)
        assert 99 not in app.state.service.context(db, 2027).employees
        assert profiles.swap_recipients(db, 2027, {1, 99}) == [EMAIL, body["email"]]
        assert profiles.swap_recipients(db, 2027, {2}) == [body["email"]]
    assert c.post(URL, json=dict(body, role="SHIFT")).json()["schedule"] == "pending"
    pending = c.get(URL).json()["pending"][0]
    assert c.delete(f"/api/personnel-changes/{pending['id']}").is_success
    assert c.get(URL).json()["people"][-1] == person
    assert (
        c.post(URL, json=dict(form(c), role="INACTIVE")).json()["schedule"] == "pending"
    )
    assert c.get(URL).json()["people"][0]["role"] == "SHIFT"


def test_v5_upgrade_preserves_contacts(web):
    c, app, *_ = web
    store = app.state.store
    with store.connection(write=True) as db:
        db.execute("DROP TABLE employee_profiles")
        db.execute(
            "CREATE TABLE employee_profiles(year INTEGER,employee_id INTEGER,name TEXT,email TEXT,PRIMARY KEY(year,employee_id))"
        )
        db.execute("INSERT INTO employee_profiles VALUES(2027,1,?,?)", (NAME, EMAIL))
        db.execute("UPDATE web_meta SET value='5' WHERE key='schema_version'")
    store.initialize()
    store.initialize()
    p = c.get(URL).json()["people"][0]
    assert (p["name"], p["email"]) == (NAME, EMAIL)
    assert not (p["job_title"] or p["standalone"] or p["notify_all_swaps"])
