"""Configuration of one sequential CP-SAT search. No workflow-specific scoring."""

from dataclasses import dataclass
from typing import Callable

from .budget import TimeBudget


@dataclass(frozen=True, kw_only=True)
class SolveConfig:
    scales: dict
    time_limit: float
    workers: int
    stage_time_limit: float | None = None
    stage_time_limits: dict | None = None
    started: float | None = None
    locked_cells: dict | None = None
    require_future: bool = False
    initial_schedule: dict | None = None
    verify_seed: bool = False
    candidate_check: Callable | None = None
    on_stage: Callable | None = None
    lower_bounds: dict | None = None
    tighten: bool = False
    solver_parameters: dict | None = None
    hint_all_variables: bool = False
    keep_best_vector: bool = True
    objective_allowances: dict | None = None
    lock_optimal: bool = True
    continue_on_feasible: bool = False

    def configure(self, solver, budget: TimeBudget, name, remaining_goals, values):
        overrides = self.stage_time_limits or {}
        label = name or "HARD"
        cap = overrides.get(label, self.stage_time_limit)
        if name is None or label in overrides:
            seconds = min(budget.remaining(), cap or self.time_limit)
        else:
            bounds = self.lower_bounds or {}
            pending = sum(
                n not in bounds or values[n] != bounds[n] for n in remaining_goals
            )
            seconds = budget.stage(cap, pending)
        if self.verify_seed and name is None:
            solver.parameters.fix_variables_to_their_hinted_value = True
        solver.parameters.num_search_workers = self.workers
        solver.parameters.random_seed = 42
        for key, value in (self.solver_parameters or {}).items():
            setattr(solver.parameters, key, value)
        solver.parameters.max_time_in_seconds = max(0.000001, seconds)
        return seconds
