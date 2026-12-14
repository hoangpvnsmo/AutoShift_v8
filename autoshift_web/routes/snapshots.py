"""Admin-only transfer of independently validated, complete annual snapshots."""

from fastapi import Depends, Request, Response
from fastapi.concurrency import run_in_threadpool

from autoshift.rules import validate
from autoshift.snapshots import snapshot_from_data

from .. import profiles
from ..service import Conflict
from ..store import decode, encode


def register_snapshots(app, service, admin):
    store = service.store

    @app.get("/api/years/{year}/snapshot")
    def export(year: int, current=Depends(admin)):
        with store.connection() as conn:
            ctx = service.display_context(conn, year)
            _, _, roster = store.compose(conn, year)
        if not roster:
            raise ValueError("Năm chưa có lịch nền.")
        audit = validate(ctx, roster)
        if not audit.valid:
            raise ValueError("Lịch năm chưa qua kiểm định.")
        payload = dict(
            context=ctx.to_dict(), schedule=roster, validation=audit.to_dict()
        )
        return Response(
            encode(payload),
            media_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="AutoShift-{year}.json"'
            },
        )

    def save(year, raw, actor):
        try:
            ctx, roster = snapshot_from_data(decode(raw), year=year)
            synthetic = any("synthetic" in str(item).lower() for item in ctx.warnings)
        except (
            TypeError,
            KeyError,
            IndexError,
            AttributeError,
            ValueError,
            OverflowError,
            RecursionError,
        ) as exc:
            raise ValueError(
                "Tệp phải là lịch AutoShift JSON hợp lệ và đủ 12 tháng của năm được chọn."
            ) from exc
        with store.connection(write=True) as conn:
            old = store.one(conn, "SELECT * FROM years WHERE year=?", (year,))
            if old:
                if (
                    not old["demo"]
                    or old["current_revision_id"]
                    or old["base_revision_id"]
                ):
                    raise Conflict(
                        "Năm đã tồn tại. Không ghi đè dữ liệu hoặc lịch đã dùng."
                    )
                if conn.execute(
                    "SELECT 1 FROM users WHERE employee_id IS NOT NULL"
                ).fetchone():
                    raise Conflict(
                        "Cần kiểm tra tài khoản đã liên kết với mã nhân viên mẫu trước khi thay dữ liệu."
                    )
                conn.execute(
                    "UPDATE years SET context_json=?,demo=?,generation=generation+1 WHERE year=?",
                    (encode(ctx.to_dict()), int(synthetic), year),
                )
            else:
                conn.execute(
                    "INSERT INTO years(year,context_json,demo) VALUES(?,?,?)",
                    (year, encode(ctx.to_dict()), int(synthetic)),
                )
            if old:
                conn.execute("DELETE FROM employee_profiles WHERE year=?", (year,))
            profiles.seed(conn, year, ctx.employees)
            rid = store.save_year(
                conn, year, roster, actor, "annual", "Nhập lịch năm đã kiểm định"
            )
            conn.execute(
                "UPDATE years SET base_revision_id=?,current_revision_id=? WHERE year=?",
                (rid, rid, year),
            )
            store.event(conn, actor, "Nhập lịch nền từ JSON", detail=str(year))
        return {"year": year, "revision": rid}

    @app.post("/api/years/{year}/snapshot")
    async def upload(year: int, request: Request, current=Depends(admin)):
        if not 2000 <= year <= 2100:
            raise ValueError("Chọn năm từ 2000 tới 2100.")
        content = bytearray()
        async for chunk in request.stream():
            content.extend(chunk)
            if len(content) > 32 * 1024 * 1024:
                raise ValueError("Tệp lịch vượt 32 MB.")
        return await run_in_threadpool(save, year, content, current["username"])
