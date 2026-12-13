"""Official imports are immutable display records, never solver/business inputs."""

import sqlite3
from io import BytesIO

import pytest
from openpyxl import load_workbook
from test_web import (  # Reuse the independently validated roster fixture.
    OP,
    action,
    draft,
    exchange_cells,
    publish_current,
)
from test_web import web as web

from autoshift.rules import validate
from autoshift_web.excel.reader import MAX_FILE_BYTES, read_schedule
from autoshift_web.store import decode

MONTH = "2027-01"
URL = f"/api/months/{MONTH}"


def approved_file(web):
    client, *_ = web
    vid, jid = draft(web)
    result = action(client, "preview", jid)
    assert result.status_code == 200, result.text
    result = client.get(OP + "/proposed/export")
    assert result.status_code == 200
    return result.content, client.get(OP + "/proposed").json()["revision"]


def edit_file(content, edit):
    book = load_workbook(BytesIO(content))
    edit(book[MONTH])
    out = BytesIO()
    book.save(out)
    book.close()
    return out.getvalue()


def upload(
    client, content, *, preview=False, approved=None, filename="input.xlsx", **kwargs
):
    revision = (
        approved
        if approved is not None
        else client.get(OP + "/proposed").json()["revision"]
    )
    return client.post(
        OP + "/import",
        params=dict(preview=preview, filename=filename, revision=revision, accept=True),
        content=content,
        **kwargs,
    )


def business_snapshot(app):
    store = app.state.store
    with store.connection() as conn:
        year, mapping, roster = store.compose(conn, 2027)
        state = store.state(conn, MONTH)
        state.pop("official_record_id")
        return year, mapping, roster, state


def test_preview_roundtrip_does_not_write_and_import_keeps_business_source(web):
    client, app, *_ = web
    content, rev = approved_file(web)
    original = business_snapshot(app)
    preview = upload(client, content, preview=True)
    assert preview.is_success and preview.json()["changes"] == []
    assert client.get(OP + "/proposed").json()["revision"] == rev
    assert upload(client, content, approved=rev).is_success
    assert not client.get(OP + "/official").json()["schedule"]
    assert business_snapshot(app) == original
    board = client.get(OP + "/proposed").json()
    assert board["imported"] and board["temporary"]
    assert client.get(OP + f"/files/{board['history'][0]['id']}").content == content


def test_repeated_uploads_keep_original_files_and_reject_stale_pointer(web):
    client, *_ = web
    content, rev = approved_file(web)
    assert upload(client, content, approved=rev).is_success
    assert upload(client, content, approved=rev).status_code == 409
    assert upload(client, content).is_success
    history = client.get(OP + "/proposed").json()["history"]
    assert len(history) == 3
    for e in history[:2]:
        assert client.get(OP + f"/files/{e['id']}").content == content
    with web[1].state.store.connection(write=True) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE month_versions SET schedule_json='{}'")


def test_published_blocks_stale_upload_and_recall_restores_import(web):
    c, *_ = web
    raw, rev = approved_file(web)
    assert upload(c, raw).is_success
    live = publish_current(c)
    assert upload(c, raw, approved=rev).status_code == 409
    assert upload(c, raw, preview=True).status_code == 409
    assert c.post(OP + "/recall", json=dict(revision=live["revision"])).is_success
    assert c.get(OP + "/proposed").json()["schedule"] == live["schedule"]


def test_full_time_T_counts_on_operational_boards_and_exports_only(web):
    client, app, *_ = web
    raw, _ = approved_file(web)
    source = business_snapshot(app)
    proposed = OP + "/proposed"
    official = OP + "/official"
    board = client.get(proposed).json()
    pid = next(p["id"] for p in board["employees"] if p["role"] == "SHIFT")
    day = next(d for d, row in board["schedule"].items() if row[str(pid)] == "OFF")

    def stats(view):
        return next(r for r in view["statistics"] if r["employee_id"] == pid)

    def row_for(sheet):
        return next(
            cell.row for cell in sheet["A"] if cell.value == pid and cell.row >= 3
        )

    def add_T(sheet):
        sheet.cell(row_for(sheet), 2 + int(day[-2:])).value = "T"

    before = stats(board)
    expected = dict(before, basic_work=before["basic_work"] + 1)
    assert upload(client, edit_file(raw, add_T)).is_success
    for path in (proposed, official):
        view = publish_current(client) if path == official else client.get(path).json()
        assert stats(view) == expected
        sheet = load_workbook(BytesIO(client.get(path + "/export").content)).active
        assert (
            sheet.cell(row_for(sheet), 3 + len(view["days"])).value
            == expected["basic_work"]
        )

    def edit(**changes):
        response = client.post(
            official + "/edit",
            json=dict(
                revision=client.get(official).json()["revision"], accept=True, **changes
            ),
        )
        assert response.is_success, response.text
        return client.get(official).json()

    removed = edit(cells=[{"day": day, "employee_id": pid, "code": "OFF"}])
    assert stats(removed) == before
    assert stats(client.get(proposed).json()) == expected
    assert stats(edit(undo=removed["history"][0]["id"])) == expected
    assert source == business_snapshot(app)


