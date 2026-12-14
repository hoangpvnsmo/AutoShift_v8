"""HTTP endpoints for catalog."""

from typing import Literal

from fastapi import Depends, Query, Response

from ..reports import build_report, export_report
from .schemas import Action, Calendar, Clear, NewYear, Personnel, Task


def register(app, store, service, catalog, user, admin):
    @app.post("/api/years")
    def new_year(payload: NewYear, current=Depends(admin)):
        service.create_year(payload.year, current["username"])
        return {"ok": True}

    @app.get("/api/years/{year}")
    def year_summary(year: int, current=Depends(admin)):
        with store.connection() as conn:
            return service.summary(conn, year)

    @app.get("/api/years/{year}/statistics")
    def year_stats(year: int, view: str = "latest", current=Depends(admin)):
        if view not in ("latest", "year"):
            raise ValueError("Chọn loại thống kê hợp lệ.")
        return service.year_statistics(year, view)

    @app.post("/api/years/{year}/clear")
    def clear_year(year: int, payload: Clear, current=Depends(admin)):
        service.clear_year(year, payload.confirmation, current["username"])
        return {"ok": True}

    @app.get("/api/years/{year}/personnel")
    def personnel(year: int, month: str | None = None, current=Depends(user)):
        result = catalog.personnel(
            year, month or f"{year}-01", contacts=current["role"] == "admin"
        )
        if current["role"] != "admin":
            result["accounts"] = []
        return result

    @app.post("/api/years/{year}/personnel")
    def save_person(year: int, payload: Personnel, current=Depends(admin)):
        data = payload.model_dump()
        effective = data.pop("effective_from")
        data["name"] = data["name"].strip()
        if data["role"] == "INACTIVE":
            for key in (
                "leader",
                "can_night",
                "can_morning",
                "can_afternoon",
                "admin_support",
                "admin_holiday_support",
            ):
                data[key] = False
        if data["role"] != "ADMIN":
            data["admin_support"] = False
        return catalog.change_person(year, effective, data, current["username"])

    @app.delete("/api/personnel-changes/{change_id}")
    def delete_change(change_id: int, current=Depends(admin)):
        catalog.remove_pending(change_id, current["username"])
        return {"ok": True}

    @app.get("/api/years/{year}/calendar")
    def get_calendar(year: int, current=Depends(admin)):
        return catalog.calendar(year)

    @app.put("/api/years/{year}/calendar")
    def save_calendar(year: int, payload: Calendar, current=Depends(admin)):
        catalog.save_calendar(
            year,
            [h.model_dump() for h in payload.holidays],
            payload.core_days,
            payload.rules,
            current["username"],
        )
        return {"ok": True}

    def staff_user(current=Depends(user)):
        if current["role"] not in ("admin", "employee"):
            raise PermissionError(
                "Chỉ nhân viên và quản lý được truy cập chức năng này."
            )
        return current

    @app.get("/api/years/{year}/reports")
    def reports(
        year: int,
        month: int | None = Query(None, ge=1, le=12),
        employee: int | None = None,
        group: Literal["SHIFT", "ADMIN"] | None = None,
        code: Literal["CT", "DT"] | None = None,
        excel: bool = False,
        current=Depends(staff_user),
    ):
        report = build_report(service, year, month, employee, group, code)
        if not excel:
            return report
        return Response(
            export_report(report),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f'attachment; filename="AutoShift-ThongKe-{year}.xlsx"'
            },
        )

    @app.get("/api/years/{year}/tasks")
    def tasks(year: int, current=Depends(staff_user)):
        rows = catalog.tasks(year)
        if current["role"] != "admin":
            for row in rows:
                row.pop("created_by", None)
        return rows

    @app.get("/api/years/{year}/overtime-statistics")
    def overtime_stats(year: int, current=Depends(staff_user)):
        # Keep the rest of the annual planning report restricted to managers.
        return [
            {key: row[key] for key in ("employee_id", "name", "shift_ot_minutes")}
            for row in service.year_statistics(year, "latest")
        ]

    @app.post("/api/years/{year}/tasks")
    def add_task(year: int, payload: Task, current=Depends(staff_user)):
        catalog.save_task(
            year,
            payload.employee_id,
            payload.day,
            payload.minutes,
            payload.description,
            current,
        )
        return {"ok": True}

    @app.post("/api/tasks/{task_id}/status")
    def task_status(task_id: int, payload: Action, current=Depends(admin)):
        catalog.task_status(task_id, payload.action, current["username"])
        return {"ok": True}
