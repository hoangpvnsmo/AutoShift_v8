"""Public reads, proposal import, publication and recall."""

from collections import Counter
from pathlib import PurePosixPath

from autoshift.domain.shift import SHIFTS

from ..excel.reader import read_schedule
from ..schedule_checks.checker import check, enforce
from ..schedule_checks.policy import policy
from ..schedule_checks.requirements import day_inputs
from ..service import Conflict
from ..store import decode, now
from . import deltas
from .codes import ALTERNATIVES, DUTIES, SWAPPABLE
from .state import accepting, differences, guard, pending_changes, record, state, update


def history(store, conn, month, channel):
    rows = store.all(
        conn,
        """SELECT id,epoch,action,actor,stamp,changes,filename
        FROM operation_events WHERE channel=? AND month=? ORDER BY id DESC""",
        (channel, month),
    )
    for row in rows:
        row["changes"] = decode(row["changes"])
    if channel == "proposed":
        # Negative IDs address pre-migration files without duplicating the stored bytes.
        archived = store.all(
            conn,
            """SELECT -id AS id,0 AS epoch,created_by AS actor,created_at AS stamp,filename
            FROM month_records WHERE month=? AND file_data IS NOT NULL ORDER BY id DESC""",
            (month,),
        )
        rows.extend(
            dict(r, changes=[], action="Lịch lãnh đạo trước nâng cấp") for r in archived
        )
    return rows


# Operational rosters credit T for both groups. Solver eligibility stays separate.
WORK_CODES = (*SHIFTS, "T", "CT", "DT")


def monthly_totals(ctx, schedule, people):
    """For display and Excel only. Never written to the planning context."""
    for i in sorted(people):
        cells = [(d, row[i]) for d, row in schedule.items() if i in row]
        counts = Counter(
            part for _, code in cells for part in DUTIES.get(code, (code,))
        )
        yield {
            "employee_id": i,
            "counts": {code: counts[code] for code in SHIFTS},
            "basic_work": sum(counts[code] for code in WORK_CODES),
            "holiday_work": sum(
                len(DUTIES.get(code, ())) for d, code in cells if d in ctx.holidays
            ),
        }


def changed_cells(baseline, schedule, events):
    """Compare current codes with the channel's own anchor, newest event first."""
    if baseline is schedule:
        return {}
    pending = {
        (c["day"], c["employee_id"]): c["old"] for c in differences(baseline, schedule)
    }
    changed = {}
    for event in events:
        if not pending:
            break
        for cell in event["changes"]:
            key = cell["day"], cell["employee_id"]
            if key in pending:
                changed[f"{key[0]}:{key[1]}"] = dict(
                    old=pending.pop(key), actor=event["actor"], stamp=event["stamp"]
                )
    for (day, employee_id), old in pending.items():
        changed[f"{day}:{employee_id}"] = dict(
            old=old, actor="Trước nâng cấp", stamp=None
        )
    return changed


def board(service, conn, month, channel, admin):
    info = state(conn, month)
    store = service.store
    year = int(month[:4])
    data = store.year(conn, year)
    rules = policy(conn)
    proposed = channel == "proposed"
    vid = info["proposal"] if proposed else info["current"]
    if proposed and not vid:
        vid = store.month_map(conn, data["current_revision_id"]).get(month)
    events = history(store, conn, month, channel)
    requests = store.all(
        conn,
        """SELECT id,actor,stamp,changes,waiting,status FROM operation_requests
        WHERE month=? AND channel=? AND status='pending' ORDER BY id DESC""",
        (month, channel),
    )
    for item in requests:
        for key in ("waiting", "changes"):
            item[key] = decode(item[key])
    meta = dict(
        revision=info["revision"],
        epoch=info["epoch"],
        opened=accepting(info),
        deadline=info["deadline"],
        published=bool(info["current"]),
        temporary=bool(info["proposal"]),
        imported=bool(info["imported"]),
        stale=pending_changes(store, conn, info),
        history=events,
        pending=requests,
        confirm=rules.confirm_swaps,
        policyRevision=rules.revision,
        today=now()[:10],
        month=month,
        version_id=vid,
    )
    if not vid:
        return {**meta, "schedule": {}}
    ctx = service.display_context(conn, year)
    if proposed and not info["proposal"]:
        baseline = schedule = store.version(conn, vid)[1]
    else:
        baseline, schedule = deltas.load(store, conn, info, channel)
    changed = changed_cells(baseline, schedule, events)
    active_rules = getattr(rules, channel)
    inputs = [day_inputs(ctx, d, active_rules) for d in sorted(schedule)]
    days = sorted(schedule)
    people = {i: p for d in days for i, p in ctx.staff[d].items() if i in schedule[d]}
    registrations = (
        store.all(
            conn,
            "SELECT * FROM registrations WHERE month=? ORDER BY day,employee_id",
            (month,),
        )
        if proposed
        else []
    )
    return dict(
        **meta,
        kind=channel,
        swappable=SWAPPABLE,
        alternatives=ALTERNATIVES,
        status="published" if info["current"] else "draft",
        year=year,
        demo=bool(data["demo"]),
        schedule=schedule,
        before=baseline,
        statistics=list(monthly_totals(ctx, schedule, people)),
        changed=changed,
        notes=deltas.cell_notes(conn, month, schedule, deltas.overrides(info, channel)),
        registrations=registrations,
        days=inputs,
        employees=[
            dict(people[i], id=i, name=ctx.employees.get(i, str(i)))
            for i in sorted(people)
        ],
        checks=check(
            store, conn, ctx, schedule, channel, days=inputs, rules=active_rules
        ),
    )


