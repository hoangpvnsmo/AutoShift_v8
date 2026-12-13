from datetime import date

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from ..store import decode, now


class JobInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workflow: str
    year: StrictInt
    month: str | None = None
    start_month: StrictInt | None = None
    effective_from: str | None = None
    staff_per_shift: StrictInt | None = Field(default=None, ge=1)
    simulation_as_of: str | None = None


def register(app, store, jobs, catalog, user, admin, service, run_workers):
    @app.get("/api/jobs")
    def list_jobs(current=Depends(admin)):
        jobs.reap()
        with store.connection() as conn:
            return store.all(
                conn,
                "SELECT id,workflow,year,month,status,actor,created_at,finished_at,result_id,applied FROM jobs ORDER BY id DESC LIMIT 100",
            )

    @app.get("/api/jobs/{job_id}")
    def job_detail(job_id: int, current=Depends(admin)):
        jobs.reap()
        with store.connection() as conn:
            result = store.one(
                conn,
                "SELECT id,workflow,year,month,status,actor,created_at,finished_at,result_id,applied,report_json,log FROM jobs WHERE id=?",
                (job_id,),
            )
            if not result:
                raise HTTPException(404, "Không tìm thấy lần chạy.")
            result["report"] = decode(result.pop("report_json"))
            return result

    @app.get("/api/jobs/{job_id}/audit")
    def download_audit(job_id: int, current=Depends(admin)):
        from fastapi import Response

        with store.connection() as conn:
            row = store.one(
                conn, "SELECT audit_json FROM job_audits WHERE job_id=?", (job_id,)
            )
            if not row:
                raise HTTPException(404, "Không có dữ liệu đối soát cho lần chạy này.")
            return Response(
                row["audit_json"],
                media_type="application/json",
                headers={
                    "Content-Disposition": f'attachment; filename="AutoShift-audit-{job_id}.json"'
                },
            )

    @app.post("/api/jobs", status_code=202)
    def submit_job(payload: JobInput, current=Depends(admin)):
        if not run_workers:
            raise HTTPException(503, "Worker bị tắt trong môi trường kiểm thử.")
        options = {"as_of": now()}
        if payload.staff_per_shift is not None:
            if payload.workflow != "replan":
                raise ValueError("Chỉ REPLAN được thay đổi định biên.")
            options["staff_per_shift"] = payload.staff_per_shift
        if payload.workflow == "year_balance":
            if payload.start_month is None or not 2 <= payload.start_month <= 12:
                raise ValueError("Balance cần tháng bắt đầu từ 2–12.")
            first = f"{payload.year}-{payload.start_month:02}-01"
            if first < now()[:10]:
                raise ValueError("Balance chỉ mở từ một đầu tháng chưa qua.")
            options["start_month"] = payload.start_month
        if payload.workflow == "replan":
            if (
                not payload.effective_from
                or date.fromisoformat(payload.effective_from).day != 1
                or payload.effective_from[:4] != str(payload.year)
            ):
                raise ValueError(
                    "Replan cần ngày hiệu lực đầu tháng trong năm đã chọn."
                )
            if payload.effective_from < now()[:10]:
                raise ValueError("Không replan phần thời gian đã qua.")
            options["effective_from"] = payload.effective_from
        if payload.simulation_as_of:
            with store.connection() as conn:
                if not store.year(conn, payload.year)["demo"]:
                    raise ValueError(
                        "Chỉ dữ liệu mẫu mới được chọn thời điểm mô phỏng."
                    )
            from autoshift.workflows.repair_inputs import parse_as_of

            options["as_of"] = parse_as_of(payload.simulation_as_of).isoformat()
        if payload.workflow == "tet_repair":
            options["core_days"] = [
                d
                for d in catalog.calendar(payload.year)["core_days"]
                if d[:7] == payload.month
            ]
            if not options["core_days"]:
                raise ValueError("Chưa chọn ngày lõi lễ cho tháng này trong Cấu hình.")
        return {
            "id": jobs.submit(
                payload.workflow,
                payload.year,
                payload.month,
                options,
                current["username"],
            )
        }

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel(job_id: int, current=Depends(admin)):
        jobs.cancel(job_id, current["username"])
        return {"ok": True}

    @app.post("/api/jobs/{job_id}/apply")
    def apply(job_id: int, current=Depends(admin)):
        service.apply_year(job_id, current["username"])
        return {"ok": True}
