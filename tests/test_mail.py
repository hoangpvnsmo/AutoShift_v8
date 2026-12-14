"""Mail integration tests use a temporary database and no external network."""

import os
import smtplib
import threading

import pytest
from test_operations import LIVE, PLAN, POLICY, add_user, login, start
from test_web import action, draft, exchange_cells, publish_current
from test_web import web as web  # noqa: PLC0414

from autoshift_web.notifications import mailer, outbox
from autoshift_web.profiles import seed

CONFIG = {"enabled": True, "sender": "test@gmail.com", "name": "Điều độ"}
URL = "/api/mail"
HISTORY = URL + "/history"


@pytest.fixture
def setup_mail(web, monkeypatch):
    c, app, *_ = web
    monkeypatch.setenv("AUTOSHIFT_GMAIL_PASSWORD", "fake-password")
    monkeypatch.setattr(
        mailer.smtplib, "SMTP_SSL", lambda *a, **kw: pytest.fail("Unexpected SMTP")
    )
    assert c.put(URL, json=CONFIG).is_success
    live = start(web)
    cells = exchange_cells(live)
    store = app.state.store
    with store.connection(write=True) as db:
        seed(db, 2027, app.state.service.context(db, 2027).employees)
        for cell, email in zip(cells, ["a@example.org", "b@example.org"]):
            db.execute(
                "UPDATE employee_profiles SET email=? WHERE employee_id=?",
                (email, cell["employee_id"]),
            )
        db.execute(
            "UPDATE employee_profiles SET email='boss@example.org',notify_all_swaps=1 WHERE employee_id=1"
        )
    return c, store, {"revision": live["revision"], "pairs": [cells], "accept": True}


def test_delivery_and_partial_retry(setup_mail, monkeypatch):
    c, store, body = setup_mail
    assert c.post(LIVE + "/edit", json=dict(body, preview=True)).is_success
    assert not c.get(HISTORY).json()
    assert c.post(LIVE + "/edit", json=body).is_success
    assert c.post(LIVE + "/edit", json=body).status_code == 409
    (row,) = c.get(HISTORY).json()
    assert row["recipients"] == ["a@example.org", "b@example.org", "boss@example.org"]
    sent = []

    class SMTP:
        def __init__(self, *args, **kwargs):
            pass

        def login(self, user, password):
            assert user == CONFIG["sender"] and password == "fake-password"

        def send_message(self, msg, to_addrs):
            assert "a@example.org" not in str(msg)
            assert "→" in msg.get_content()
            sent.append(to_addrs)
            return {"b@example.org": (450, b"retry")} if len(sent) == 1 else {}

        def close(self):
            pass

    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", SMTP)
    assert outbox.deliver(store)
    assert not outbox.deliver(store)
    with store.connection(write=True) as db:
        db.execute("UPDATE mail_outbox SET next_attempt_at=0")
    assert outbox.deliver(store)
    assert sent == [row["recipients"], ["b@example.org"]]
    assert c.get(HISTORY).json()[0]["status"] == "sent"
    assert c.post(f"{URL}/{row['event_id']}/retry").status_code == 400
    assert c.post(
        LIVE + "/edit",
        json={
            "revision": c.get(LIVE).json()["revision"],
            "undo": row["event_id"],
            "accept": True,
        },
    ).is_success
    assert c.get(HISTORY).json()[0]["action"] == "Hoàn tác"


def test_confirm_and_access(setup_mail):
    c, store, body = setup_mail
    policy = c.get(POLICY).json()
    assert c.put(POLICY, json=dict(policy, confirm_swaps=True)).is_success
    for cell in body["pairs"][0]:
        add_user(c, cell["employee_id"])
    assert c.post(LIVE + "/edit", json=body).is_success
    rid = c.get(LIVE).json()["pending"][0]["id"]
    for cell in body["pairs"][0]:
        login(c, cell["employee_id"])
        for path in (URL, HISTORY):
            assert c.get(path).status_code == 403
        assert c.post(URL + "/test").status_code == 403
        with store.connection() as db:
            assert not db.execute("SELECT * FROM mail_outbox").fetchone()
        assert c.post(
            LIVE + f"/requests/{rid}", json={"approve": True, "accept": True}
        ).is_success
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM mail_outbox").fetchone()[0] == 1


