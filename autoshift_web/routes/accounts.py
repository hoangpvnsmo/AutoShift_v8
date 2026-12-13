"""HTTP endpoints for accounts."""

import os
import time
from hashlib import sha256

from fastapi import Depends, HTTPException, Request, Response

from ..auth import (
    COOKIE,
    create_session,
    password_hash,
    password_matches,
    public_user,
)
from ..service import Conflict
from .schemas import Account, Credentials, Setup


def register(app, store, user, admin, attempts):
    @app.get("/api/auth/state")
    def auth_state():
        with store.connection() as conn:
            return {
                "setup_required": not bool(
                    conn.execute("SELECT 1 FROM users LIMIT 1").fetchone()
                )
            }

    def login_response(conn, row, response):
        token, csrf = create_session(store, conn, row["id"])
        response.set_cookie(
            COOKIE,
            token,
            httponly=True,
            samesite="strict",
            max_age=43200,
            secure=os.getenv("AUTOSHIFT_COOKIE_SECURE") == "1",
        )
        return {"user": public_user(row), "csrf": csrf}

    @app.post("/api/auth/setup")
    def setup(payload: Setup, response: Response):
        hashed = password_hash(payload.password)
        with store.connection(write=True) as conn:
            if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
                raise Conflict("Tài khoản quản lý đã được tạo. Hãy đăng nhập.")
            uid = conn.execute(
                "INSERT INTO users(username,name,password_hash,role) VALUES(?,?,?,'admin')",
                (payload.username, payload.name.strip(), hashed),
            ).lastrowid
            row = store.one(conn, "SELECT * FROM users WHERE id=?", (uid,))
            return login_response(conn, row, response)

    @app.post("/api/auth/login")
    def login(payload: Credentials, response: Response, request: Request):
        key = (
            request.client.host if request.client else "local",
            payload.username.lower(),
        )
        recent = [t for t in attempts.get(key, []) if t > time.monotonic() - 300]
        if len(recent) >= 8:
            raise HTTPException(429, "Đăng nhập sai nhiều lần. Thử lại sau 5 phút.")
        with store.connection(write=True) as conn:
            row = store.one(
                conn,
                "SELECT * FROM users WHERE username=? AND active=1",
                (payload.username,),
            )
            if not row or not password_matches(payload.password, row["password_hash"]):
                attempts[key] = recent + [time.monotonic()]
                raise HTTPException(401, "Tên đăng nhập hoặc mật khẩu không đúng.")
            attempts.pop(key, None)
            return login_response(conn, row, response)

    @app.get("/api/auth/me")
    def me(current=Depends(user)):
        return {"user": public_user(current), "csrf": current["csrf"]}

    @app.post("/api/auth/logout")
    def logout(request: Request, response: Response, current=Depends(user)):
        with store.connection(write=True) as conn:
            conn.execute(
                "DELETE FROM sessions WHERE token_hash=?",
                (sha256(request.cookies[COOKIE].encode()).hexdigest(),),
            )
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @app.post("/api/accounts")
    def create_account(payload: Account, current=Depends(admin)):
        if payload.role not in ("admin", "employee", "viewer") or (
            payload.role == "employee" and not payload.employee_id
        ):
            raise ValueError("Nhân viên cần liên kết ID điều độ viên.")
        with store.connection(write=True) as conn:
            conn.execute(
                "INSERT INTO users(username,name,password_hash,role,employee_id) VALUES(?,?,?,?,?)",
                (
                    payload.username,
                    payload.name.strip(),
                    password_hash(payload.password),
                    payload.role,
                    payload.employee_id,
                ),
            )
            store.event(
                conn, current["username"], "Tạo tài khoản", detail=payload.username
            )
        return {"ok": True}
