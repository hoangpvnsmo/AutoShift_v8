"""Date-specific eligibility and public vocabulary for validation and CP."""

from datetime import datetime

from autoshift.domain.employee import PERMISSIONS, active_staff, can_work_shift
from autoshift.domain.shift import CODES, SHIFTS, shift_interval

__all__ = [
    "active_staff",
    "can_work_shift",
    "PERMISSIONS",
    "SHIFTS",
    "CODES",
    "shift_interval",
    "can_assign_shift",
]


def can_assign_shift(person, code, day, rules):
    """Permissions plus date-specific hard ADMIN restrictions."""
    from .admin_policy import admin_shift_allowed

    if person and person["role"] == "ADMIN" and day in rules.get("holiday_days", ()):
        stamp = rules.get("holiday_policy_effective_at")
        if stamp:
            activated = datetime.fromisoformat(stamp)
            start, _ = shift_interval(day, code, rules)
            if start.replace(tzinfo=activated.tzinfo) <= activated:
                return can_work_shift(person, code) and admin_shift_allowed(
                    day, code, rules
                )
        allowed = rules.get("admin_holiday_allowed_shifts", ("2", "3"))
        stamp = rules.get("holiday_shift_policy_effective_at")
        if stamp:
            activated = datetime.fromisoformat(stamp)
            start, _ = shift_interval(day, code, rules)
            if start.replace(tzinfo=activated.tzinfo) <= activated:
                allowed = (
                    "2",
                    "3",
                )  # Preserve elapsed assignments under the old policy.
        return bool(person.get("admin_holiday_support", False) and code in allowed)
    return can_work_shift(person, code) and (
        person["role"] != "ADMIN" or admin_shift_allowed(day, code, rules)
    )
