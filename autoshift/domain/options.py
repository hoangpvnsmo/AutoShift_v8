"""Public workflow settings. All arguments are named to prevent positional mistakes."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass


@dataclass(frozen=True, kw_only=True)
class RepairOptions:
    month: str
    changes: Sequence[dict]
    as_of: str
    locked_cells: dict | None = None
    allowed_from: str | None = None
    allowed_until: str | None = None
    announced_days: Sequence[str] = ()
    extra_changes: int = 2
    max_edits: int | None = None
    work_band: float = 1
    night_band: float = 1
    mix_band: float = 1
    time_limit: float = 180
    stage_seconds: float = 15
    hard_seconds: float = 40
    workers: int = 4
    log: Callable = print
    order: Sequence[str] | None = None
    tet_core_days: Sequence[str] = ()
    preserve_work_budget: bool = True
    optimize_unchanged: bool | None = None
    limit_extra_changes: bool = True


@dataclass(frozen=True, kw_only=True)
class ReplanOptions:
    effective_from: str
    changes: Sequence[dict]
    staff_per_shift: int | None = None
    announced_days: Sequence[str] = ()
    locked_cells: dict | None = None
    planned_ot_use: dict | None = None
    opening_ot_minutes: dict | None = None
    work_band: float = 1
    month_work_band: float = 1
    month_night_band: float = 1
    month_mix_band: float = 1
    year_night_band: float = 1
    admin_allowance: int = 0
    max_edits: int | None = None
    window_days: int = 7
    stage_seconds: float = 15
    hard_seconds: float | None = None
    warm_start_seconds: float = 60
    ot_seed_seconds: float = 45
    time_limit: float = 300
    workers: int = 4
    log: Callable = print
    order: Sequence[str] | None = None


@dataclass(frozen=True, kw_only=True)
class BalanceOptions:
    start_month: int = 7
    announced_days: Sequence[str] = ()
    annual_band: float = 1
    work_band: float = 1
    workers: int = 4
    stage_seconds: float = 12
    time_limit: float = 300
    window_days: int = 7
    max_change_fraction: float | None = None
    planning_use_limits: dict | None = None
    opening_ot_minutes: dict | None = None
    allow_shift_reassignment: bool = False
    seed_seconds: float = 25
    log: Callable = print
    order: Sequence[str] | None = None
    month_night_band: float = 1
    year_night_band: float = 1
