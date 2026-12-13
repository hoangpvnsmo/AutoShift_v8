"""Canonical shift codes and physical intervals."""

from datetime import date, datetime, time, timedelta

SHIFTS = ("1", "2", "3")
CODES = frozenset((*SHIFTS, "CT", "DT", "BKD", "OFF", "T"))


def shift_interval(day, code, rules):
    """Explicit date offsets avoid ambiguity for overnight shifts.

    Example: 22:00 day -1 to 06:00 day 0. No default hours.
    """
    item = rules["shift_hours"][code]
    d = date.fromisoformat(day)
    times = []
    for key in ("start", "end"):
        raw = item[key]
        offset = item[key + "_day_offset"]
        if type(offset) is not int or offset not in (-1, 0, 1):
            raise ValueError("Invalid day offset")
        t = time.fromisoformat(raw)
        if t.tzinfo is not None or t.second or t.microsecond:
            raise ValueError("Use local hours/minutes")
        times.append(datetime.combine(d + timedelta(days=offset), t))
    if not timedelta(0) < times[1] - times[0] <= timedelta(days=1):
        raise ValueError("Invalid shift duration")
    return tuple(times)
