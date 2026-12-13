"""Annual allocation stays separate from live attendance codes."""

from datetime import date
from io import BytesIO
from types import SimpleNamespace

from openpyxl import load_workbook
from test_operations import LIVE, OP, add_user, login, start
from test_web import publish_current
from test_web import web as web  # noqa: PLC0414 - pytest fixture

from autoshift_web.reports import official_rows

URL = "/api/years/2027/reports"


def test_annual_and_live_reports(web):
    c, app, *_ = web
    assert c.get(URL).json()["months"] == []
    live = start(web)
    annual = c.get("/api/years/2027/statistics").json()
    assert c.get(URL).json()["annual"] == annual
    with app.state.store.connection(write=True) as conn:
        for day, code, note in (
            ("12", "CT", "=training"),
            ("13", "CT", "=training"),
            ("14", "DT", "wrong type"),
            ("15", "DT", "Do not count"),
        ):
            conn.execute(
                "INSERT INTO registrations(month,day,employee_id,code,note,updated_by) VALUES('2027-01',?,20,?,?,'test')",
                ("2027-01-" + day, code, note),
            )
    cells = [
        {
            "employee_id": 20,
            "day": "2027-01-" + d,
            "code": code,
            "note": {
                "12": "=training",
                "13": "=training",
                "14": "Meeting",
                "16": "Course",
            }.get(d, ""),
        }
        for d, code in (
            ("12", "CT"),
            ("13", "CT"),
            ("14", "CT"),
            ("15", "OFF"),
            ("16", "DT"),
            ("17", "BKD"),
        )
    ]
    for code in ("CT", "DT"):
        cell = dict(cells[0], code=code, note="   ")
        assert c.post(
            LIVE + "/edit", json={"revision": live["revision"], "cells": [cell]}
        ).status_code in (400, 422)
    result = c.post(
        LIVE + "/edit",
        json={"revision": live["revision"], "cells": cells, "accept": True},
    )
    assert result.is_success, result.text
    report = c.get(URL + "?employee=20&month=1&group=ADMIN").json()
    assert report["months"] == ["2027-01"]
    assert report["annual"] == [r for r in annual if r["employee_id"] == 20]
    assert report["totals"] == {
        "ct_days": 3,
        "ct_runs": 2,
        "dt_days": 1,
        "dt_runs": 1,
        "total": 4,
    }
    assert [(d["days"], d["note"]) for d in report["details"]] == [
        (2, "=training"),
        (1, "Meeting"),
        (1, "Course"),
    ]
    assert not c.get(URL + "?employee=20&group=SHIFT").json()["summary"]
    assert not c.get(URL + "?month=2").json()["details"]
    assert c.get(URL + "?month=13").status_code == 422
    assert c.get(URL + "?code=CT").json()["annual"] == annual
    assert c.get(URL + "?code=BKD").status_code == 422
    board = c.get(LIVE).json()
    key = "2027-01-14:20"
    assert board["notes"][key] == "Meeting"
    body = {
        "revision": board["revision"],
        "cells": [dict(cells[2], note="Edited")],
        "accept": True,
    }
    assert c.post(LIVE + "/edit", json=dict(body, preview=True)).is_success
    assert c.get(LIVE).json()["notes"][key] == "Meeting"
    assert c.post(LIVE + "/edit", json=body).is_success
    board = c.get(LIVE).json()
    assert board["notes"][key] == "Edited"
    assert c.post(
        LIVE + "/edit",
        json={
            "revision": board["revision"],
            "undo": board["history"][0]["id"],
            "accept": True,
        },
    ).is_success
    assert c.get(LIVE).json()["notes"][key] == "Meeting"
    revision = c.get(LIVE).json()["revision"]
    assert c.post(OP + "/recall", json={"revision": revision, "keep": True}).is_success
    assert not c.get(URL).json()["details"]
    assert c.get(URL).json()["annual"] == annual

    publish_current(c)
    assert c.get(LIVE).json()["notes"][key] == "Meeting"
    add_user(c, 7)
    login(c, 7)
    assert c.get(URL).json()["annual"] == annual
    assert c.get("/api/years/2027/statistics").status_code == 403
    book = load_workbook(
        BytesIO(c.get(URL + "?employee=20&code=CT&excel=true").content)
    )
    a, b, d = book.worksheets
    assert a.max_row == 3 and b["F3"].value == 4
    assert d.max_row == 4 and d["F3"].data_type == "s" and d["F3"].value == "=training"
    assert d["E3"].value == 2 and d["C3"].value.date() == date(2027, 1, 12)


def test_report_consecutive_across_month_and_role_change():
    dates = ["2027-01-31", "2027-02-01", "2027-02-03"]
    roster = {d: {1: "CT"} for d in dates}
    ctx = SimpleNamespace(
        staff={d: {1: {"role": "SHIFT" if d == dates[0] else "ADMIN"}} for d in dates},
        employees={1: "A"},
    )
    summary, details = official_rows(roster, ctx, {}, None, None)
    assert summary[0]["ct_runs"] == 2 and details[0]["days"] == 2
    summary, details = official_rows(roster, ctx, {}, None, "ADMIN")
    assert summary[0]["ct_days"] == 2 and details[0]["start"] == dates[1]
