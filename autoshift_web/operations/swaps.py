"""Atomic multi-cell exchanges with optional acknowledgement by affected people."""

from copy import deepcopy

from ..notifications.outbox import enqueue
from ..schedule_checks.checker import check, enforce
from ..schedule_checks.policy import policy
from ..service import Conflict
from ..store import decode, encode, now
from . import deltas
from .codes import exchange
from .state import differences, guard, record, state, update


def _source(store, conn, info, channel):
    if channel == "proposed" and info["current"]:
        raise Conflict("Lịch đã công bố. Đổi ca ở Lịch chính thức.")
    vid = info["current" if channel == "official" else "proposal"]
    if not vid:
        raise Conflict("Chưa có lịch để đổi ca.")
    return deltas.load(store, conn, info, channel)


def _commit(store, conn, info, channel, actor, base, roster, changes, label):
    field = deltas.FIELDS[channel][1]
    event_id = record(store, conn, info, channel, label, actor, None, None, changes)
    if channel == "official":
        enqueue(conn, event_id, int(info["month"][:4]), changes)
    notes = deltas.overrides(info, channel)
    for change in changes:
        key = f"{change['day']}:{change['employee_id']}"
        if change.get("manual"):
            notes[key] = change["note"]
        else:
            notes.pop(key, None)
    update(conn, info, **{field: deltas.pack(base, roster, notes)})


def _edited_cells(conn, info, channel, before, roster, edits):
    """Include note-only edits and retain provenance for undo."""
    month = info["month"]
    overrides = deltas.overrides(info, channel)
    old_notes = deltas.cell_notes(conn, month, before, overrides)
    defaults = deltas.cell_notes(conn, month, roster, {})
    changes = []
    for (day, pid), note in edits.items():
        key = f"{day}:{pid}"
        old, code = before[day][pid], roster[day][pid]
        previous = old_notes.get(key, "")
        current = note or defaults.get(key, "")
        if old == code and previous == current:
            continue
        change = dict(day=day, employee_id=pid, old=old, code=code)
        if previous or current:
            change.update(
                old_note=previous,
                note=current,
                old_manual=key in overrides,
                manual=bool(note and note != defaults.get(key)),
            )
        changes.append(change)
    return changes