def test_leader_edit_and_live_swap_never_enter_worker_source(web, monkeypatch):
    c, app, *_ = web
    raw, rev = approved_file(web)
    original = business_snapshot(app)

    def change(sheet):
        for row in range(3, sheet.max_row - 4):
            if not sheet.cell(row, 5).value:
                sheet.cell(row, 5).value = "CT"
                return

    changed = edit_file(raw, change)
    preview = upload(c, changed, preview=True)
    assert len(preview.json()["changes"]) == 1
    assert upload(c, changed).is_success
    live = publish_current(c)
    assert c.post(
        OP + "/official/edit",
        json=dict(revision=live["revision"], pairs=[exchange_cells(live)], accept=True),
    ).is_success
    assert original == business_snapshot(app)
    with app.state.store.connection() as conn:
        ctx = app.state.service.context(conn, 2027)
        assert validate(ctx, app.state.store.compose(conn, 2027)[2]).valid
    assert c.post(OP + "/recall", json=dict(revision=live["revision"] + 1)).is_success

    class Fake:
        pid = 123

        def poll(self):
            return 0

    monkeypatch.setattr("autoshift_web.jobs.subprocess.Popen", lambda *a, **kw: Fake())
    job = app.state.jobs.submit(
        "repair", 2027, MONTH, {"as_of": "2026-12-01T06:00:00+07:00"}, "manager"
    )
    with app.state.store.connection() as conn:
        assert (
            decode(
                conn.execute(
                    "SELECT source_months_json FROM jobs WHERE id=?", (job,)
                ).fetchone()[0]
            )
            == original[1]
        )


@pytest.mark.parametrize(
    "case",
    [
        "missing_id",
        "duplicate_id",
        "unknown_id",
        "missing_day",
        "duplicate_day",
        "wrong_month",
        "bad_code",
        "formula",
    ],
)
def test_bad_file_never_changes_any_pointer(web, case):
    client, app, *_ = web
    content, approved = approved_file(web)

    def edit(sheet):
        if case == "missing_id":
            sheet.cell(3, 1).value = None
        elif case == "duplicate_id":
            sheet.cell(4, 1).value = sheet.cell(3, 1).value
        elif case == "unknown_id":
            sheet.cell(3, 1).value = 99999
        elif case == "missing_day":
            sheet.cell(2, 3).value = None
        elif case == "duplicate_day":
            sheet.cell(2, 4).value = sheet.cell(2, 3).value
        elif case == "wrong_month":
            sheet.title = "2027-02"
            sheet.cell(1, 1).value = "2027-02"
        elif case == "bad_code":
            sheet.cell(3, 3).value = "XX"
        else:
            sheet.cell(3, 3).value = "=1+1"

    broken = edit_file(content, edit)
    before = business_snapshot(app)
    for preview in (True, False):
        response = upload(client, broken, preview=preview, approved=approved)
        assert response.status_code == 400, response.text
    assert business_snapshot(app) == before
    assert len(client.get(OP + "/proposed").json()["history"]) == 1


def test_codes_blanks_dates_and_reordered_rows_are_read_by_id(web):
    client, *_ = web
    content, approved = approved_file(web)

    def edit(sheet):
        a, b = [c.value for c in sheet[3]], [c.value for c in sheet[4]]
        for col, value in enumerate(b, 1):
            sheet.cell(3, col).value = value
        for col, value in enumerate(a, 1):
            sheet.cell(4, col).value = value
        for col, value in enumerate([1, 2.0, "3", "ĐT", "BKĐ", "ct", "t", None], 3):
            sheet.cell(3, col).value = value
        from datetime import date

        sheet.cell(2, 3).value = date(2027, 1, 1)

    changed = edit_file(content, edit)
    view = read_schedule(changed, "test.xlsx", MONTH, web[3])
    book = load_workbook(BytesIO(changed))
    employee = str(book[MONTH].cell(3, 1).value)
    book.close()
    assert [view[f"2027-01-{day:02}"][int(employee)] for day in range(1, 9)] == [
        "1",
        "2",
        "3",
        "DT",
        "BKD",
        "CT",
        "T",
        "OFF",
    ]


