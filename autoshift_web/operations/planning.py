"""The only bridge that may change the computational Repair pointer."""

from datetime import date, timedelta

from autoshift.rules import validate
from autoshift.snapshots import restore_context
from autoshift.workflows.repair_inputs import parse_as_of, prepare_repair

from ..service import Conflict
from ..store import decode, encode, now
from .state import accepting, guard, record, state, update


def windows(service, months, opened, deadline, actor):
    if not months:
        raise ValueError("Chọn tháng cần cập nhật.")
    if deadline and opened and date.fromisoformat(deadline).isoformat() < now()[:10]:
        raise ValueError("Hạn đăng ký đã qua.")
    store = service.store
    with store.connection(write=True) as conn:
        for month in sorted(set(months)):
            info = state(conn, month)
            year = store.year(conn, int(month[:4]))
            if opened and (
                info["current"]
                or month not in store.month_map(conn, year["current_revision_id"])
            ):
                raise Conflict(f"{month} chưa có lịch nền hoặc đã công bố chính thức.")
            update(
                conn, info, is_open=int(opened), deadline=deadline if opened else None
            )
            store.event(
                conn,
                actor,
                "Mở đăng ký" if opened else "Đóng đăng ký",
                month,
                deadline or "",
            )


def register(service, month, item, user):
    if (
        user["role"] == "viewer"
        or user["role"] != "admin"
        and item.employee_id != user["employee_id"]
    ):
        raise PermissionError("Bạn chỉ được đăng ký cho chính mình.")
    first = date.fromisoformat(item.day)
    last = date.fromisoformat(item.until or item.day)
    if (
        last < first
        or first.strftime("%Y-%m") != month
        or last.strftime("%Y-%m") != month
    ):
        raise ValueError("Khoảng đăng ký phải thuộc cùng tháng.")
    note = item.note.strip() if item.code in ("CT", "DT") else ""
    if len(note.splitlines()) > 1:
        raise ValueError("Nội dung cần nằm trên một dòng.")
    if item.code in ("CT", "DT") and not note:
        raise ValueError("Cần nhập nội dung công tác hoặc đào tạo.")
    days = [
        (first + timedelta(days=i)).isoformat() for i in range((last - first).days + 1)
    ]
    if days[0] < now()[:10]:
        raise ValueError("Không đăng ký ngày đã qua.")
    store = service.store
    with store.connection(write=True) as conn:
        info = state(conn, month)
        if item.revision is not None:
            guard(info, item.revision)
        if info["current"] or (not accepting(info) and user["role"] != "admin"):
            raise Conflict("Tháng này không nhận đăng ký.")
        year = int(month[:4])
        _, _, roster = store.compose(conn, year)
        if not roster or any(item.employee_id not in roster.get(d, {}) for d in days):
            raise ValueError("Không tìm thấy ô lịch của điều độ viên trong phạm vi này.")
        changes = [
            dict(day=d, employee_id=item.employee_id, code=item.code) for d in days
        ]
        if item.code != "DELETE":
            prepare_repair(
                service.repair_context(conn, year, roster),
                roster,
                month,
                changes,
                parse_as_of(now()),
            )
        conn.execute("INSERT OR IGNORE INTO month_states(month) VALUES(?)", (month,))
        history = []
        for d in days:
            old = store.one(
                conn,
                "SELECT code,note FROM registrations WHERE day=? AND employee_id=?",
                (d, item.employee_id),
            )
            if (item.code == "DELETE" and not old) or old == dict(
                code=item.code, note=note
            ):
                continue
            if item.code == "DELETE":
                conn.execute(
                    "DELETE FROM registrations WHERE day=? AND employee_id=?",
                    (d, item.employee_id),
                )
            else:
                conn.execute(
                    """INSERT INTO registrations(month,day,employee_id,code,updated_by,note,updated_at)
                    VALUES(?,?,?,?,?,?,?) ON CONFLICT(day,employee_id) DO UPDATE SET code=excluded.code,
                    updated_by=excluded.updated_by,note=excluded.note,updated_at=excluded.updated_at""",
                    (
                        month,
                        d,
                        item.employee_id,
                        item.code,
                        user["username"],
                        note,
                        now(),
                    ),
                )
            history.append(
                dict(
                    day=d,
                    old=old,
                    employee_id=item.employee_id,
                    code=item.code,
                    note=note,
                )
            )
        if not history:
            return
        conn.execute(
            "UPDATE month_states SET request_generation=request_generation+1 WHERE month=?",
            (month,),
        )
        update(conn, info, is_open=info["is_open"])
        store.event(conn, user["username"], "Đăng ký", month, encode(history))


