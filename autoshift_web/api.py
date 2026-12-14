"""HTTP boundary only. Scheduling decisions live in service/core Python code."""

import os
import sqlite3
from contextlib import asynccontextmanager
from hmac import compare_digest
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .auth import (
    COOKIE,
    public_user,
    session_user,
)
from .catalog import Catalog
from .jobs import Jobs
from .notifications.outbox import Worker
from .service import Conflict, Service
from .store import ROOT, Store, now


def create_app(database=None, *, bootstrap=True, run_workers=True):
    store = Store(
        database
        or os.getenv("AUTOSHIFT_WEB_DATABASE", ROOT / "data/web/autoshift.sqlite3")
    )
    service, jobs = Service(store), Jobs(store)
    catalog = Catalog(service)
    attempts = {}
    mail = Worker(store)

    @asynccontextmanager
    async def lifespan(app):
        store.initialize()
        if bootstrap:
            service.bootstrap()
        with store.connection(write=True) as conn:
            conn.execute(
                "UPDATE jobs SET status='interrupted',finished_at=?,request_json='{}',"
                "log=log || '\nAPI đã khởi động lại; tác vụ cũ không tự chạy lại.' WHERE status IN ('queued','running')",
                (now(),),
            )
        if run_workers:
            mail.start()
        try:
            yield
        finally:
            if run_workers:
                mail.stop()
            jobs.shutdown()

    app = FastAPI(title="AutoShift Web v8", version="8.6.0", lifespan=lifespan)
    app.state.store, app.state.service, app.state.jobs = store, service, jobs

    @app.exception_handler(Conflict)
    async def conflict_handler(request, exc):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(ValueError)
    async def value_handler(request, exc):
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(PermissionError)
    async def permission_handler(request, exc):
        return JSONResponse(status_code=403, content={"detail": str(exc)})

    @app.exception_handler(sqlite3.IntegrityError)
    async def integrity_handler(request, exc):
        return JSONResponse(
            status_code=409,
            content={
                "detail": "Dữ liệu trùng hoặc không còn phù hợp. Tải lại rồi kiểm tra."
            },
        )

    @app.middleware("http")
    async def same_origin(request, call_next):
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin and urlparse(origin).netloc != request.url.netloc:
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Yêu cầu phải đến từ cùng ứng dụng."},
                )
        response = await call_next(request)
        if (
            request.method in ("POST", "PUT")
            and response.status_code < 300
            and request.url.path.startswith(("/api/operations/", "/api/mail"))
        ):
            mail.wake.set()
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def user(request: Request):
        found = session_user(store, request.cookies.get(COOKIE))
        if not found:
            raise HTTPException(401, "Vui lòng đăng nhập.")
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if not compare_digest(
                request.headers.get("x-csrf-token", ""), found["csrf"]
            ):
                raise HTTPException(403, "Phiên làm việc thay đổi. Đăng nhập lại.")
        return found

    def admin(current=Depends(user)):
        if current["role"] != "admin":
            raise HTTPException(403, "Chức năng dành cho người quản lý.")
        return current

    @app.get("/api/health")
    def health():
        return {"status": "ok", "version": "8.6.0"}

    @app.get("/api/bootstrap")
    def bootstrap_data(current=Depends(user)):
        with store.connection() as conn:
            years = store.all(conn, "SELECT year,demo FROM years ORDER BY year DESC")
            return {
                "years": years,
                "user": public_user(current),
                "today": now()[:10],
                "version": "8.6.0",
            }

    from .routes import accounts, config, months, snapshots
    from .routes import catalog as catalog_routes
    from .routes import jobs as job_routes

    accounts.register(app, store, user, admin, attempts)
    from .routes import operations, notifications

    notifications.register(app, store, admin)

    months.register(app, store, service, admin)
    operations.register(app, service, user, admin)
    catalog_routes.register(app, store, service, catalog, user, admin)
    config.register(app, store, service, admin)
    snapshots.register_snapshots(app, service, admin)
    job_routes.register(app, store, jobs, catalog, user, admin, service, run_workers)

    @app.get("/api/events")
    def events(current=Depends(admin)):
        with store.connection() as conn:
            return store.all(conn, "SELECT * FROM events ORDER BY id DESC LIMIT 200")

    dist = ROOT / "frontend/dist"
    if (dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    else:

        @app.get("/", response_class=HTMLResponse, include_in_schema=False)
        def frontend_setup():
            return HTMLResponse(
                """<!doctype html>
<html lang="vi"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Thiết lập AutoShift</title>
<style>body{font:16px/1.7 'Segoe UI',sans-serif;max-width:680px;margin:8vh auto;
padding:24px;color:#203e53}pre{background:#f2f5f9;padding:18px;overflow:auto}
h1{font-size:26px}code{font-family:Consolas,monospace}</style>
<h1>Giao diện AutoShift chưa được build</h1>
<p>Sau khi clone từ Git, cần cài thư viện và build giao diện trên máy này.</p>
<p>Cài Python 3.12+ và Node.js 22.18+, rồi mở lại Terminal.
Dừng server bằng <strong>Ctrl+C</strong> và chạy trong thư mục dự án:</p>
<pre><code>python setup_web.py
python run_web.py</code></pre>
<p>Sau đó mở lại địa chỉ web vừa được in trong Terminal.</p>
</html>""",
                status_code=503,
            )

    return app


app = create_app()
