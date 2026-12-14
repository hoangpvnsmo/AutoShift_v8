"""Application use cases shared by HTTP and the solver worker.

Only selected Repair results and annual revisions feed calculations.
"""

from datetime import date
from pathlib import Path

from autoshift.rules import validate
from autoshift.snapshots import load_snapshot, restore_context
from autoshift.workflows.repair_inputs import code_start, parse_as_of

from . import profiles
from .schedule_checks.requirements import day_inputs
from .store import Store, decode, encode, now


class Conflict(ValueError):
    """A newer source/request exists; never silently overwrite it."""


class Service:
    def __init__(self, store: Store):
        self.store = store

    def bootstrap(self):
        """Import one validated existing annual, or prepare explicit demo inputs.

        The original source files and core SQLite databases are never altered.
        """
        import settings

        with self.store.connection() as conn:
            if conn.execute("SELECT 1 FROM years LIMIT 1").fetchone():
                return
        paths = sorted(
            (Path(settings.DATA) / "annual_runs").glob("*/annual_seed.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if settings.DATABASE:
            paths = []  # Explicit production inputs take priority over demo files.
        source = None
        for path in paths:
            try:
                ctx, schedule = load_snapshot(path, year=settings.YEAR)
                source = path
                break
            except (ValueError, KeyError, OSError):
                continue
        else:
            if settings.DATABASE:
                from contextlib import closing

                from autoshift.context import build_context
                from autoshift.storage.database import connect, require_schema
                from autoshift.storage.repository import Repository

                with closing(connect(settings.DATABASE)) as conn:
                    require_schema(conn)
                    ctx = build_context(
                        Repository(conn),
                        f"{settings.YEAR}-01-01",
                        f"{settings.YEAR}-12-31",
                    )
            else:
                from autoshift.fixtures import demo_context

                ctx = demo_context(holidays=True, shift_count=settings.SHIFT_COUNT)
            schedule = None
        demo = any("synthetic" in str(w).lower() for w in ctx.warnings)
        with self.store.connection(write=True) as conn:
            if conn.execute("SELECT 1 FROM years LIMIT 1").fetchone():
                return
            year = int(ctx.start[:4])
            conn.execute(
                "INSERT INTO years(year,context_json,demo) VALUES(?,?,?)",
                (year, encode(ctx.to_dict()), int(demo)),
            )
            profiles.seed(conn, year, ctx.employees)
            if schedule:
                rid = self.store.save_year(
                    conn, year, schedule, "system", "annual", "Lịch nền năm đã có"
                )
                conn.execute(
                    "UPDATE years SET base_revision_id=?,current_revision_id=? WHERE year=?",
                    (rid, rid, year),
                )
            self.store.event(
                conn,
                "system",
                "Khởi tạo",
                detail=f"Nhập {source.name if source else 'đầu vào năm'}; giữ nguyên dữ liệu nguồn.",
            )

    def create_year(self, year, actor):
        """Production years are built from the prepared core input database."""
        import settings

        if not 2000 <= year <= 2100:
            raise ValueError("Năm phải nằm trong 2000–2100.")
        if not settings.DATABASE:
            raise ValueError(
                "Demo chỉ hỗ trợ năm 2027. Khai báo DATABASE trong settings.py để tạo năm bằng dữ liệu thật."
            )
        from contextlib import closing

        from autoshift.context import build_context
        from autoshift.storage.database import connect, require_schema
        from autoshift.storage.repository import Repository

        with closing(connect(settings.DATABASE)) as source:
            require_schema(source)
            ctx = build_context(Repository(source), f"{year}-01-01", f"{year}-12-31")
        with self.store.connection(write=True) as conn:
            if conn.execute("SELECT 1 FROM years WHERE year=?", (year,)).fetchone():
                raise Conflict("Năm đã tồn tại.")
            conn.execute(
                "INSERT INTO years(year,context_json) VALUES(?,?)",
                (year, encode(ctx.to_dict())),
            )
            profiles.seed(conn, year, ctx.employees)
            self.store.event(conn, actor, "Tạo năm", detail=str(year))

    def context(self, conn, year):
        return restore_context(decode(self.store.year(conn, year)["context_json"]))

    @staticmethod
    def protect_elapsed(ctx, before, after):
        stamp = parse_as_of(now())
        for day, row in before.items():
            for i, code in row.items():
                if after.get(day, {}).get(i) == code:
                    continue
                elapsed = day < stamp.date().isoformat() or (
                    code not in ("OFF", "BKD")
                    and code_start(day, code, ctx.months[day[:7]]["rules"]) <= stamp
                )
                if elapsed:
                    raise Conflict(
                        f"Không áp dụng thay đổi vào ca đã bắt đầu: {day}, điều độ viên {i}."
                    )

    def display_context(self, conn, year):
        return profiles.apply_names(conn, year, self.context(conn, year))

    def repair_context(self, conn, year, schedule):
        ctx = self.context(conn, year)
        # Web approval is a separate lifecycle. The core adapter only receives a
        # reopened computational context; physical-time and LOCK protection stay.
        for config in ctx.months.values():
            config.update(
                v0_id=None,
                v1_id=None,
                v2_id=None,
                v1_approved_at=None,
                v1_approved_by=None,
            )
        ctx.reference_versions = {}
        ctx.reference = {}
        return ctx

    def summary(self, conn, year):
        data, mapping, schedule = self.store.compose(conn, year)
        months = []
        for n in range(1, 13):
            month = f"{year}-{n:02}"
            state = self.store.state(conn, month)
            count = conn.execute(
                "SELECT count(*) FROM registrations WHERE month=?", (month,)
            ).fetchone()[0]
            months.append(
                {
                    **state,
                    "planned": month in mapping,
                    "registration_count": count,
                    "current": (
                        self.store.one(
                            conn,
                            "SELECT current FROM operation_months WHERE month=?",
                            (month,),
                        )
                        or {}
                    ).get("current"),
                }
            )
        revisions = self.store.all(
            conn, "SELECT * FROM year_revisions WHERE year=? ORDER BY id DESC", (year,)
        )
        return {
            "year": year,
            "generation": data["generation"],
            "demo": bool(data["demo"]),
            "base_revision_id": data["base_revision_id"],
            "current_revision_id": data["current_revision_id"],
            "months": months,
            "revisions": revisions,
        }

    def month_view(
        self, year, month, *, view="latest", job_id=None, admin=False, record_id=None
    ):
        if month[:4] != str(year):
            raise ValueError("Tháng không thuộc năm đang chọn.")
        date.fromisoformat(month + "-01")
        if job_id and view in ("display", "official", "approved"):
            raise ValueError("Xem kết quả tác vụ riêng với lịch chốt/chính thức.")
        with self.store.connection() as conn:
            data, mapping, full = self.store.compose(conn, year)
            ctx = self.context(conn, year)
            state = self.store.state(conn, month)
            current_draft = (
                self.store.one(
                    conn, "SELECT * FROM jobs WHERE id=?", (state["draft_job_id"],)
                )
                if state["draft_job_id"]
                else None
            )
            draft_ready = bool(
                current_draft
                and current_draft["status"] == "succeeded"
                and current_draft["result_id"] == state["draft_id"]
                and current_draft["request_generation"] == state["request_generation"]
                and (
                    current_draft["applied"]
                    or current_draft["source_generation"] == data["generation"]
                )
            )
            from .operations.state import state as operation_state

            operation = operation_state(conn, month)
            state.update(
                operation_revision=operation["revision"],
                current=operation["current"],
                can_withdraw=bool(operation["rollback_json"]),
                source_job=operation["source_job"],
            )
            plan_id = self.store.month_map(conn, data["current_revision_id"]).get(month)
            vid = state["visible_id"] or mapping.get(month)
            kind, status = state["visible_kind"], state["visible_status"]
            source_id = None
            # Opening the planning screen should never hide pending registrations
            # behind an old result. Explicit job selection still allows comparison.
            if view == "planning":
                if not admin:
                    raise PermissionError("Chỉ quản lý được xem kế hoạch tháng.")
                if not job_id and draft_ready and not current_draft["applied"]:
                    job_id = current_draft["id"]
                view = "latest"
            selected_repair = None
            if view not in ("year", "latest", "repair") or record_id:
                raise ValueError("Chọn đúng loại lịch kế hoạch.")
            if view == "year":
                vid, kind, status = plan_id, "year", "planned"
            elif view == "repair":
                vid = (state["draft_id"] if admin else state["published_id"]) or plan_id
                kind, status = "repair", state["repair_status"]
                source_id = state["draft_source_id"]
                if admin and current_draft and not job_id:
                    selected_repair = current_draft
                    job = current_draft
                    if not job["applied"]:
                        raw = ctx.to_dict()
                        raw.update(decode(job["result_context_patch"]))
                        ctx = restore_context(raw)
            if job_id:
                if not admin:
                    raise PermissionError(
                        "Chỉ người quản lý được xem kết quả chưa công bố."
                    )
                job = self.store.one(
                    conn, "SELECT * FROM jobs WHERE id=? AND year=?", (job_id, year)
                )
                if not job or job["status"] != "succeeded":
                    raise ValueError("Chưa có kết quả hợp lệ.")
                raw = ctx.to_dict()
                raw.update(decode(job["result_context_patch"]))
                ctx = restore_context(raw)
                source_mapping = decode(job["source_months_json"])
                if job["workflow"] in ("repair", "tet_repair"):
                    if job["month"] != month:
                        raise ValueError("Kết quả thuộc tháng khác.")
                    selected_repair = job
                    vid, kind, status = job["result_id"], "repair", "draft"
                    source_id = source_mapping.get(month)
                    if not source_id and job_id == state["draft_job_id"]:
                        source_id = state["draft_source_id"]
                else:
                    candidate_map = self.store.month_map(conn, job["result_id"])
                    full = {}
                    for candidate_vid in candidate_map.values():
                        full.update(self.store.version(conn, candidate_vid)[1])
                    vid, kind, status = candidate_map.get(month), "year", "draft"
                    source_id = source_mapping.get(month)
            profiles.apply_names(conn, year, ctx)
            chosen = self.store.version(conn, vid)[1] if vid else {}
            old = self.store.version(conn, source_id)[1] if source_id else chosen
            days = [d for d in ctx.days if d[:7] == month]
            ids = sorted(
                {i for d in days for i in ctx.staff[d]}
                | {i for row in chosen.values() for i in row}
            )
            staff = []
            for i in ids:
                active = next(
                    (
                        ctx.staff[d][i]
                        for d in days
                        if i in ctx.staff[d] and ctx.staff[d][i]["role"] != "INACTIVE"
                    ),
                    None,
                )
                if active is None and any(i in row for row in chosen.values()):
                    # A saved roster can still contain a person who has since
                    # left the team. Keep their row visible in history/export.
                    active = next(
                        (
                            ctx.staff[d][i]
                            for d in reversed(ctx.days)
                            if i in ctx.staff[d]
                            and ctx.staff[d][i]["role"] != "INACTIVE"
                        ),
                        None,
                    )
                    if active is None:
                        active = {"employee_id": i, "role": "SHIFT", "leader": False}
                if active:
                    staff.append(
                        {**active, "id": i, "name": ctx.employees.get(i, str(i))}
                    )
            registrations = self.store.all(
                conn,
                "SELECT * FROM registrations WHERE month=? ORDER BY day,employee_id",
                (month,),
            )
            statistics_warning = ""
            before_stats = []
            try:
                stats = (
                    self.statistics(ctx, {**full, **chosen}) if full and chosen else []
                )
            except ValueError:
                stats = []
                statistics_warning = "Bản lịch cũ khác cơ cấu điều độ viên hiện tại; chỉ hiển thị lịch, không tính lại công theo cơ cấu mới."
            if selected_repair and not source_id:
                statistics_warning = "Thiếu lịch nguồn của lần chạy này. Chỉ hiển thị kết quả sau Repair."
            elif selected_repair and stats:
                try:
                    before_stats = (
                        self.statistics(ctx, {**full, **old})
                        if source_id != vid
                        else stats
                    )
                except ValueError:
                    statistics_warning = "Không thể tính tổng trước Repair với cơ cấu điều độ viên hiện tại."
            return {
                "year": year,
                "month": month,
                "version_id": vid,
                "kind": kind,
                "status": status,
                "days": [day_inputs(ctx, d) for d in days],
                "employees": staff,
                "schedule": chosen,
                "before": old,
                "registrations": registrations,
                "statistics": [r for r in stats if r["month"] == month],
                "before_statistics": [r for r in before_stats if r["month"] == month],
                "state": state,
                "generation": data["generation"],
                "demo": bool(data["demo"]),
                "statistics_warning": statistics_warning,
                "draft_ready": draft_ready,
                "repair_job_id": selected_repair["id"] if selected_repair else None,
                "registrations_changed": bool(
                    (selected_repair or current_draft)
                    and (selected_repair or current_draft)["request_generation"]
                    != state["request_generation"]
                ),
            }

    @staticmethod
    def statistics(ctx, schedule):
        from autoshift.domain.overtime import SHIFT_MINUTES
        from autoshift.metrics.credit import WORK, monthly_credits

        credits = monthly_credits(ctx, schedule)
        rows = []
        today = now()[:10]
        for month, people in credits.items():
            for i, credit in people.items():
                days = [d for d in ctx.days if d[:7] == month and i in schedule[d]]
                shift_ot = sum(
                    SHIFT_MINUTES.get(schedule[d][i], 0)
                    for d in days
                    if ctx.staff[d][i]["role"] == "SHIFT"
                )
                extra = sum(
                    t["minutes"]
                    for t in ctx.overtime_entries
                    if t["employee_id"] == i
                    and t["day"][:7] == month
                    and t["status"] == "CONFIRMED"
                )
                holiday_work = sum(
                    d in ctx.holidays and schedule[d][i] in ("1", "2", "3")
                    for d in days
                )
                past = sum(
                    d < today and schedule[d][i] in WORK[ctx.staff[d][i]["role"]]
                    for d in days
                )
                rows.append(
                    {
                        "month": month,
                        "employee_id": i,
                        "name": ctx.employees.get(i, str(i)),
                        **credit,
                        "holiday_work": holiday_work,
                        "past_work": past,
                        "future_work": credit["basic_work"] - past,
                        "shift_ot_minutes": shift_ot,
                        "task_ot_minutes": extra,
                        "q": credit["basic_work"] + (shift_ot + extra) / 480,
                    }
                )
        return rows

    def year_statistics(self, year, view="latest"):
        with self.store.connection() as conn:
            data, mapping, schedule = self.store.compose(
                conn, year, operational=view != "year"
            )
            if not schedule:
                return []
            ctx = self.display_context(conn, year)
            return self.annual_totals(ctx, schedule)

    def annual_totals(self, ctx, schedule):
        people = {}
        for row in self.statistics(ctx, schedule):
            target = people.setdefault(
                row["employee_id"],
                {
                    "employee_id": row["employee_id"],
                    "name": row["name"],
                    "basic_work": 0,
                    "standard_work": 0,
                    "holiday_work": 0,
                    "past_work": 0,
                    "future_work": 0,
                    "shift_ot_minutes": 0,
                    "task_ot_minutes": 0,
                    "q": 0,
                    "quota_complete": True,
                    "counts": {},
                },
            )
            for key in (
                "basic_work",
                "holiday_work",
                "past_work",
                "future_work",
                "shift_ot_minutes",
                "task_ot_minutes",
                "q",
            ):
                target[key] += row[key]
            if row["standard_work"] is None:
                target["quota_complete"] = False
            else:
                target["standard_work"] += row["standard_work"]
            for code, count in row["counts"].items():
                target["counts"][code] = target["counts"].get(code, 0) + count
        return list(people.values())

    def apply_year(self, job_id, actor):
        with self.store.connection(write=True) as conn:
            job = self.store.one(conn, "SELECT * FROM jobs WHERE id=?", (job_id,))
            if (
                not job
                or job["status"] != "succeeded"
                or job["workflow"] not in ("annual", "year_balance", "replan")
            ):
                raise ValueError("Không có phương án năm hợp lệ.")
            if job["applied"]:
                raise Conflict("Phương án này đã được áp dụng.")
            year = self.store.year(conn, job["year"])
            if year["generation"] != job["source_generation"]:
                raise Conflict(
                    "Lịch/dữ liệu đã thay đổi sau khi chạy. Cần chạy lại từ nguồn mới."
                )
            mapping = self.store.month_map(conn, job["result_id"])
            for month, vid in mapping.items():
                state = self.store.state(conn, month)
                if state["published_id"] and state["published_id"] != vid:
                    raise Conflict(
                        f"Phương án thay đổi tháng {month} đã công bố. Không tự ghi đè lịch vận hành; điều chỉnh phạm vi và chạy lại."
                    )
            raw = decode(year["context_json"])
            raw.update(decode(job["result_context_patch"]))
            _, _, before = self.store.compose(conn, job["year"])
            candidate = {}
            for version_id in mapping.values():
                candidate.update(self.store.version(conn, version_id)[1])
            self.protect_elapsed(self.context(conn, job["year"]), before, candidate)
            checked = validate(restore_context(raw), candidate)
            if not checked.valid:
                raise ValueError("Phương án không còn hợp lệ với dữ liệu hiện tại.")
            conn.execute(
                "UPDATE years SET current_revision_id=?,base_revision_id=coalesce(base_revision_id,?),"
                "context_json=?,generation=generation+1 WHERE year=?",
                (job["result_id"], job["result_id"], encode(raw), job["year"]),
            )
            conn.execute(
                "UPDATE jobs SET applied=1,result_context_patch='{}' WHERE id=?",
                (job_id,),
            )
            if job["workflow"] == "replan":
                profiles.seed(conn, job["year"], raw["employees"])
                conn.execute(
                    "UPDATE personnel_changes SET state='applied' WHERE year=? AND state='pending'",
                    (job["year"],),
                )
            self.store.event(
                conn,
                actor,
                "Áp dụng kế hoạch năm",
                detail=f"{job['year']} · #{job['result_id']}",
            )

    def clear_year(self, year, confirmation, actor):
        if confirmation != f"XOA {year}":
            raise ValueError(f"Nhập chính xác XOA {year} để xác nhận.")
        with self.store.connection(write=True) as conn:
            if conn.execute(
                "SELECT 1 FROM jobs WHERE year=? AND status IN ('queued','running')",
                (year,),
            ).fetchone():
                raise Conflict("Dừng tác vụ đang chạy trước khi xóa năm.")
            self.store.year(conn, year)
            conn.execute(
                "UPDATE years SET base_revision_id=NULL,current_revision_id=NULL,generation=generation+1 WHERE year=?",
                (year,),
            )
            for table in ("operation_requests", "operation_events", "operation_months"):
                conn.execute(f"DELETE FROM {table} WHERE month LIKE ?", (f"{year}-%",))
            conn.execute("DELETE FROM registrations WHERE month LIKE ?", (f"{year}-%",))
            conn.execute("DELETE FROM month_states WHERE month LIKE ?", (f"{year}-%",))
            conn.execute("DELETE FROM month_records WHERE month LIKE ?", (f"{year}-%",))
            conn.execute("DELETE FROM swap_requests WHERE month LIKE ?", (f"{year}-%",))
            conn.execute(
                "DELETE FROM revision_months WHERE month LIKE ?", (f"{year}-%",)
            )
            # Parents must be removed from the leaves first (foreign keys stay on).
            for row in conn.execute(
                "SELECT id FROM year_revisions WHERE year=? ORDER BY id DESC", (year,)
            ).fetchall():
                conn.execute("DELETE FROM year_revisions WHERE id=?", (row[0],))
            conn.execute(
                "DELETE FROM month_versions WHERE month LIKE ?", (f"{year}-%",)
            )
            conn.execute(
                "DELETE FROM job_audits WHERE job_id IN (SELECT id FROM jobs WHERE year=?)",
                (year,),
            )
            conn.execute("DELETE FROM priority_inputs WHERE year=?", (year,))
            conn.execute("DELETE FROM extra_tasks WHERE year=?", (year,))
            conn.execute("DELETE FROM personnel_changes WHERE year=?", (year,))
            conn.execute(
                "UPDATE jobs SET result_id=NULL,result_context_patch='{}' WHERE year=?",
                (year,),
            )
            raw = decode(self.store.year(conn, year)["context_json"])
            # Drop profiles for cancelled new hires, retaining the actual roster.
            conn.executemany(
                "DELETE FROM employee_profiles WHERE year=? AND employee_id=? AND standalone=0",
                [
                    (year, pid)
                    for pid in profiles.load_profiles(conn, year)
                    if str(pid) not in raw["employees"]
                ],
            )
            raw["requests"] = []
            raw["overtime_entries"] = []
            conn.execute(
                "UPDATE years SET context_json=? WHERE year=?", (encode(raw), year)
            )
            self.store.event(
                conn,
                actor,
                "Xóa lịch năm",
                detail=f"{year}; giữ cấu hình điều độ viên/quy tắc và nhật ký chạy.",
            )
