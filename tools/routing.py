"""Deterministic routing before inference. No model or network required."""
from .engine import index, validate

MAX_COMPACT_TASKS = 3
MAX_COMPACT_WRITES = 1
MAX_COMPACT_INPUTS = 4


def related(rows, key):
    """Include the requirement, prerequisites and dependent work transitively."""
    by_id = index(rows)
    selected = {key}
    while True:
        requirements = {by_id[k]["requirement"] for k in selected}
        upstream = {dep for k in selected for dep in by_id[k]["depends"]}
        linked = {t["id"] for t in rows if t["requirement"] in requirements
                  or selected.intersection(t["depends"])}
        new = linked | upstream
        if new <= selected:
            return [t for t in rows if t["id"] in selected]
        selected.update(new)


def decide(rows, base, key):
    available = validate(rows, base)
    task = index(rows).get(key)
    if not task or (task not in available and task["status"] != "in_progress"):
        raise ValueError("task unavailable for routing")
    group = related(rows, key)
    writes = {p for t in group for p in t["writes"]}
    inputs = {p for t in group for p in t["inputs"]}
    reasons = []
    if any(t["workflow"] != "bugfix" for t in group):
        reasons.append("protected_workflow")
    if any(t["step"] not in ("diagnose", "fix", "test", "review") for t in group):
        reasons.append("specialist_step")
    if any(t.get("risk") != "low" for t in group):
        reasons.append("risk_not_confirmed_low")
    if any(t.get("verification") != "automated" for t in group):
        reasons.append("automated_check_not_confirmed")
    if any("reason" in t for t in group):
        reasons.append("blocked_or_rework")
    if len(group) > MAX_COMPACT_TASKS:
        reasons.append("large_graph")
    if len(writes) > MAX_COMPACT_WRITES:
        reasons.append("multiple_targets")
    if len(inputs) > MAX_COMPACT_INPUTS:
        reasons.append("many_inputs")
    if reasons:
        mode = "routed"
    elif len(group) == 1 and task["step"] == "fix" and len(writes) == 1:
        mode = "direct"
        reasons.append("isolated_verified_scope")
    else:
        mode = "compact"
        reasons.append("bounded_role_work")
    return {"task": key, "mode": mode, "reasons": reasons,
            "related": [t["id"] for t in group], "inputs": len(inputs),
            "targets": len(writes)}


def execute(decision, attempt):
    """Retry a failed quality check once, never a transport or permission failure."""
    mode = decision["mode"]
    if mode not in ("direct", "compact", "routed"):
        raise ValueError("invalid mode")
    runs = [attempt(mode)]
    retry = None
    if mode != "routed" and runs[0]["complete"] is False:
        retry = "quality_check_failed"
        runs.append(attempt("routed"))
    calls = [c for run in runs for c in run["calls"]]
    return {"decision": decision, "attempts": runs, "retry": retry,
            "complete": runs[-1]["complete"], "calls": len(calls),
            "tokens": sum(c["input"] + c["output"] for c in calls)}
