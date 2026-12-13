"""Sparse overrides of immutable operational anchors. Never used by the solver."""

from ..store import decode, encode, roster

FIELDS = {
    "proposed": ("proposal", "proposal_changes_json"),
    "official": ("current", "official_changes_json"),
}


def overrides(info, channel):
    return decode(info[FIELDS[channel][1]]).get("_notes", {})


def cell_notes(conn, month, schedule, overrides):
    """Manual notes take precedence over matching registration notes."""
    notes = {
        f"{day}:{pid}": note.strip()
        for day, pid, code, note in conn.execute(
            "SELECT day,employee_id,code,note FROM registrations WHERE month=? AND code IN ('CT','DT')",
            (month,),
        )
        if schedule.get(day, {}).get(pid) == code and note
    }
    return notes | overrides


def pack(base, live, notes=None):
    """Store only code differences and manual notes, including note-only edits."""
    if base.keys() != live.keys():
        raise ValueError("Lịch khác phạm vi ngày.")
    delta = {}
    for day, row in live.items():
        if row.keys() != base[day].keys():
            raise ValueError("Lịch khác danh sách điều độ viên.")
        changed = {i: code for i, code in row.items() if base[day][i] != code}
        if changed:
            delta[day] = changed
    if notes:
        delta["_notes"] = notes
    return encode(delta)


def load(store, conn, info, channel):
    anchor, field = FIELDS[channel]
    base = store.version(conn, info[anchor])[1]
    live = base.copy()
    delta = decode(info[field])
    delta.pop("_notes", None)
    for day, changes in roster(delta).items():
        if day not in base or not changes.keys() <= base[day].keys():
            raise ValueError("Ô thay đổi nằm ngoài lịch gốc.")
        live[day] = {**base[day], **changes}
    return base, live


def migrate(store, conn):
    """Preserve v3 snapshots and event IDs, including prior temporary publications."""

    def convert(anchor, current):
        if not current or anchor == current:
            return "{}"
        return pack(store.version(conn, anchor)[1], store.version(conn, current)[1])

    for info in store.all(conn, "SELECT * FROM operation_months"):
        proposal = info["proposal_baseline"] or info["proposal"]
        official = info["baseline"] or info["current"]
        undo = decode(info["rollback_json"]) if info["rollback_json"] else None
        entry = undo
        while entry:
            previous = entry.get("proposal", entry.get("previous"))
            anchor = entry.get("proposal_baseline") or previous
            entry["proposal_changes_json"] = convert(anchor, previous)
            entry["proposal"] = entry["proposal_baseline"] = anchor
            entry = entry.get("prior")
        conn.execute(
            """UPDATE operation_months SET proposal=?,proposal_baseline=?,current=?,baseline=?,
            proposal_changes_json=?,official_changes_json=?,rollback_json=? WHERE month=?""",
            (
                proposal,
                proposal,
                official,
                official,
                convert(proposal, info["proposal"]),
                convert(official, info["current"]),
                encode(undo) if undo else None,
                info["month"],
            ),
        )
