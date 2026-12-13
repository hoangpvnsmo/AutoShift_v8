"""Summarize the actual solve, independently of job and target status."""

from hashlib import sha256

from ortools import __version__ as solver_version

from autoshift.domain.objective_policy import expand_order
from autoshift.domain.schedule import changed_cells

from .config import GOAL_LABELS
from .store import encode

NAMES = {
    **GOAL_LABELS,
    "EDIT_COUNT": "Số ô đổi",
    "EDIT_CLUSTER": "Cụm thay đổi lớn nhất",
    "EDIT_DAILY": "Phân tán thay đổi theo ngày",
}


def stage_rows(order, stages, final, scope=""):
    by_name = {s["name"]: s for s in stages if s.get("phase") != "FEASIBILITY"}
    for name in expand_order(order):
        stage = by_name.get(name, {})
        status = stage.get("status", "NOT_RUN")
        if status == "UNKNOWN" and stage.get("value_source") == "VERIFIED_INCUMBENT":
            status = "TIMEOUT_WITH_INCUMBENT"
        yield dict(
            name=name,
            label=NAMES.get(name, name),
            scope=scope,
            status=status,
            before=stage.get("initial_value"),
            after=final.get(name, stage.get("final_value")),
            seconds=round(stage.get("seconds", 0), 3),
            scale=stage.get("scale", 1),
        )


def run_report(result, request, reference, validation):
    config = request["config"]
    order = config["order"]
    if "monthly_reports" in result:
        blocks = {"+".join(m["block"]): m for m in result["monthly_reports"].values()}
        rows = [
            row
            for key, m in blocks.items()
            for row in stage_rows(order, m["stages"], {}, key)
        ]
    else:
        rows = list(
            stage_rows(
                order,
                result.get("main_stages", result["stages"]),
                result.get("result", {}).get("scores", {}),
            )
        )
    changed = list(changed_cells(reference, result["schedule"])) if reference else []
    missing = [
        s
        for s in rows
        if s["status"] in {"NOT_RUN", "TIMEOUT_WITH_INCUMBENT", "UNKNOWN"}
    ]
    optimization = (
        "INCOMPLETE"
        if missing
        else "OPTIMAL"
        if rows and all(s["status"] == "OPTIMAL" for s in rows)
        else "FEASIBLE"
    )
    selected = result.get(
        "seed_selection", result.get("seed_report", {}).get("selection", {})
    )
    baseline = result.get("ot_baseline_schedule")
    return dict(
        validation=validation,
        solver_status=optimization,
        target_status=result["status"],
        changed_cells=len(changed),
        changed_months=sorted({day[:7] for day, _ in changed})
        if reference
        else sorted({d[:7] for d in result["schedule"]}),
        message=result.get("message", ""),
        objective_order=order,
        stages=rows,
        residual=result.get("residual", {}),
        parameters=config["parameters"],
        options=request["options"],
        input_revision=request.get("inputs", {}).get("revision", 0),
        selected_seed=selected.get("selected"),
        solver_version=solver_version,
        random_seed=42,
        limits={
            key: result.get("settings", {}).get(key)
            for key in (
                "edit_limit",
                "shift_basic_budget",
                "preserve_work_budget",
                "max_edits",
                "allow_shift_reassignment",
            )
        },
        baseline_hash=sha256(encode(baseline).encode()).hexdigest()
        if baseline
        else None,
    )