def registrations(store, conn, month):
    return store.all(
        conn,
        "SELECT day,employee_id,code FROM registrations WHERE month=? ORDER BY day,employee_id",
        (month,),
    )


def solver_changes(store, conn, month, reference):
    """A deleted registration applied in the last Repair needs an explicit cancellation."""
    changes = registrations(store, conn, month)
    rollback = state(conn, month)["rollback_json"]
    if rollback:
        current = {(r["day"], r["employee_id"]) for r in changes}
        for row in decode(rollback).get("applied_requests", []):
            d, i = row["day"], row["employee_id"]
            if (d, i) not in current and reference.get(d, {}).get(i) == row["code"]:
                changes.append(dict(day=d, employee_id=i, code=None))
    return changes


def preview(service, month, jid, revision, actor):
    store = service.store
    with store.connection(write=True) as conn:
        info = state(conn, month)
        if revision is not None:
            guard(info, revision)
        if info["current"]:
            raise Conflict("Thu hồi lịch chính thức trước khi công bố tạm.")
        year = int(month[:4])
        data, mapping, roster = store.compose(conn, year)
        job = store.one(
            conn,
            "SELECT * FROM jobs WHERE id=? AND month=? AND workflow IN ('repair','tet_repair')",
            (jid, month),
        )
        st = store.state(conn, month)
        if not job or job["status"] != "succeeded" or not job["result_id"]:
            raise Conflict("Chọn một phương án Repair đã hoàn tất.")
        if (
            job["applied"]
            or job["request_generation"] != st["request_generation"]
            or job["source_generation"] != data["generation"]
        ):
            raise Conflict(
                "Phương án đã dùng hoặc nguồn lịch, đăng ký đã đổi. Chạy lại Repair."
            )
        # Migrated months have no earlier rollback record. Keep their exact
        # operational version in the new undo record before replacing it.
        if info["rollback_json"] and (
            info["imported"]
            or decode(info["proposal_changes_json"])
            or info["proposal"] != st["published_id"]
        ):
            raise Conflict(
                "Lịch dự kiến đã được chỉnh sửa. Thu hồi công bố tạm trước khi thay thế."
            )
        version = job["result_id"]
        meta, selected = store.version(conn, version)
        if meta["month"] != month:
            raise Conflict("Kết quả khác tháng.")
        candidate = {**roster, **selected}
        raw = decode(data["context_json"])
        changed = {**raw, **decode(job["result_context_patch"])}
        service.protect_elapsed(restore_context(raw), roster, candidate)
        if not validate(restore_context(changed), candidate).valid:
            raise ValueError("Phương án Repair không còn hợp lệ.")
        rollback = dict(
            previous=st["published_id"],
            proposal=info["proposal"],
            proposal_changes_json=info["proposal_changes_json"],
            proposal_baseline=info["proposal_baseline"],
            imported=info["imported"],
            applied_generation=info["applied_generation"],
            applied_requests=registrations(store, conn, month),
            prior=decode(info["rollback_json"]) if info["rollback_json"] else None,
            source=info["source_job"],
            original=mapping[month],
            patch={k: raw[k] for k, v in changed.items() if v != raw.get(k)},
            generation=data["generation"] + 1,
        )
        conn.execute(
            "UPDATE years SET context_json=?,generation=generation+1 WHERE year=?",
            (encode(changed), year),
        )
        conn.execute("UPDATE jobs SET applied=1 WHERE id=?", (jid,))
        conn.execute(
            """UPDATE month_states SET published_id=?,visible_id=?,visible_kind='repair',
            visible_status='published',repair_status='published' WHERE month=?""",
            (version, version, month),
        )
        update(
            conn,
            info,
            proposal=version,
            proposal_changes_json="{}",
            proposal_baseline=version,
            is_open=0,
            deadline=None,
            source_job=jid,
            applied_generation=st["request_generation"],
            rollback_json=encode(rollback),
            imported=0,
        )
        record(
            store,
            conn,
            info,
            "proposed",
            "Công bố tạm",
            actor,
            info["proposal"],
            version,
        )


