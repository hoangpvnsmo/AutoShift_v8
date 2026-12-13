"""Compatibility with compiled domains is stricter than calendar validity."""

from collections import Counter

from .definitions import SHIFTS


def check_seed(ctx, schedule, variables, *, minimum_as_exact=True, ceilings=None):
    for day in ctx.days:
        row = schedule[day]
        for person, code in row.items():
            if (day, person, code) not in variables:
                raise ValueError(
                    f"Seed {day}/{person}: {code} outside allowed codes. Check requests and locks."
                )
        counts = Counter(row.values())
        for code in SHIFTS:
            demand = ctx.demands[day][int(code)]
            exact = demand["exact_staff"]
            if exact is None and minimum_as_exact:
                exact = demand["min_staff"]
            if exact is not None and counts[code] != exact:
                raise ValueError(
                    f"Seed {day}/{code}: expected {exact}, got {counts[code]}"
                )
            if ceilings and counts[code] > list(ceilings[day].values()).count(code):
                raise ValueError(f"Seed exceeds baseline staffing on {day}/{code}")
