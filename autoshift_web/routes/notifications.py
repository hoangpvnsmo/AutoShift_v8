"""Admin-only mail settings and delivery history."""

import os
import re

from fastapi import Depends, Request
from pydantic import BaseModel, SecretStr

from ..notifications import mailer
from ..store import decode, encode


class Config(BaseModel):
    enabled: bool
    sender: str
    link: str = ""
    name: str
    password: SecretStr = SecretStr("")


def public(cfg):
    env = bool(os.getenv("AUTOSHIFT_GMAIL_PASSWORD"))
    return {
        "enabled": cfg["enabled"],
        "sender": cfg["sender"],
        "name": cfg["name"],
        "link": cfg.get("link", ""),
        "configured": env or bool(cfg["secret"]),
        "environment": env,
    }


def register(app, store, admin):
    manager = Depends(admin)

    @app.get("/api/mail")
    def config(current=manager):
        with store.connection() as conn:
            return public(mailer.settings(conn))

    @app.put("/api/mail")
    def save(item: Config, request: Request, current=manager):
        sender = item.sender.strip().lower()
        name = item.name.strip()
        if sender and not re.fullmatch(r"[a-z0-9][a-z0-9.]{0,63}@gmail\.com", sender):
            raise ValueError("Nhập địa chỉ Gmail gửi.")
        if not name.isprintable() or not 1 <= len(name) <= 80:
            raise ValueError("Tên hiển thị từ 1 đến 80 ký tự.")
        link = item.link.strip().rstrip("/")
        if link and not re.fullmatch(
            r"https?://[a-zA-Z0-9.-]{1,253}(:[0-9]{1,5})?", link
        ):
            raise ValueError(
                "Nhập địa chỉ gốc của AutoShift, ví dụ https://lich.example.org"
            )
        password = item.password.get_secret_value().replace(" ", "")
        with store.connection(write=True) as conn:
            cfg = mailer.settings(conn)
            if sender != cfg["sender"]:
                cfg["secret"] = ""
            if password:
                if request.url.scheme != "https" and request.client.host not in (
                    "127.0.0.1",
                    "::1",
                ):
                    raise ValueError("Đặt mật khẩu từ localhost hoặc HTTPS.")
                if not sender or not re.fullmatch("[a-zA-Z0-9]{16}", password):
                    raise ValueError("Cần Gmail và mật khẩu ứng dụng 16 ký tự.")
                cfg["secret"] = mailer.protect(password)
            cfg.update(link=link, sender=sender, name=name, enabled=item.enabled)
            if item.enabled and not (sender and public(cfg)["configured"]):
                raise ValueError("Cần địa chỉ gửi và mật khẩu ứng dụng Gmail.")
            conn.execute(
                "INSERT OR REPLACE INTO web_meta VALUES('gmail',?)", (encode(cfg),)
            )
            store.event(conn, current["username"], "Cấu hình email")
            return public(cfg)

    @app.post("/api/mail/test")
    def test(current=manager):
        with store.connection() as conn:
            cfg = mailer.settings(conn)
        if not cfg["sender"] or not public(cfg)["configured"]:
            raise ValueError("Hãy lưu cấu hình Gmail trước.")
        _, error = mailer.send(
            cfg,
            [cfg["sender"]],
            "[NSMO] Thư thử AutoShift",
            "Đã kết nối dịch vụ gửi email AutoShift.",
        )
        if error:
            raise ValueError(error)
        return {"ok": True}

    @app.get("/api/mail/history")
    def history(current=manager):
        with store.connection() as conn:
            rows = store.all(
                conn,
                """SELECT m.event_id,m.status,m.attempts,m.sent_at,m.recipients,m.remaining,m.last_error,
                e.actor,e.action,e.month,e.stamp FROM mail_outbox m JOIN operation_events e ON e.id=m.event_id
                ORDER BY m.status='failed' DESC,m.event_id DESC LIMIT 200""",
            )
            for row in rows:
                for key in ("recipients", "remaining"):
                    row[key] = decode(row[key])
            return rows

    @app.post("/api/mail/{eid}/retry")
    def retry(eid: int, current=manager):
        with store.connection(write=True) as conn:
            if not mailer.settings(conn)["enabled"]:
                raise ValueError("Hãy bật gửi email trong Cấu hình.")
            if not conn.execute(
                """UPDATE mail_outbox SET status='pending',next_attempt_at=0,attempts=0,last_error=''
                WHERE event_id=? AND status='failed'""",
                (eid,),
            ).rowcount:
                raise ValueError("Chỉ gửi lại được thư lỗi.")
            store.event(conn, current["username"], "Gửi lại email", detail=f"#{eid}")
            return {"ok": True}