def withdraw(service, month, revision, actor):
    store = service.store
    with store.connection(write=True) as conn:
        info = state(conn, month)
        guard(info, revision)
        if info["current"] or not info["rollback_json"]:
            raise Conflict(
                "Không thể thu hồi bản tạm này. Kiểm tra bản chính thức và nguồn trước đó."
            )
        year = int(month[:4])
        data, _, roster = store.compose(conn, year)
        undo = decode(info["rollback_json"])
        raw = decode(data["context_json"])
        if data["generation"] != undo["generation"]:
            # Another month may have been repaired in the meantime. Revert
            # only this month's data, never restore an unrelated month.
            if (
                store.month_map(conn, data["current_revision_id"]).get(month)
                != undo["original"]
                and not undo["previous"]
            ):
                raise Conflict("Kế hoạch năm đã thay đổi, cần kiểm tra lại lịch nguồn.")
            job = store.one(
                conn,
                "SELECT result_context_patch FROM jobs WHERE id=?",
                (info["source_job"],),
            )
            patch = decode(job["result_context_patch"])
            for k, old in undo["patch"].items():
                if k == "requests":
                    here = lambda rows: [r for r in rows if r["day"][:7] == month]
                    if here(raw[k]) != here(patch[k]):
                        raise Conflict("Đăng ký bắt buộc đã thay đổi.")
                    raw[k] = [r for r in raw[k] if r["day"][:7] != month] + here(old)
                elif k == "months" and raw[k][month] == patch[k][month]:
                    raw[k][month] = old[month]
                elif raw[k] == patch[k]:
                    raw[k] = old
                else:
                    raise Conflict("Cấu hình phụ thuộc đã thay đổi. Không ghi đè.")
        else:
            raw.update(undo["patch"])
        restored = store.version(conn, undo["original"])[1]
        if not validate(restore_context(raw), {**roster, **restored}).valid:
            raise Conflict("Thu hồi sẽ làm lịch tính toán liên quan mất hợp lệ.")
        previous = undo["previous"]
        status = "published" if previous else "draft"
        conn.execute(
            "UPDATE years SET context_json=?,generation=generation+1 WHERE year=?",
            (encode(raw), year),
        )
        conn.execute(
            """UPDATE month_states SET published_id=?,visible_id=?,visible_kind=?,visible_status=?,repair_status=? WHERE month=?""",
            (
                previous,
                previous,
                "repair" if previous else "year",
                status if previous else "planned",
                status,
                month,
            ),
        )
        update(
            conn,
            info,
            source_job=undo["source"],
            proposal=undo.get("proposal", previous),
            proposal_changes_json=undo.get("proposal_changes_json", "{}"),
            proposal_baseline=undo.get(
                "proposal_baseline", undo.get("proposal", previous)
            ),
            applied_generation=undo.get("applied_generation"),
            rollback_json=encode(undo["prior"]) if undo.get("prior") else None,
            imported=undo.get("imported", 0),
            is_open=0,
        )
        record(
            store,
            conn,
            info,
            "proposed",
            "Thu hồi công bố tạm",
            actor,
            info["proposal"],
            undo.get("proposal", previous),
        )