def test_failure_recovery(setup_mail, monkeypatch):
    c, store, body = setup_mail
    assert c.post(LIVE + "/edit", json=body).is_success
    assert c.put(URL, json=dict(CONFIG, enabled=False)).is_success
    assert not outbox.deliver(store)
    assert c.put(URL, json=CONFIG).is_success
    monkeypatch.setattr(outbox, "DELAYS", ())

    def unavailable(*a, **kw):
        raise smtplib.SMTPAuthenticationError(535, b"private")

    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", unavailable)
    assert outbox.deliver(store)
    (row,) = c.get(HISTORY).json()
    assert row["status"] == "failed" and "private" not in row["last_error"]
    assert len(c.get(LIVE).json()["changed"]) == 2
    assert c.post(f"{URL}/{row['event_id']}/retry").is_success
    done = threading.Event()

    def send(*args):
        done.set()
        return [], ""

    monkeypatch.setattr(mailer, "send", send)
    worker = outbox.Worker(store)
    worker.start()
    try:
        assert done.wait(3)
    finally:
        worker.stop()
    assert c.get(HISTORY).json()[0]["status"] == "sent"
    with store.connection(write=True) as db:
        db.execute("UPDATE mail_outbox SET status='sending'")
    worker = outbox.Worker(store)
    worker.start()
    worker.stop()
    assert c.get(HISTORY).json()[0]["status"] == "failed"


def test_off_and_test_mail(setup_mail, monkeypatch):
    c, _store, body = setup_mail
    assert c.put(URL, json=dict(CONFIG, enabled=False)).is_success
    assert c.post(LIVE + "/edit", json=body).is_success
    assert not c.get(HISTORY).json()
    sent = []

    def send(cfg, recipients, *args):
        sent.extend(recipients)
        return [], ""

    monkeypatch.setattr(mailer, "send", send)
    assert c.post(URL + "/test").is_success
    assert sent == [CONFIG["sender"]]
    assert "fake-password" not in c.get(URL).text
    if os.name == "nt":
        secret = mailer.protect("abcdefghabcdefgh")
        assert (
            mailer.protect(secret, True) == "abcdefghabcdefgh"
            and "abcdefgh" not in secret
        )


def test_proposed_and_publication_skip_mail_admin_edit_sends_one(web, monkeypatch):
    c, app, *_ = web
    store = app.state.store
    monkeypatch.setenv("AUTOSHIFT_GMAIL_PASSWORD", "fake")
    assert c.put(URL, json={**CONFIG, "link": "http://intranet:8008"}).is_success
    _, job = draft(web)
    assert action(c, "preview", job).is_success
    pair = [{"day": "2027-01-01", "employee_id": i} for i in (4, 2)]
    board = c.get(PLAN).json()
    assert c.post(
        PLAN + "/edit",
        json={"revision": board["revision"], "pairs": [pair + ["1,3"]], "accept": True},
    ).is_success
    live = publish_current(c)
    assert c.get(HISTORY).json() == []
    with store.connection(write=True) as db:
        seed(db, 2027, app.state.service.context(db, 2027).employees)
        db.execute(
            "UPDATE employee_profiles SET email='demo@example.org',name='First' WHERE employee_id=4"
        )
    cells = [{**cell, "code": code} for cell, code in zip(pair, ["1", "3"])]
    assert c.post(
        LIVE + "/edit",
        json={"revision": live["revision"], "cells": cells, "accept": True},
    ).is_success
    with store.connection(write=True) as db:
        db.execute(
            "UPDATE employee_profiles SET email='other@example.org',name='Second' WHERE employee_id=4"
        )
    sent = []

    def capture(cfg, recipients, subject, body):
        sent.append((recipients, body))
        return [], ""

    monkeypatch.setattr(mailer, "send", capture)
    assert outbox.deliver(store)
    ((addresses, body),) = sent
    assert addresses == ["demo@example.org"] and "First" in body and "Ca 1,3" in body
    assert "http://intranet:8008/#schedule" in body
    assert not outbox.deliver(store)
