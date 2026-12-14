"""Personnel, holiday calendar and extra-task input operations."""

from copy import deepcopy
from datetime import date

from autoshift.rules import validate
from autoshift.workflows.replan_inputs import apply_changes

from . import profiles
from .store import decode, encode, now


class Catalog:
    def __init__(self, service):
        self.service, self.store = service, service.store

    def personnel(self, year, month, *, contacts=False):
        with self.store.connection() as conn:
            ctx = self.service.context(conn, year)
            day = month + "-01"
            if day not in ctx.staff:
                raise ValueError("Tháng không thuộc năm.")
            directory = profiles.load_profiles(conn, year)
            people = []
            staff = ctx.staff[day]
            independent = {
                i
                for i, r in directory.items()
                if r["standalone"] and i not in ctx.employees
            }
            for i in sorted(staff.keys() | independent):
                info = directory.get(i, {})
                person = {
                    **staff.get(i, {"role": "INACTIVE"}),
                    "id": i,
                    "name": info.get("name", ctx.employees.get(i)),
                    "job_title": info.get("job_title", ""),
                    "standalone": i in independent,
                }
                if contacts:
                    person.update(
                        email=info.get("email", ""),
                        notify_all_swaps=bool(info.get("notify_all_swaps")),
                    )
                people.append(person)
            pending = self.store.all(
                conn,
                "SELECT * FROM personnel_changes WHERE year=? AND state='pending' ORDER BY effective_from,id",
                (year,),
            )
            for item in pending:
                item["person"] = decode(item.pop("payload_json"))
                if item["employee_id"] in directory:
                    item["person"]["name"] = directory[item["employee_id"]]["name"]
            accounts = self.store.all(
                conn,
                "SELECT id,username,name,role,employee_id,active FROM users ORDER BY id",
            )
            return {"people": people, "pending": pending, "accounts": accounts}

    def change_person(self, year, effective_from, payload, actor):
        if date.fromisoformat(effective_from).day != 1 or effective_from[:4] != str(
            year
        ):
            raise ValueError(
                "Thay đổi danh sách điều độ viên có hiệu lực từ đầu tháng trong năm đã chọn."
            )
        with self.store.connection(write=True) as conn:
            ctx = self.service.context(conn, year)
            payload = {**payload, "effective_from": effective_from}
            pid = payload["employee_id"]
            old = ctx.staff.get(effective_from, {}).get(pid)
            standalone = pid not in ctx.employees and payload["role"] == "INACTIVE"
            profile = profiles.save_profile(
                conn,
                year,
                pid,
                payload["name"],
                payload.pop("email", None),
                ctx.employees.get(pid),
                job_title=payload.pop("job_title", None),
                notify=payload.pop("notify_all_swaps", None),
                standalone=standalone,
            )
            if profile:
                self.store.event(
                    conn,
                    actor,
                    "Cập nhật hồ sơ nhân sự",
                    detail=f"{year} · #{pid}",
                )
            if standalone:
                return {"ok": True, "profile": profile, "schedule": "unchanged"}
            if old and all(
                old.get(k, False) == v
                for k, v in payload.items()
                if k not in ("employee_id", "name", "effective_from")
            ):
                return {"ok": True, "profile": profile, "schedule": "unchanged"}
            if effective_from < now()[:8] + "01":
                raise ValueError("Không thay đổi quyền đi ca trong tháng đã qua.")
            if pid in ctx.employees:
                # Only the solver onboarding a new ID needs its initial name.
                payload.pop("name")
            check_ctx = deepcopy(ctx)
            if (
                payload["employee_id"] not in check_ctx.employees
                and payload["role"] == "ADMIN"
            ):
                i = payload["employee_id"]
                check_ctx.employees[i] = payload["name"]
                for day in check_ctx.days:
                    check_ctx.staff[day][i] = {
                        "employee_id": i,
                        "role": "INACTIVE",
                        "leader": False,
                        "can_night": False,
                        "can_morning": False,
                        "can_afternoon": False,
                        "admin_support": False,
                        "admin_holiday_support": False,
                        "starts_on": effective_from,
                        "ends_before": None,
                    }
            next_ctx = apply_changes(check_ctx, [payload], effective_from)
            existing = self.store.one(
                conn,
                "SELECT id,payload_json FROM personnel_changes WHERE year=? AND employee_id=? AND effective_from=? AND state='pending'",
                (year, payload["employee_id"], effective_from),
            )
            if existing and decode(existing["payload_json"]) == payload:
                return {"ok": True, "profile": profile, "schedule": "pending"}
            if existing:
                conn.execute(
                    "UPDATE personnel_changes SET payload_json=?,created_by=? WHERE id=?",
                    (encode(payload), actor, existing["id"]),
                )
            else:
                conn.execute(
                    "INSERT INTO personnel_changes(year,effective_from,employee_id,payload_json,created_by) VALUES(?,?,?,?,?)",
                    (
                        year,
                        effective_from,
                        payload["employee_id"],
                        encode(payload),
                        actor,
                    ),
                )
            # Before the first annual, input changes can be used directly.
            current = self.store.year(conn, year)
            if not current["current_revision_id"]:
                conn.execute(
                    "UPDATE years SET context_json=?,generation=generation+1 WHERE year=?",
                    (encode(next_ctx.to_dict()), year),
                )
                conn.execute(
                    "UPDATE personnel_changes SET state='applied' WHERE year=? AND employee_id=? AND effective_from=?",
                    (year, payload["employee_id"], effective_from),
                )
            else:
                conn.execute(
                    "UPDATE years SET generation=generation+1 WHERE year=?", (year,)
                )
            self.store.event(
                conn,
                actor,
                "Thay đổi danh sách điều độ viên",
                detail=f"{year} · {payload['employee_id']} · hiệu lực {effective_from}",
            )

            return {
                "ok": True,
                "profile": profile,
                "schedule": "pending" if current["current_revision_id"] else "applied",
            }

    def remove_pending(self, change_id, actor):
        with self.store.connection(write=True) as conn:
            row = self.store.one(
                conn,
                "SELECT * FROM personnel_changes WHERE id=? AND state='pending'",
                (change_id,),
            )
            if not row:
                raise ValueError("Không tìm thấy thay đổi chờ áp dụng.")
            conn.execute("DELETE FROM personnel_changes WHERE id=?", (change_id,))
            year, pid = row["year"], row["employee_id"]
            if pid not in self.service.context(conn, year).employees:
                conn.execute(
                    """DELETE FROM employee_profiles WHERE year=? AND employee_id=? AND standalone=0
                    AND NOT EXISTS (SELECT 1 FROM personnel_changes WHERE year=? AND employee_id=? AND state='pending')""",
                    (year, pid, year, pid),
                )
            conn.execute(
                "UPDATE years SET generation=generation+1 WHERE year=?", (row["year"],)
            )
            self.store.event(
                conn,
                actor,
                "Hủy thay đổi danh sách điều độ viên",
                detail=str(change_id),
            )

    def calendar(self, year):
        with self.store.connection() as conn:
            ctx = self.service.context(conn, year)
            core = self.store.one(
                conn,
                "SELECT payload_json FROM settings WHERE workflow=?",
                (f"calendar:{year}",),
            )
            return {
                "holidays": [
                    {"day": d, "name": name} for d, name in sorted(ctx.holidays.items())
                ],
                "core_days": decode(core["payload_json"]) if core else [],
                "rules": deepcopy(ctx.months[f"{year}-01"]["rules"]),
            }

    def save_calendar(self, year, holidays, core_days, rules, actor):
        if len({v["day"] for v in holidays}) != len(holidays):
            raise ValueError("Ngày lễ bị trùng.")
        for row in holidays:
            if date.fromisoformat(row["day"]).year != year or not row["name"].strip():
                raise ValueError("Ngày lễ phải thuộc năm đã chọn và có tên.")
        if set(core_days) - {r["day"] for r in holidays}:
            raise ValueError("Ngày lõi phải là ngày lễ đã khai báo.")
        allowed = {
            "max_consecutive_nights",
            "max_consecutive_shift_days",
            "min_rest_hours",
        }
        if set(rules) != allowed:
            raise ValueError("Danh sách quy tắc không hợp lệ.")
        if any(
            type(rules[k]) is not int or not 1 <= rules[k] <= 31
            for k in allowed - {"min_rest_hours"}
        ):
            raise ValueError("Giới hạn chuỗi ca phải là số nguyên 1–31.")
        if (
            type(rules["min_rest_hours"]) not in (int, float)
            or not 8 <= rules["min_rest_hours"] <= 24
        ):
            raise ValueError("Nghỉ giữa ca cần từ 8 đến 24 giờ.")
        with self.store.connection(write=True) as conn:
            data, _, schedule = self.store.compose(conn, year)
            ctx = self.service.context(conn, year)
            ctx.holidays = {r["day"]: r["name"].strip() for r in holidays}
            for cfg in ctx.months.values():
                cfg["rules"].update(rules)
            if schedule:
                checked = validate(ctx, schedule)
                if not checked.valid:
                    raise ValueError(
                        "Quy tắc mới làm lịch đang dùng không hợp lệ: "
                        + "; ".join(
                            v.message for v in (checked.errors + checked.blockers)[:3]
                        )
                    )
            conn.execute(
                "UPDATE years SET context_json=?,generation=generation+1 WHERE year=?",
                (encode(ctx.to_dict()), year),
            )
            conn.execute(
                "INSERT INTO settings VALUES(?,?) ON CONFLICT(workflow) DO UPDATE SET payload_json=excluded.payload_json",
                (f"calendar:{year}", encode(sorted(set(core_days)))),
            )
            self.store.event(conn, actor, "Cập nhật lễ và quy tắc", detail=str(year))

    def tasks(self, year):
        with self.store.connection() as conn:
            rows = self.store.all(
                conn,
                "SELECT * FROM extra_tasks WHERE year=? ORDER BY day DESC,id DESC",
                (year,),
            )
            ctx = self.service.display_context(conn, year)
            for item in ctx.overtime_entries:
                if not str(item.get("external_key", "")).startswith("web-task-"):
                    rows.append(
                        {
                            "id": None,
                            "employee_id": item["employee_id"],
                            "day": item["day"],
                            "minutes": item["minutes"],
                            "description": item.get(
                                "description", item.get("external_key", "Nguồn Python")
                            ),
                            "status": "confirmed",
                            "created_by": "Python",
                        }
                    )
            for row in rows:
                row["employee_name"] = ctx.employees.get(row["employee_id"])
            return sorted(rows, key=lambda row: row["day"], reverse=True)

    @staticmethod
    def _sync_task(conn, ctx, task, status):
        """Only full-time overtime enters planning. Update in the task transaction."""
        key = f"web-task-{task['id']}"
        entries = ctx.overtime_entries
        if status == "confirmed":
            role = (
                ctx.staff.get(task["day"], {}).get(task["employee_id"], {}).get("role")
            )
            if role == "ADMIN":
                return
            if role != "SHIFT":
                raise ValueError("Điều độ viên không hoạt động vào ngày đã chọn.")
            entries.append(
                {
                    "external_key": key,
                    "employee_id": task["employee_id"],
                    "day": task["day"],
                    "minutes": task["minutes"],
                    "status": "CONFIRMED",
                }
            )
        else:
            ctx.overtime_entries = [e for e in entries if e.get("external_key") != key]
            if len(ctx.overtime_entries) == len(entries):
                return
        conn.execute(
            "UPDATE years SET context_json=?,generation=generation+1 WHERE year=?",
            (encode(ctx.to_dict()), task["year"]),
        )

    def save_task(self, year, employee_id, day, minutes, description, user):
        if user["role"] != "admin" and user["employee_id"] != employee_id:
            raise PermissionError("Chỉ nhập công việc của chính mình.")
        if (
            date.fromisoformat(day).year != year
            or not 1 <= minutes <= 100_000
            or not description.strip()
        ):
            raise ValueError("Kiểm tra ngày, thời lượng và nội dung công việc.")
        with self.store.connection(write=True) as conn:
            ctx = self.service.context(conn, year)
            cursor = conn.execute(
                "INSERT INTO extra_tasks(year,employee_id,day,minutes,description,status,created_by) VALUES(?,?,?,?,?,'confirmed',?)",
                (
                    year,
                    employee_id,
                    day,
                    minutes,
                    description.strip(),
                    user["username"],
                ),
            )
            task = self.store.one(
                conn, "SELECT * FROM extra_tasks WHERE id=?", (cursor.lastrowid,)
            )
            self._sync_task(conn, ctx, task, "confirmed")
            self.store.event(
                conn,
                user["username"],
                "Nhập công việc ngoài giờ",
                day[:7],
                f"{employee_id} · {minutes} phút",
            )

    def task_status(self, task_id, status, actor):
        if status not in ("confirmed", "cancelled"):
            raise ValueError("Trạng thái không hợp lệ.")
        with self.store.connection(write=True) as conn:
            task = self.store.one(
                conn, "SELECT * FROM extra_tasks WHERE id=?", (task_id,)
            )
            if not task:
                raise ValueError("Không tìm thấy công việc.")
            if task["status"] == status:
                return
            if status == "confirmed" and task["status"] != "draft":
                raise ValueError("Không thể ghi nhận lại công việc đã hủy.")
            ctx = self.service.context(conn, task["year"])
            self._sync_task(conn, ctx, task, status)
            conn.execute(
                "UPDATE extra_tasks SET status=? WHERE id=?", (status, task_id)
            )
            self.store.event(
                conn,
                actor,
                "Xác nhận OT" if status == "confirmed" else "Hủy OT",
                task["day"][:7],
                str(task_id),
            )
