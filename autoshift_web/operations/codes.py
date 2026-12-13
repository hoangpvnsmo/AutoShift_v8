"""Codes exclusive to the operational boards. Never extend the solver domain."""

from typing import Literal, get_args

from autoshift.domain.shift import SHIFTS

AssignmentCode = Literal["1", "2", "3", "1,3", "OFF", "T", "CT", "DT", "BKD"]
CODES = get_args(AssignmentCode)
DOUBLE = "1,3"
DUTIES = {**{s: (s,) for s in SHIFTS}, DOUBLE: ("1", "3")}
SWAPPABLE = (*DUTIES, "OFF")

# Same-day alternatives to swapping whole cells. Keys identify the result
# for the first selected person. The server determines the other result.
MERGE = {DOUBLE: "OFF", "OFF": DOUBLE}
SPLIT = {"1": "3", "3": "1"}
ALTERNATIVES = {"1|3": MERGE, "3|1": MERGE, "1,3|OFF": SPLIT, "OFF|1,3": SPLIT}


def exchange(left, right, same_day, target=None):
    if left not in SWAPPABLE or right not in SWAPPABLE:
        raise ValueError("Chỉ đổi ca 1, 2, 3, 1,3 hoặc ngày nghỉ.")
    if target is None:
        return right, left
    choices = ALTERNATIVES.get(f"{left}|{right}", {})
    if not same_day or target not in choices:
        raise ValueError("Chỉ gộp, tách ca 1 và 3 của hai người trong cùng ngày.")
    return target, choices[target]