def publish(service, month, item, actor):
    store = service.store
    with store.connection(write=True) as conn:
        info = state(conn, month)
        guard(info, item.revision)
        if not info["proposal"] or info["current"]:
            raise Conflict("Cần có lịch công bố tạm và chưa phát hành.")
        if pending_changes(store, conn, info):
            raise Conflict(
                "Có đăng ký mới chưa qua Repair. Kiểm tra lại trước khi công bố."
            )
        if conn.execute(
            "SELECT 1 FROM operation_requests WHERE month=? AND status='pending'",
            (month,),
        ).fetchone():
            raise Conflict("Còn yêu cầu đổi ca chờ xác nhận.")
        _, roster = deltas.load(store, conn, info, "proposed")
        ctx = service.context(conn, int(month[:4]))
        report = check(store, conn, ctx, roster, "official")
        if item.preview:
            return report
        enforce(report, item.accept)
        vid = store.save_month(conn, month, roster, actor)
        info["epoch"] += 1
        update(
            conn,
            info,
            epoch=info["epoch"],
            current=vid,
            official_changes_json=deltas.pack(
                roster, roster, deltas.overrides(info, "proposed")
            ),
            baseline=vid,
            is_open=0,
            deadline=None,
        )
        record(store, conn, info, "official", "Công bố chính thức", actor, None, vid)
        return report


def recall(service, month, item, actor):
    store = service.store
    with store.connection(write=True) as conn:
        info = state(conn, month)
        guard(info, item.revision)
        if not info["current"]:
            raise Conflict("Tháng chưa được công bố.")
        base, proposal = deltas.load(store, conn, info, "proposed")
        published, live = deltas.load(store, conn, info, "official")
        selected = live if item.keep else published
        changes = differences(proposal, selected)
        record(
            store,
            conn,
            info,
            "official",
            "Thu hồi chính thức",
            actor,
            info["current"],
            None,
        )
        record(
            store,
            conn,
            info,
            "proposed",
            "Nhận lại lịch hiện hành" if item.keep else "Khôi phục lúc công bố",
            actor,
            info["proposal"],
            None,
            changes,
        )
        update(
            conn,
            info,
            current=None,
            baseline=None,
            proposal_changes_json=deltas.pack(
                base,
                selected,
                deltas.overrides(info, "official" if item.keep else "proposed"),
            ),
            official_changes_json="{}",
            is_open=0,
        )


def workbook(service, month, content, filename, revision, preview, accept, actor):
    store = service.store
    with store.connection(write=not preview) as conn:
        info = state(conn, month)
        guard(info, revision)
        if not info["proposal"] or info["current"]:
            raise Conflict(
                "Chỉ nhập lịch lãnh đạo sau công bố tạm và trước công bố chính thức."
            )
        _, before = deltas.load(store, conn, info, "proposed")
        roster = read_schedule(content, filename, month, before)
        ctx = service.context(conn, int(month[:4]))
        result = check(store, conn, ctx, roster, "proposed")
        changes = differences(before, roster)
        if not preview:
            enforce(result, accept)
            vid = store.save_month(conn, month, roster, actor)
            record(
                store,
                conn,
                info,
                "proposed",
                "Nhập Excel lãnh đạo",
                actor,
                info["proposal"],
                vid,
                changes,
                PurePosixPath(filename.replace(chr(92), "/")).name[:255],
                content,
            )
            notes = deltas.overrides(info, "proposed")
            for cell in changes:
                notes.pop(f"{cell['day']}:{cell['employee_id']}", None)
            update(
                conn,
                info,
                proposal=vid,
                proposal_baseline=vid,
                proposal_changes_json=deltas.pack(roster, roster, notes),
                imported=1,
            )
        return dict(changes=changes, checks=result)
