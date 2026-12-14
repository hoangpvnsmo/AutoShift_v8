"""Versioned year-specific data for soft objectives and declared OT."""

from typing import Literal

from fastapi import Depends
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from .service import Conflict
from .store import decode, encode


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Preference(Input):
    day: str
    employee_id: StrictInt
    kind: Literal["PREFER", "AVOID"]
    code: Literal["OFF", "WORK", "1", "2", "3"]
    weight: StrictInt = Field(ge=1, le=100)


class Use(Input):
    month: str
    employee_id: StrictInt
    minutes: StrictInt = Field(gt=0, le=100000)


class PriorityData(Input):
    revision: StrictInt = Field(ge=0)
    announced_days: list[str] = Field(default_factory=list, max_length=366)
    preferences: list[Preference] = Field(default_factory=list, max_length=5000)
    planned_use: list[Use] = Field(default_factory=list, max_length=2000)


def read_inputs(conn, year):
    row = conn.execute(
        "SELECT revision,payload_json FROM priority_inputs WHERE year=?", (year,)
    ).fetchone()
    return (
        PriorityData(revision=row[0], **decode(row[1]))
        if row
        else PriorityData(revision=0)
    )


def validate_data(ctx, data):
    if len(set(data.announced_days)) != len(data.announced_days) or set(
        data.announced_days
    ) - set(ctx.days):
        raise ValueError("Ngày công bố trùng nhau hoặc ngoài năm.")
    seen = set()
    for item in data.preferences:
        key = (item.day, item.employee_id, item.code)
        if key in seen or ctx.staff.get(item.day, {}).get(item.employee_id, {}).get(
            "role"
        ) not in ("ADMIN", "SHIFT"):
            raise ValueError(
                "Nguyện vọng trùng hoặc điều độ viên không hoạt động vào ngày đã chọn."
            )
        seen.add(key)
    seen = set()
    for item in data.planned_use:
        key = (item.month, item.employee_id)
        if (
            key in seen
            or ctx.staff.get(item.month + "-01", {})
            .get(item.employee_id, {})
            .get("role")
            != "SHIFT"
        ):
            raise ValueError(
                "Kế hoạch OT trùng hoặc điều độ viên không thuộc nhóm đi ca toàn phần trong tháng."
            )
        seen.add(key)


def scoped_inputs(conn, year, month, workflow, options, order):
    data = read_inputs(conn, year)
    first = (
        month + "-01"
        if workflow in ("repair", "tet_repair")
        else options.get("effective_from")
        or f"{year}-{options.get('start_month', 1):02d}-01"
    )

    def editable(day):
        return day >= first and (
            workflow not in ("repair", "tet_repair") or day[:7] == month
        )

    days = [day for day in data.announced_days if editable(day)]
    if "ANNOUNCED_KEEP" in order and not days:
        raise ValueError(
            "Chưa có ngày công bố trong phạm vi chạy. Hãy bổ sung trong Cấu hình hoặc bỏ mục tiêu giữ ngày đã công bố."
        )
    preferences = (
        [r.model_dump() for r in data.preferences if editable(r.day)]
        if "PREFERENCES" in order
        else []
    )
    if "PREFERENCES" in order and not preferences:
        stored = decode(
            conn.execute(
                "SELECT context_json FROM years WHERE year=?", (year,)
            ).fetchone()[0]
        )
        if not any(
            r["kind"] in {"PREFER", "AVOID"}
            and r["status"] in {"APPROVED", "APPLIED"}
            and editable(r["day"])
            for r in stored["requests"]
        ):
            raise ValueError(
                "Chưa có nguyện vọng trong phạm vi chạy. Hãy bổ sung trong Cấu hình hoặc bỏ mục tiêu nguyện vọng."
            )
    use = {}
    if workflow == "replan":
        for item in data.planned_use:
            if editable(item.month + "-01"):
                use.setdefault(item.month, {})[item.employee_id] = item.minutes
    return dict(
        revision=data.revision,
        announced_days=days if "ANNOUNCED_KEEP" in order else [],
        preferences=preferences,
        planned_use=use,
    )


def attach_inputs(ctx, workflow, inputs, params):
    if workflow != "annual":
        params["announced_days"] = inputs.get("announced_days", [])
    if workflow == "replan":
        params["planned_ot_use"] = {
            m: {int(i): v for i, v in row.items()}
            for m, row in inputs.get("planned_use", {}).items()
        }
    start = min([0] + [r["id"] for r in ctx.requests if isinstance(r.get("id"), int)])
    for index, row in enumerate(inputs.get("preferences", []), 1):
        ctx.requests.append(
            dict(row, id=start - index, status="APPROVED", origin="web_priority")
        )


def register_inputs(app, service, admin):
    store = service.store

    @app.get("/api/years/{year}/priority-inputs")
    def load(year: int, current=Depends(admin)):
        with store.connection() as conn:
            ctx = service.display_context(conn, year)
            return {
                "data": read_inputs(conn, year),
                "people": [
                    {"id": i, "name": name} for i, name in sorted(ctx.employees.items())
                ],
            }

    @app.put("/api/years/{year}/priority-inputs")
    def save(year: int, payload: PriorityData, current=Depends(admin)):
        with store.connection(write=True) as conn:
            validate_data(service.context(conn, year), payload)
            if read_inputs(conn, year).revision != payload.revision:
                raise Conflict("Dữ liệu đã đổi. Tải lại trang trước khi lưu.")
            revision = payload.revision + 1
            conn.execute(
                "INSERT INTO priority_inputs VALUES (?,?,?) ON CONFLICT(year) DO UPDATE SET revision=excluded.revision,payload_json=excluded.payload_json",
                (year, revision, encode(payload.model_dump(exclude={"revision"}))),
            )
            conn.execute(
                "UPDATE years SET generation=generation+1 WHERE year=?", (year,)
            )
            store.event(
                conn,
                current["username"],
                "Lưu ngày công bố, nguyện vọng và kế hoạch OT",
                detail=str(year),
            )
            return {"revision": revision}
