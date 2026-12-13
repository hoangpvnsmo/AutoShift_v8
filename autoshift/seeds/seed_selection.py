"""Select among verified hints using the SAME ordered policy as the main solve."""

from copy import deepcopy

from autoshift.metrics.replan_scores import InsufficientMonthlyOT


def select_seed(candidates, names, *, admissible, evaluate):
    """A lower resource score cannot silently replace a better higher-priority seed.

    Calendar validation alone is insufficient: admissible also checks the live
    annual OT gate, declared use and edit limits. Rejected intermediate hints are
    recorded. The scorer is independent of CP; these comparisons add no bounds.
    """
    best = None
    key = None
    report = {"order": list(names), "candidates": []}
    for label, roster in candidates:
        try:
            admissible(roster)
        except ValueError as exc:
            report["candidates"].append(
                {"name": label, "admissible": False, "reason": str(exc)}
            )
            continue
        try:
            scores = evaluate(roster)
        except InsufficientMonthlyOT as exc:
            report["candidates"].append(
                {"name": label, "admissible": False, "reason": str(exc)}
            )
            continue
        vector = tuple(scores[n] for n in names)
        report["candidates"].append(
            {"name": label, "admissible": True, "vector": vector}
        )
        if key is None or vector < key:
            best = deepcopy(roster)
            key = vector
            report["selected"] = label
    if best is None:
        raise ValueError("No hint passed calendar, OT and edit-budget validation")
    report["selected_vector"] = key
    return best, report


def combine_with_night_bands(
    model,
    x,
    local,
    roster,
    names,
    expressions,
    scales,
    *,
    evaluate,
    admissible,
    reference,
    locks,
    seconds,
    workers,
    log,
):
    """Refine the selected vector on a clone. Temporary bounds never enter main."""
    from autoshift.solver.engine import solve_prepared

    before = evaluate(roster)
    protected = [n for n in names if n in {"NIGHT_YEAR", "NIGHT_MONTH", "EXCESS"}]
    report = {
        "protected_zero_goals": [n for n in protected if before[n] == 0],
        "protected_hint_bounds": {n: before[n] for n in protected},
        "stages": [],
    }
    if not names or seconds <= 0:
        return roster, {**report, "status": "SKIPPED"}
    prefix = tuple(names)
    if "REST_WEEKEND" not in prefix and all(before[n] == 0 for n in prefix):
        return roster, {**report, "status": "SKIPPED_PREFIX_ALREADY_ZERO"}
    trial = model.Clone()
    trial.ClearHints()
    trial.ClearObjective()
    for n in protected:
        trial.Add(expressions[n] <= before[n])

    def check(solver, partial):
        full = {**reference, **partial}
        admissible(full)
        actual = evaluate(full)
        for n in set(prefix) | set(protected):
            value = (
                expressions[n]
                if isinstance(expressions[n], int)
                else solver.Value(expressions[n])
            )
            if value != actual[n]:
                raise ValueError("Priority seed independent parity failed: " + n)

    solved = solve_prepared(
        local,
        trial,
        x,
        expressions,
        prefix,
        scales={n: scales[n] for n in prefix},
        initial_schedule={d: roster[d] for d in local.days},
        locked_cells=locks,
        verify_seed=True,
        tighten=True,
        hint_all_variables=True,
        continue_on_feasible=True,
        keep_best_vector=True,
        lock_optimal=False,
        candidate_check=check,
        lower_bounds={n: 0 for n in prefix if n != "REST_WEEKEND"},
        time_limit=seconds,
        stage_time_limit=seconds,
        workers=workers,
        solver_parameters={
            "cp_model_presolve": False,
            "cp_model_probing_level": 0,
            "symmetry_level": 0,
        },
        on_stage=lambda row: log({"phase": "PRIORITY_SEED", **row}),
    )
    report.update(status=solved.status, stages=solved.stages)
    if solved.status in (
        "MODEL_ERROR",
        "MODEL_INVALID",
        "VALIDATION_FAILED",
        "INFEASIBLE",
    ):
        raise ValueError(
            "Priority seed rejected: " + solved.status + ": " + solved.message
        )
    if solved.schedule is None:
        return roster, report
    combined = {**reference, **solved.schedule}
    after = evaluate(combined)
    report.update(
        before=[before[n] for n in prefix],
        after=[after[n] for n in prefix],
        order=list(prefix),
    )
    if tuple(after[n] for n in names) < tuple(before[n] for n in names):
        return combined, report
    return roster, report
