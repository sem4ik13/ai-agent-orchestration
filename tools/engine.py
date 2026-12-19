"""Queue invariants and explicit, file-backed review decisions."""
import hashlib
import json
from copy import deepcopy
from graphlib import CycleError, TopologicalSorter

from .contracts import ROOT, SCHEMAS, TEXT, check, local, read, role

REVIEWED = {"review", "approved", "done"}
READ_ONLY = {"reviewer", "planner", "auditor", "archaeologist_qa"}


def index(rows):
    items = {t["id"]: t for t in rows}
    if len(items) != len(rows):
        raise ValueError("duplicate identifier")
    return items


def fingerprint(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def proof(task, base, tasks, requirement):
    path = local(base, task["report"])
    report = read(path, "report")
    if report["task"] != task["id"] or report["role"] != role(task):
        raise ValueError("report belongs to a different task or role")
    if any(c["outcome"] != "pass" for c in report["checks"]):
        raise ValueError("not all checks passed")
    if not any(c["name"] == task["check"] for c in report["checks"]):
        raise ValueError("required check missing")
    files = {}
    for name in task["inputs"]:
        files[name] = hashlib.sha256(local(base, name).read_bytes()).hexdigest()
    for name in report["artifacts"]:
        item = local(base, name)
        if item == path or not item.is_file() or not item.stat().st_size:
            raise ValueError(f"missing or invalid artifact: {name}")
        files[name] = hashlib.sha256(item.read_bytes()).hexdigest()
    fixed = {k: v for k, v in task.items() if k not in
             ("digest", "status", "approval", "reason")}
    deps = [tasks[d]["digest"] for d in task["depends"]]
    return fingerprint([fixed, requirement, report, files, deps])


def validate(rows, base):
    return _validate(rows, base)


def _validate(rows, base, stale=None):
    check(rows, SCHEMAS["tasks"])
    tasks = index(rows)
    requirements = index(read(local(base, "requirements.json"), "requirements"))
    graph = {k: t["depends"] for k, t in tasks.items()}
    for key, deps in graph.items():
        missing = set(deps) - tasks.keys()
        if missing:
            raise ValueError(f"{key}: unknown dependencies {sorted(missing)}")
    try:
        order = list(TopologicalSorter(graph).static_order())
    except CycleError as exc:
        raise ValueError("cycle: " + " -> ".join(exc.args[1])) from exc

    ready = set()
    occupied = set()
    for key in order:
        t = tasks[key]
        owner = role(t)
        if not (ROOT / ".agents" / (owner + ".md")).is_file():
            raise ValueError(f"{key}: missing profile")
        if t["requirement"] not in requirements:
            raise ValueError(f"{key}: unknown requirement")
        for path in t["inputs"] + t["writes"]:
            local(base, path)
        if owner in READ_ONLY and t["writes"]:
            raise ValueError(f"{key}: read-only role")
        state = t["status"]
        satisfied = all(tasks[d]["status"] == "done" for d in t["depends"])
        if state in ("pending", "changes_requested") and satisfied:
            ready.add(key)
        if "rework_reason" in t and state != "blocked":
            raise ValueError(f"{key}: saved reason outside blocked state")
        if state not in ("pending", "blocked", "changes_requested") and not satisfied:
            raise ValueError(f"{key}: unfinished dependencies")
        if state in ("in_progress", "review", "approved"):
            targets = {p.casefold() for p in t["writes"]}
            if occupied & targets:
                raise ValueError(f"{key}: conflicting write scope")
            occupied.update(targets)
        for field, needed in [
            ("reason", state in ("blocked", "changes_requested")),
            ("report", state in REVIEWED), ("digest", state in REVIEWED),
            ("approval", state in ("approved", "done"))
        ]:
            if field == "reason" and state == "in_progress":
                continue
            if (field in t) != needed:
                raise ValueError(f"{key}: inconsistent {field} for {state}")
        if state in REVIEWED:
            try:
                actual = proof(t, base, tasks, requirements[t["requirement"]])
            except (ValueError, FileNotFoundError) as error:
                if stale is None:
                    raise
                stale[key] = {"issue": "missing or invalid evidence", "detail": str(error)}
                continue
            if t["digest"] != actual or ("approval" in t and t["approval"]["digest"] != actual):
                if stale is None:
                    raise ValueError(f"{key}: stale evidence or approval")
                stale[key] = {"issue": "stale evidence or approval", "observed": actual}
    return [t for t in rows if t["id"] in ready
            and not occupied.intersection(p.casefold() for p in t["writes"])]


def affected_ids(rows, roots):
    affected = set(roots)
    while True:
        children = {t["id"] for t in rows if affected.intersection(t["depends"])}
        if children <= affected:
            return affected
        affected.update(children)


def audit(rows, base):
    """Report all stale proofs without weakening normal queue validation."""
    stale = {}
    _validate(rows, base, stale)
    dependents = sorted(affected_ids(rows, stale) - stale.keys())
    return {"stale": stale, "dependents": dependents,
            "confirm": fingerprint([rows, stale, dependents])}


def reset(rows, roots, reason):
    check(reason, TEXT)
    affected = affected_ids(rows, roots)
    for row in rows:
        key = row["id"]
        if key not in affected or row["status"] == "blocked":
            continue
        for field in ("report", "digest", "approval"):
            row.pop(field, None)
        if key in roots:
            row.update(status="changes_requested", reason=reason)
        elif row["status"] != "changes_requested":
            row["status"] = "pending"
            row.pop("reason", None)


def reopen_stale(rows, base, *, reason, confirm):
    plan = audit(rows, base)
    if not plan["stale"] or confirm != plan["confirm"]:
        raise ValueError("no stale tasks or audit changed; run audit again")
    result = deepcopy(rows)
    reset(result, set(plan["stale"]), reason)
    validate(result, base)
    return result


def transition(rows, base, key, action, *, report=None, reason=None, actor=None, confirm=None):
    """Return a validated copy. Never mutate the caller's queue on failure."""
    rows = deepcopy(rows)
    check(rows, SCHEMAS["tasks"])
    tasks = index(rows)
    if key not in tasks:
        raise ValueError("unknown task")
    t = tasks[key]
    state = t["status"]
    if action == "reopen":
        if state not in REVIEWED:
            raise ValueError("reopen requires a submitted task")
        reset(rows, {key}, reason)
    else:
        ready = validate(rows, base)
        if action == "start" and t in ready:
            for name in t["inputs"]:
                if not local(base, name).is_file():
                    raise ValueError(f"missing input: {name}")
            t.update(status="in_progress")
        elif action == "block" and state in ("pending", "changes_requested", "in_progress"):
            check(reason, TEXT)
            if "reason" in t:
                t["rework_reason"] = t["reason"]
            t.update(status="blocked", reason=reason)
        elif action == "unblock" and state == "blocked":
            t.update(status="pending")
            del t["reason"]
            if "rework_reason" in t:
                t.update(status="changes_requested", reason=t.pop("rework_reason"))
        elif action == "submit" and state == "in_progress":
            check(report, TEXT)
            t.pop("reason", None)
            t.update(status="review", report=report)
            req = index(read(local(base, "requirements.json"), "requirements"))
            t["digest"] = proof(t, base, tasks, req[t["requirement"]])
        elif action == "approve" and state == "review":
            if confirm != t["digest"]:
                raise ValueError("confirm the exact reviewed digest")
            t.update(status="approved", approval={"by": actor, "reason": reason, "digest": confirm})
        elif action == "finish" and state == "approved":
            t["status"] = "done"
        else:
            raise ValueError(f"{key}: cannot {action} from {state}")
    validate(rows, base)
    return rows
