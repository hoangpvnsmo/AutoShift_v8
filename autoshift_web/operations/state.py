"""Operational pointers, optimistic concurrency and immutable change history."""

from datetime import date

from ..service import Conflict
from ..store import Store, encode, now


def state(conn, month):
    date.fromisoformat(month + "-01")
    row = Store.one(conn, "SELECT * FROM operation_months WHERE month=?", (month,))
    return row or dict(
        month=month,
        revision=0,
        epoch=0,
        is_open=0,
        deadline=None,
        source_job=None,
        applied_generation=None,
        proposal=None,
        proposal_baseline=None,
        proposal_changes_json="{}",
        official_changes_json="{}",
        baseline=None,
        current=None,
        rollback_json=None,
        imported=0,
    )


def guard(info, revision):
    if info["revision"] != revision:
        raise Conflict("Lịch đã thay đổi. Tải lại tháng và kiểm tra trước khi lưu.")


def update(conn, info, **fields):
    month = info["month"]
    conn.execute("INSERT OR IGNORE INTO operation_months(month) VALUES(?)", (month,))
    assignments = ",".join(f"{k}=?" for k in fields)
    conn.execute(
        f"UPDATE operation_months SET revision=revision+1,{assignments} WHERE month=?",
        (*fields.values(), month),
    )
    conn.execute(
        "UPDATE operation_requests SET status='stale' WHERE month=? AND status='pending'",
        (month,),
    )


def record(
    store,
    conn,
    info,
    channel,
    action,
    actor,
    old,
    new,
    changes=(),
    filename=None,
    content=None,
):
    event_id = conn.execute(
        """INSERT INTO operation_events(month,channel,epoch,action,actor,stamp,before_id,after_id,changes,filename,file_data)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (
            info["month"],
            channel,
            info["epoch"],
            action,
            actor,
            now(),
            old,
            new,
            encode(changes),
            filename,
            content,
        ),
    ).lastrowid
    store.event(
        conn,
        actor,
        action,
        info["month"],
        f"{channel} · {len(changes)} ô · {old or '-'} → {new or '-'}",
    )
    return event_id


def differences(before, after):
    return [
        dict(day=d, employee_id=i, old=before[d][i], code=code)
        for d, row in after.items()
        for i, code in row.items()
        if before[d][i] != code
    ]


def accepting(info):
    return bool(
        info["is_open"]
        and not info["current"]
        and (not info["deadline"] or info["deadline"] >= now()[:10])
    )


def pending_changes(store, conn, info):
    if not info["proposal"]:
        return False
    generation = store.state(conn, info["month"])["request_generation"]
    return info["applied_generation"] != generation
