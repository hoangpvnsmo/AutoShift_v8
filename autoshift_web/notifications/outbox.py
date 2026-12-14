"""Durable deliveries for the single AutoShift web process."""

import logging
import threading
import time

from ..profiles import load_profiles, swap_recipients
from ..store import decode, encode, now
from . import mailer, templates

DELAYS = (30, 120, 600)


def enqueue(conn, event_id, year, changes):
    if not mailer.settings(conn)["enabled"]:
        return
    affected = {x["employee_id"] for x in changes}
    directory = load_profiles(conn, year)
    addresses = swap_recipients(conn, year, affected, directory)
    names = {i: directory[i]["name"] for i in affected if i in directory}
    conn.execute(
        """INSERT INTO mail_outbox(event_id,recipients,remaining,names,status)
        VALUES(?,?,?,?,?)""",
        (
            event_id,
            encode(addresses),
            encode(addresses),
            encode(names),
            "pending" if addresses else "skipped",
        ),
    )


def deliver(store):
    with store.connection() as conn:
        config = mailer.settings(conn)
        if not config["enabled"]:
            return False
        event = store.one(
            conn,
            """SELECT m.*,e.month,e.action,e.actor,e.stamp,e.changes
        FROM mail_outbox m JOIN operation_events e ON e.id=m.event_id
        WHERE m.status='pending' AND m.next_attempt_at<=? ORDER BY m.event_id LIMIT 1""",
            (int(time.time()),),
        )
    if not event:
        return False
    eid = event["event_id"]
    subject, body = templates.render(event, config.get("link"))
    with store.connection(write=True) as conn:
        if not conn.execute(
            "UPDATE mail_outbox SET status='sending',attempts=attempts+1 WHERE event_id=? AND status='pending'",
            (eid,),
        ).rowcount:
            return False
    remaining = decode(event["remaining"])
    try:
        remaining, error = mailer.send(config, remaining, subject, body)
    except Exception:  # noqa: BLE001 - isolate transport failures without exposing secrets
        error = "Lỗi xử lý thư. Kiểm tra cấu hình gửi."
    status = "sent"
    due = 0
    if remaining:
        index = event["attempts"]
        status = "failed"
        if index < len(DELAYS):
            status = "pending"
            due = int(time.time()) + DELAYS[index]
    with store.connection(write=True) as conn:
        conn.execute(
            """UPDATE mail_outbox SET remaining=?,status=?,next_attempt_at=?,sent_at=?,last_error=?
        WHERE event_id=? AND status='sending'""",
            (encode(remaining), status, due, None if remaining else now(), error, eid),
        )
    return True


class Worker:
    def __init__(self, store):
        self.store = store
        self.wake = threading.Event()
        self.stopped = False
        self.thread = threading.Thread(target=self.run, daemon=True, name="mail-outbox")

    def start(self):
        with self.store.connection(write=True) as conn:
            # SMTP may have accepted the message just before a crash.
            conn.execute(
                """UPDATE mail_outbox SET status='failed',last_error='Bị gián đoạn. Kiểm tra thư đã gửi trước khi thử lại.' WHERE status='sending'"""
            )
        self.thread.start()

    def run(self):
        while not self.stopped:
            self.wake.clear()
            try:
                if deliver(self.store):
                    continue
            except Exception:
                logging.getLogger(__name__).exception("Mail queue unavailable")
            self.wake.wait(10)

    def stop(self):
        self.stopped = True
        self.wake.set()
        self.thread.join(15)
