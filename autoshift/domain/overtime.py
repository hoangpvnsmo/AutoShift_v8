"""Shared units used by both CP and independent scoring."""

WORKDAY_MINUTES = 480
SHIFT_MINUTES = {"1": 45, "2": 30, "3": 30}


def annual_comparison(basic, ot, standard):
    if any(type(v) is not int or v < 0 for v in (basic, ot, standard)):
        raise ValueError("Annual comparison requires nonnegative integer minutes")
    return dict(
        basic_minutes=basic,
        ot_minutes=ot,
        total_minutes=basic + ot,
        standard_minutes=standard,
        difference_minutes=basic + ot - standard,
        eligible_relief_minutes=max(0, basic + ot - standard),
    )