def edit(service, month, channel, item, user):
    if user["role"] == "viewer":
        raise PermissionError("Tài khoản chỉ xem.")
    admin = user["role"] == "admin"
    actor = user["username"]
    store = service.store
    with store.connection(write=not item.preview) as conn:
        info = state(conn, month)
        guard(info, item.revision)
        base, before = _source(store, conn, info, channel)
        roster = deepcopy(before)
        edits = {}
        if item.undo:
            last = store.one(
                conn,
                """SELECT * FROM operation_events
                WHERE month=? AND channel=? AND epoch=? ORDER BY id DESC LIMIT 1""",
                (month, channel, info["epoch"]),
            )
            if not admin:
                raise PermissionError("Chỉ quản lý được hoàn tác.")
            if (
                not last
                or last["id"] != item.undo
                or last["action"] not in ("Đổi ca", "Sửa lịch", "Đổi ca đã xác nhận")
            ):
                raise Conflict("Chỉ hoàn tác được lần đổi hoặc sửa gần nhất.")
            for change in decode(last["changes"]):
                day, person = change["day"], change["employee_id"]
                if roster[day][person] != change["code"]:
                    raise Conflict("Ô đã thay đổi sau lần sửa này.")
                roster[day][person] = change["old"]
                edits[day, person] = (
                    change["old_note"] if change.get("old_manual") else None
                )
            action = "Hoàn tác"
        elif item.cells:
            if not admin:
                raise PermissionError("Chỉ quản lý được sửa mã trực tiếp.")
            for cell in item.cells:
                if cell.employee_id not in roster.get(cell.day, {}):
                    raise ValueError("Sai ô lịch.")
                note = cell.note.strip() if cell.code in ("CT", "DT") else None
                if note == "":
                    raise ValueError("Cần nhập nội dung công tác hoặc đào tạo.")
                edits[cell.day, cell.employee_id] = note
                roster[cell.day][cell.employee_id] = cell.code
            action = "Sửa lịch"
        else:
            action = "Đổi ca"
            used = set()
            for a, b, *target in item.pairs:
                if a.employee_id == b.employee_id:
                    raise ValueError("Hãy chọn hai người khác nhau.")
                for cell in (a, b):
                    key = cell.day, cell.employee_id
                    if key in used or cell.employee_id not in roster.get(cell.day, {}):
                        raise ValueError(
                            "Ô đổi ca không hợp lệ hoặc được chọn nhiều lần."
                        )
                    used.add(key)
                left, right = roster[a.day], roster[b.day]
                i, j = a.employee_id, b.employee_id
                left[i], right[j] = exchange(left[i], right[j], a.day == b.day, *target)
        changes = (
            _edited_cells(conn, info, channel, before, roster, edits)
            if edits
            else differences(before, roster)
        )
        if not changes:
            raise ValueError("Lịch chưa có thay đổi.")
        if not admin and any(x["day"] < now()[:10] for x in changes):
            raise PermissionError("Chỉ quản lý được sửa lịch ngày đã qua.")
        ctx = service.context(conn, int(month[:4]))
        result = check(store, conn, ctx, roster, channel)
        waiting = []
        if action == "Đổi ca" and policy(conn).confirm_swaps:
            waiting = sorted(
                {x["employee_id"] for x in changes} - {user["employee_id"]}
            )
        response = dict(changes=changes, checks=result, waiting=waiting)
        if item.preview:
            return response
        enforce(result, item.accept)
        if waiting:
            conn.execute(
                """INSERT INTO operation_requests(month,channel,revision,actor,stamp,changes,waiting)
              VALUES(?,?,?,?,?,?,?)""",
                (
                    month,
                    channel,
                    info["revision"],
                    actor,
                    now(),
                    encode(changes),
                    encode(waiting),
                ),
            )
            store.event(conn, actor, "Đề nghị đổi ca", month, channel)
        else:
            _commit(store, conn, info, channel, actor, base, roster, changes, action)
        return response


def decide(service, month, channel, rid, item, user):
    if user["role"] == "viewer":
        raise PermissionError("Tài khoản chỉ xem.")
    store = service.store
    with store.connection(write=True) as conn:
        info = state(conn, month)
        row = store.one(
            conn,
            "SELECT * FROM operation_requests WHERE month=? AND channel=? AND id=? AND status='pending'",
            (month, channel, rid),
        )
        if not row:
            raise Conflict("Đề nghị đã được xử lý hoặc lịch đã thay đổi.")
        guard(info, row["revision"])
        waiting = decode(row["waiting"])
        actor = user["username"]
        if user["employee_id"] not in waiting and not (
            not item.approve and (actor == row["actor"] or user["role"] == "admin")
        ):
            raise PermissionError("Cần chính người được đề nghị xác nhận.")
        if not item.approve:
            if item.preview:
                raise ValueError("Không thể xem trước khi từ chối.")
            conn.execute(
                "UPDATE operation_requests SET status='rejected' WHERE id=?", (rid,)
            )
            store.event(conn, actor, "Hủy đề nghị đổi ca", month, str(rid))
            return
        waiting.remove(user["employee_id"])
        changes = decode(row["changes"])
        if any(x["day"] < now()[:10] for x in changes):
            raise Conflict("Đề nghị đã qua ngày trực, hãy hủy.")
        base, before = _source(store, conn, info, channel)
        roster = deepcopy(before)
        for x in changes:
            roster[x["day"]][x["employee_id"]] = x["code"]
        result = check(
            store, conn, service.context(conn, int(month[:4])), roster, channel
        )
        if item.preview:
            return dict(changes=changes, checks=result, waiting=waiting)
        enforce(result, item.accept)
        conn.execute(
            "UPDATE operation_requests SET waiting=?,status=? WHERE id=?",
            (encode(waiting), "pending" if waiting else "accepted", rid),
        )
        if not waiting:
            _commit(
                store,
                conn,
                info,
                channel,
                row["actor"],
                base,
                roster,
                changes,
                "Đổi ca đã xác nhận",
            )
        store.event(conn, actor, "Xác nhận đổi ca", month, str(rid))
