"""Check the CP expressions against scores computed from assignments."""


def verify_scores(solver, expressions, scores):
    for name, expression in expressions.items():
        value = expression if isinstance(expression, int) else solver.Value(expression)
        if value != scores[name]:
            raise ValueError(
                f"Independent parity failed: {name}: {value} != {scores[name]}"
            )


def pinned_audit(model, x, expressions, roster, scores, workers, seconds):
    from ortools.sat.python import cp_model

    trial = model.Clone()
    trial.ClearHints()
    trial.ClearObjective()
    for (d, i, c), var in x.items():
        trial.Add(var == int(roster[d].get(i) == c))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = min(15, seconds)
    solver.parameters.num_search_workers = workers
    solver.parameters.cp_model_presolve = False
    status = solver.Solve(trial)
    if status not in (cp_model.FEASIBLE, cp_model.OPTIMAL):
        raise ValueError("Fixed roster audit failed: " + solver.StatusName(status))
    verify_scores(solver, expressions, scores)
