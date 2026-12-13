"""Staff membership and base permissions. Dates and exceptions live in rules."""

PERMISSIONS = {"1": "can_night", "2": "can_morning", "3": "can_afternoon"}


def active_staff(staff):
    return {i: p for i, p in staff.items() if p["role"] != "INACTIVE"}


def can_work_shift(person, code):
    return bool(
        person
        and person["role"] in ("SHIFT", "ADMIN")
        and (person["role"] != "ADMIN" or person["admin_support"])
        and person[PERMISSIONS[code]]
    )
