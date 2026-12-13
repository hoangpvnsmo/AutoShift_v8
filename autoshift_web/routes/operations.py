"""Operational calendar HTTP endpoints. Solver APIs are administrator-only."""

from typing import Literal
from urllib.parse import quote

from fastapi import Depends, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import Field, StrictBool, StrictInt

from ..excel.reader import MAX_FILE_BYTES
from ..excel.writer import export_month
from ..operations import planning, schedules, swaps
from ..operations.codes import AssignmentCode
from ..operations.state import accepting
from ..schedule_checks.policy import CHECK_RULES, Channel, Policy, RuleSet, policy
from ..service import Conflict
from ..store import now
from .schemas import Input


class Version(Input):
    revision: StrictInt


class Confirm(Version):
    preview: StrictBool = False
    accept: StrictBool = False


class Publication(Version):
    keep: StrictBool = True


class RepairAction(Input):
    action: Literal["preview", "withdraw"]
    expected_job_id: StrictInt | None = None
    expected_version: StrictInt | None = None
    revision: StrictInt | None = None


class Windows(Input):
    months: list[str] = Field(min_length=1, max_length=12)
    opened: StrictBool
    deadline: str | None = None


class Cell(Input):
    day: str
    employee_id: StrictInt


class Registration(Cell):
    until: str | None = None
    code: Literal["BKD", "CT", "DT", "DELETE"]
    note: str = Field(default="", max_length=300)
    revision: StrictInt | None = None


class Assignment(Cell):
    note: str = Field(default="", max_length=300)
    code: AssignmentCode


# Existing clients send two cells. The optional third value selects a merge/split.
Pair = tuple[Cell, Cell] | tuple[Cell, Cell, Literal["1", "3", "1,3", "OFF"]]


class Edit(Confirm):
    pairs: list[Pair] = Field(default_factory=list, max_length=100)
    cells: list[Assignment] = Field(default_factory=list, max_length=100)
    undo: StrictInt | None = None


class Decision(Input):
    preview: StrictBool = False
    approve: StrictBool
    accept: StrictBool = False


def register(app, service, user, admin):
    store = service.store

    @app.get("/api/operations/policy")
    def get_policy(editor: bool = False, current=Depends(admin)):
        with store.connection() as conn:
            saved = policy(conn)
        if editor:
            return {
                "policy": saved,
                "defaults": RuleSet(),
                "labels": {k: v[0] for k, v in CHECK_RULES.items()},
            }
        return saved

    @app.put("/api/operations/policy")
    def put_policy(item: Policy, current=Depends(admin)):
        with store.connection(write=True) as conn:
            if item.revision != policy(conn).revision:
                raise Conflict("Quy tắc đã thay đổi. Tải lại trang.")
            item.revision += 1
            conn.execute(
                "INSERT INTO web_meta VALUES('operating_policy',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (item.model_dump_json(),),
            )
            store.event(
                conn,
                current["username"],
                "Cập nhật quy tắc vận hành",
                detail=item.model_dump_json(),
            )
        return item

    @app.get("/api/operations/index")
    def index(current=Depends(user)):
        with store.connection() as conn:
            rows = store.all(
                conn,
                "SELECT month,current IS NOT NULL AS live,is_open,deadline,revision FROM operation_months ORDER BY month DESC",
            )
            for row in rows:
                row["opened"] = accepting({**row, "current": row["live"]})
            return dict(
                months=rows,
                latest=next((r["month"] for r in rows if r["live"]), None),
                stamp=conn.execute("SELECT max(id) FROM events").fetchone()[0],
                today=now()[:10],
            )

    @app.put("/api/operations/windows")
    def windows(item: Windows, current=Depends(admin)):
        planning.windows(
            service, item.months, item.opened, item.deadline, current["username"]
        )
        return {"ok": True}

    @app.post("/api/months/{month}/registrations")
    def registration(month: str, item: Registration, current=Depends(user)):
        planning.register(service, month, item, current)
        return {"ok": True}

    @app.post("/api/months/{month}/action")
    def action(month: str, item: RepairAction, current=Depends(admin)):
        if item.action == "preview":
            planning.preview(
                service, month, item.expected_job_id, item.revision, current["username"]
            )
        else:
            planning.withdraw(service, month, item.revision, current["username"])
        return {"ok": True}

    @app.get("/api/operations/{month}/{channel}")
    def board(month: str, channel: Channel, current=Depends(user)):
        with store.connection() as conn:
            return schedules.board(
                service, conn, month, channel, current["role"] == "admin"
            )

    @app.post("/api/operations/{month}/publish")
    def publish(month: str, item: Confirm, current=Depends(admin)):
        return schedules.publish(service, month, item, current["username"])

    @app.post("/api/operations/{month}/recall")
    def recall(month: str, item: Publication, current=Depends(admin)):
        schedules.recall(service, month, item, current["username"])
        return {"ok": True}

    @app.post("/api/operations/{month}/import")
    async def upload(
        month: str,
        request: Request,
        filename: str,
        revision: int,
        preview: bool = True,
        accept: bool = False,
        current=Depends(admin),
    ):
        content = bytearray()
        async for chunk in request.stream():
            content.extend(chunk)
            if len(content) > MAX_FILE_BYTES:
                raise ValueError("File Excel vượt quá 5 MB.")
        return await run_in_threadpool(
            schedules.workbook,
            service,
            month,
            bytes(content),
            filename,
            revision,
            preview,
            accept,
            current["username"],
        )

    @app.get("/api/operations/{month}/files/{event_id}")
    def original(month: str, event_id: int, current=Depends(admin)):
        with store.connection() as conn:
            row = store.one(
                conn,
                """SELECT filename,file_data FROM operation_events WHERE month=? AND id=? AND file_data IS NOT NULL
                UNION ALL SELECT filename,file_data FROM month_records WHERE month=? AND id=? AND file_data IS NOT NULL""",
                (month, event_id, month, -event_id),
            )
            if not row:
                raise ValueError("Không tìm thấy file gốc.")
            return Response(
                row["file_data"],
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                headers={
                    "Content-Disposition": "attachment; filename*=UTF-8''"
                    + quote(row["filename"], safe="")
                },
            )

    @app.get("/api/operations/{month}/{channel}/export")
    def export(month: str, channel: Channel, current=Depends(user)):
        with store.connection() as conn:
            view = schedules.board(
                service, conn, month, channel, current["role"] == "admin"
            )
        if not view["schedule"]:
            raise ValueError("Chưa có lịch để xuất.")
        return Response(
            export_month(
                view,
                previous={int(k): v for k, v in view["checks"]["previous"].items()},
            ),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f'attachment; filename="AutoShift-{month}-{channel}.xlsx"'
            },
        )

    @app.post("/api/operations/{month}/{channel}/edit")
    def change(month: str, channel: Channel, item: Edit, current=Depends(user)):
        if sum(map(bool, (item.undo, item.pairs, item.cells))) != 1:
            raise ValueError("Chọn một thao tác.")
        return swaps.edit(service, month, channel, item, current)

    @app.post("/api/operations/{month}/{channel}/requests/{rid}")
    def decide(
        month: str, channel: Channel, rid: int, item: Decision, current=Depends(user)
    ):
        return swaps.decide(service, month, channel, rid, item, current) or {"ok": True}
