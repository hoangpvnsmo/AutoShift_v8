"""HTTP endpoints for months."""

from datetime import date, timedelta

from fastapi import Depends, Response

from ..excel.writer import export_month
from ..store import decode


def register(app, store, service, admin):
    @app.get("/api/months/{month}")
    def month_data(
        month: str,
        view: str = "latest",
        job_id: int | None = None,
        record_id: int | None = None,
        current=Depends(admin),
    ):
        return service.month_view(
            int(month[:4]),
            month,
            view=view,
            job_id=job_id,
            record_id=record_id,
            admin=current["role"] == "admin",
        )

    @app.get("/api/months/{month}/export")
    def export(
        month: str,
        view: str = "latest",
        job_id: int | None = None,
        record_id: int | None = None,
        current=Depends(admin),
    ):
        data = service.month_view(
            int(month[:4]),
            month,
            view=view,
            job_id=job_id,
            record_id=record_id,
            admin=current["role"] == "admin",
        )
        if not data["schedule"]:
            raise ValueError("Chưa có lịch để xuất.")
        # A read-only snapshot of the preceding day makes the Excel file standalone.
        previous_day = (
            date.fromisoformat(month + "-01") - timedelta(days=1)
        ).isoformat()
        with store.connection() as conn:
            ctx = service.context(conn, int(month[:4]))
            previous = ctx.boundary.get(previous_day, {})
            previous_year = int(previous_day[:4])
            if conn.execute(
                "SELECT 1 FROM years WHERE year=?", (previous_year,)
            ).fetchone():
                _, mapping, _ = store.compose(
                    conn, previous_year, operational=view != "year"
                )
                if job_id and previous_year == int(month[:4]):
                    job = store.one(conn, "SELECT * FROM jobs WHERE id=?", (job_id,))
                    mapping = (
                        decode(job["source_months_json"])
                        if job["workflow"] in ("repair", "tet_repair")
                        else store.month_map(conn, job["result_id"])
                    )
                previous_version = mapping.get(previous_day[:7])
                if previous_version:
                    previous = store.version(conn, previous_version)[1].get(
                        previous_day, {}
                    )
        return Response(
            export_month(data, previous=previous),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f'attachment; filename="AutoShift-{month}-{data["kind"]}.xlsx"'
            },
        )