def test_access_limits_missing_approval_and_cross_month_history(web):
    c, *_ = web
    assert upload(c, b"x", preview=True).status_code == 409
    content, rev = approved_file(web)
    assert upload(c, content, filename="test.xls").status_code == 400
    assert upload(c, b"x" * (MAX_FILE_BYTES + 1)).status_code == 400
    assert upload(c, content).is_success
    eid = c.get(OP + "/proposed").json()["history"][0]["id"]
    assert c.get(f"/api/operations/2027-02/files/{eid}").status_code == 400
    c.post("/api/auth/logout")
    assert c.get(OP + f"/files/{eid}").status_code == 401


def test_no_fallback_and_migration_preserves_computational_source(web):
    client, app, _, _, base = web
    assert not client.get(OP + "/official").json()["schedule"]
    store = app.state.store
    with store.connection(write=True) as conn:
        conn.execute(
            "INSERT INTO month_states(month,approved_id,execution_id) VALUES(?,?,?)",
            (MONTH, base, base),
        )
        conn.execute("ALTER TABLE month_states DROP COLUMN official_record_id")
        conn.execute("UPDATE web_meta SET value='1' WHERE key='schema_version'")
    store.initialize()
    store.initialize()
    assert client.get(OP + "/official").json()["version_id"] == base
    with store.connection() as conn:
        assert store.compose(conn, 2027)[1][MONTH] == base
        assert conn.execute("SELECT count(*) FROM month_records").fetchone()[0] == 1


def test_proposal_highlights_use_repair_then_latest_import_and_survive_upgrade(web):
    c, app, *_ = web
    approved_file(web)
    path = OP + "/proposed"

    def read():
        return c.get(path).json()

    original = read()
    pair = exchange_cells(original)

    def exchange():
        r = c.post(
            path + "/edit",
            json=dict(pairs=[pair], revision=read()["revision"], accept=True),
        )
        assert r.is_success, r.text
        return read()

    assert not original["changed"]
    edited = exchange()
    keys = {f"{x['day']}:{x['employee_id']}" for x in pair}
    assert set(edited["changed"]) == keys
    book = c.get(path + "/export").content
    sheet = load_workbook(BytesIO(book)).active
    for cell in pair:
        row = next(
            i
            for i in range(3, sheet.max_row + 1)
            if sheet.cell(i, 1).value == cell["employee_id"]
        )
        assert sheet.cell(row, 2 + int(cell["day"][-2:])).fill.fgColor.rgb == "FFFFF2CC"
    assert not exchange()["changed"]
    assert (
        upload(c, book, preview=True).is_success
        and read()["schedule"] == original["schedule"]
    )
    assert upload(c, book).is_success
    assert read()["schedule"] == edited["schedule"] and not read()["changed"]
    swapped = exchange()
    assert (
        swapped["schedule"] == original["schedule"] and set(swapped["changed"]) == keys
    )
    store = app.state.store
    with store.connection(write=True) as conn:
        conn.execute("ALTER TABLE operation_months DROP COLUMN proposal_baseline")
    store.initialize()
    store.initialize()
    assert (
        read()["before"] == edited["schedule"]
        and read()["changed"] == swapped["changed"]
    )
    live = publish_current(c)
    assert not live["changed"] and set(read()["changed"]) == keys
    assert c.post(
        OP + "/recall", json=dict(revision=live["revision"], keep=False)
    ).is_success
    assert set(read()["changed"]) == keys
    assert not exchange()["changed"]


def test_proposed_swap_only_highlights_committed_changes_and_undo_clears(web):
    c = web[0]
    approved_file(web)
    path = OP + "/proposed"
    before = c.get(path).json()
    payload = dict(
        pairs=[exchange_cells(before)], revision=before["revision"], accept=True
    )
    assert c.post(path + "/edit", json=dict(payload, preview=True)).is_success
    assert not c.get(path).json()["changed"]
    assert c.post(path + "/edit", json=payload).is_success
    after = c.get(path).json()
    assert len(after["changed"]) == 2
    assert c.post(
        path + "/edit",
        json=dict(
            undo=after["history"][0]["id"], revision=after["revision"], accept=True
        ),
    ).is_success
    assert not c.get(path).json()["changed"]
