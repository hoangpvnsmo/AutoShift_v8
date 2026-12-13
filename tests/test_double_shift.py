"""Double duty is a pair of operational shifts and never an input to Repair."""

from io import BytesIO

import pytest
from openpyxl import load_workbook
from test_operations import LIVE, PLAN, POLICY, REG, add_user, login
from test_web import OP, action, draft, publish_current
from test_web import web as web  # noqa: PLC0414
from test_web_official import approved_file, business_snapshot, edit_file, upload

from autoshift_web.operations.codes import ALTERNATIVES, DUTIES, exchange
from autoshift_web.operations.planning import solver_changes
from autoshift_web.schedule_checks.checker import check_overlap

DAY = "2027-01-01"
PAIR = [{"day": DAY, "employee_id": i} for i in (4, 2)]


def test_supported_transfers_only():
    for key, options in ALTERNATIVES.items():
        a, b = key.split("|")
        assert exchange(a, b, False) == (b, a)
        for target in options:
            left, right = exchange(a, b, True, target)
            assert left == target
            assert sorted(DUTIES.get(left, ()) + DUTIES.get(right, ())) == ["1", "3"]
            with pytest.raises(ValueError):
                exchange(a, b, False, target)
    for a, b in [("1", "2"), ("2", "3"), ("1,3", "1"), ("CT", "OFF")]:
        with pytest.raises(ValueError):
            exchange(a, b, True, "1,3")
    assert check_overlap({1}, {1: "1,3"}, 1) is None
    assert check_overlap({1}, {1: "1,3"}, 2)


def test_merge_publish_split_undo_and_repair_isolation(web):
    c, app, *_ = web

    def edit(path, **fields):
        board = c.get(path).json()
        return c.post(
            path + "/edit",
            json={"revision": board["revision"], "accept": True, **fields},
        )

    merge = [PAIR + ["1,3"]]
    _, job = draft(web)
    assert edit(PLAN, pairs=merge).status_code == 409
    assert action(c, "preview", job).is_success
    source = business_snapshot(app)
    annual = c.get("/api/years/2027/statistics").json()
    initial = c.get(PLAN).json()
    assert initial["schedule"][DAY]["4"] == "1" and initial["schedule"][DAY]["2"] == "3"

    def stats(board):
        return next(s for s in board["statistics"] if s["employee_id"] == 4)

    assert edit(PLAN, pairs=merge, preview=True).is_success
    assert c.get(PLAN).json()["schedule"] == initial["schedule"]
    assert edit(PLAN, pairs=merge).is_success
    changed = c.get(PLAN).json()
    assert changed["checks"]["counts"] == initial["checks"]["counts"]
    assert (
        changed["schedule"][DAY]["4"] == "1,3"
        and changed["schedule"][DAY]["2"] == "OFF"
    )
    assert len(changed["changed"]) == 2
    assert stats(changed)["basic_work"] == stats(initial)["basic_work"] + 1
    assert stats(changed)["holiday_work"] == stats(initial)["holiday_work"] + 1
    assert stats(changed)["counts"]["3"] == stats(initial)["counts"]["3"] + 1
    live = publish_current(c)
    assert not live["changed"] and live["schedule"] == changed["schedule"]
    assert edit(PLAN, pairs=[PAIR + ["1"]]).status_code == 409
    assert edit(LIVE, pairs=[PAIR + ["1"]]).is_success
    split = c.get(LIVE).json()
    assert split["schedule"] == initial["schedule"]
    assert edit(LIVE, undo=split["history"][0]["id"]).is_success
    current = c.get(LIVE).json()
    assert current["schedule"] == live["schedule"] and not current["changed"]
    assert c.post(
        OP + "/recall", json={"revision": current["revision"], "keep": True}
    ).is_success
    assert c.get(PLAN).json()["schedule"] == live["schedule"]
    assert business_snapshot(app) == source
    assert c.get("/api/years/2027/statistics").json() == annual
    with app.state.store.connection() as conn:
        assert not solver_changes(app.state.store, conn, "2027-01", source[2])
    revision = c.get(PLAN).json()["revision"]
    assert c.post(
        "/api/months/2027-01/action", json={"action": "withdraw", "revision": revision}
    ).is_success
    assert not c.get(PLAN).json()["temporary"]
    assert c.get(PLAN).json()["schedule"][DAY]["4"] == "1"


def test_double_excel_edit_and_invalid_codes(web):
    c, app, *_ = web
    raw, _ = approved_file(web)
    source = business_snapshot(app)

    def merge(sheet):
        for i in range(3, 21):
            if sheet.cell(i, 1).value == 4:
                assert sheet.cell(i, 3).number_format == "@"
                sheet.cell(i, 3).value = "1,3"
            if sheet.cell(i, 1).value == 2:
                sheet.cell(i, 3).value = None

    assert upload(c, edit_file(raw, merge)).is_success
    board = c.get(PLAN).json()
    assert board["schedule"][DAY]["4"] == "1,3"
    exported = c.get(PLAN + "/export").content
    sheet = load_workbook(BytesIO(exported)).active
    row = next(r for r in range(3, 21) if sheet.cell(r, 1).value == 4)
    assert sheet.cell(row, 3).value == "1,3"
    assert upload(c, exported, preview=True).json()["changes"] == []
    assert business_snapshot(app) == source
    for bad in ("1,2", "2,3", "3,1", "1,1", 13):
        invalid = edit_file(raw, lambda s, code=bad: s.__setitem__("C3", code))
        assert not upload(c, invalid).is_success
        assert (
            c.post(
                PLAN + "/edit",
                json={
                    "cells": [dict(PAIR[0], code=bad)],
                    "revision": board["revision"],
                },
            ).status_code
            == 422
        )
    assert c.post(REG, json=dict(PAIR[0], code="1,3")).status_code == 422
    restore = [dict(PAIR[0], code="1"), dict(PAIR[1], code="3")]
    for codes in (restore, [dict(PAIR[0], code="1,3"), dict(PAIR[1], code="OFF")]):
        board = c.get(PLAN).json()
        response = c.post(
            PLAN + "/edit",
            json={"cells": codes, "revision": board["revision"], "accept": True},
        )
        assert response.is_success, response.text
    assert c.get(PLAN).json()["schedule"][DAY]["4"] == "1,3"


def test_employee_merge_requires_approval_and_cannot_set_arbitrary_codes(web):
    c = web[0]
    approved_file(web)
    for pid in (4, 2):
        add_user(c, pid)
    settings = c.get(POLICY).json()
    assert c.put(POLICY, json=dict(settings, confirm_swaps=True)).is_success
    login(c, 4)
    board = c.get(PLAN).json()
    body = {"revision": board["revision"], "accept": True}
    assert (
        c.post(
            PLAN + "/edit", json=dict(body, cells=[dict(PAIR[0], code="1,3")])
        ).status_code
        == 403
    )
    for pair in (PAIR + ["1"], [PAIR[0], dict(PAIR[1], day="2027-01-02"), "1,3"]):
        assert not c.post(PLAN + "/edit", json=dict(body, pairs=[pair])).is_success
    result = c.post(PLAN + "/edit", json=dict(body, pairs=[PAIR + ["1,3"]]))
    assert result.json()["waiting"] == [2]
    pending = c.get(PLAN).json()
    assert pending["schedule"] == board["schedule"]
    login(c, 2)
    rid = pending["pending"][0]["id"]
    assert c.post(
        PLAN + f"/requests/{rid}", json={"approve": True, "accept": True}
    ).is_success
    assert c.get(PLAN).json()["schedule"][DAY]["4"] == "1,3"
