"""Shared JSON Schema definitions. Runtime checks cover only this small vocabulary."""
import json
import ntpath
import re
from pathlib import Path, PureWindowsPath

ROOT = Path(__file__).resolve().parents[1]
ROUTES = {
    "greenfield": {"brief": "analyst", "plan": "planner", "setup": "initializer",
                   "design": "ui", "api": "backend", "client": "frontend",
                   "acceptance": "qa", "review": "reviewer", "record": "chronicler"},
    "legacy-maintenance": {"audit": "auditor", "baseline": "archaeologist_qa",
                           "plan": "planner", "change": "developer", "test": "qa",
                           "review": "reviewer", "record": "chronicler"},
    "bugfix": {"diagnose": "archaeologist_qa", "plan": "planner",
               "fix": "developer", "api": "backend", "client": "frontend",
               "test": "qa", "review": "reviewer", "record": "chronicler"},
    "release": {"package": "developer", "verify": "reviewer", "record": "chronicler"},
}
STATES = ["pending", "blocked", "in_progress", "review", "changes_requested",
          "approved", "done"]
TEXT = {"type": "string", "pattern": r"\S"}
ID = {"type": "string", "pattern": "^[A-Z][A-Z0-9_-]{0,63}$"}
HASH = {"type": "string", "pattern": "^[a-f0-9]{64}$"}


def array(item, minimum=0):
    return {"type": "array", "items": item, "minItems": minimum, "uniqueItems": True}


def record(required, **optional):
    return {"type": "object", "properties": {**required, **optional},
            "required": list(required), "additionalProperties": False}


REPORT = record({"task": ID, "role": TEXT, "summary": TEXT, "checks": array(
    record({"name": TEXT, "expected": TEXT, "actual": TEXT,
            "outcome": {"enum": ["pass", "fail", "skipped"]}}), 1),
    "artifacts": array(TEXT, 1), "limitations": TEXT})
DECISION = record({"by": TEXT, "reason": TEXT, "digest": HASH})
TASK = record({
    "id": ID, "workflow": {"enum": list(ROUTES)}, "step": TEXT,
    "requirement": ID, "result": TEXT, "acceptance": TEXT, "check": TEXT,
    "depends": array(ID), "status": {"enum": STATES},
    "inputs": array(TEXT), "writes": array(TEXT),
}, reason=TEXT, rework_reason=TEXT, report=TEXT, digest=HASH, approval=DECISION,
    risk={"enum": ["low", "medium", "high"]},
    verification={"enum": ["automated", "manual"]})
SCHEMAS = {"tasks": array(TASK, 1), "report": REPORT,
           "requirements": array(record({"id": ID, "description": TEXT}), 1)}


def schema(name):
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", **SCHEMAS[name]}


def check(value, spec, path="$"):
    if "enum" in spec:
        if value not in spec["enum"]:
            raise ValueError(f"{path}: invalid choice")
    elif spec["type"] == "string":
        if (not isinstance(value, str) or not re.search(spec["pattern"], value)
                or value.strip() != value or value in ("-", "?", "...")):
            raise ValueError(f"{path}: invalid text")
    elif spec["type"] == "object":
        if not isinstance(value, dict):
            raise ValueError(f"{path}: expected object")
        missing = set(spec["required"]) - value.keys()
        unknown = value.keys() - spec["properties"].keys()
        if missing or unknown:
            raise ValueError(f"{path}: missing {sorted(missing)}, unknown {sorted(unknown)}")
        for key, child in value.items():
            check(child, spec["properties"][key], f"{path}.{key}")
    elif spec["type"] == "array":
        if not isinstance(value, list) or len(value) < spec["minItems"]:
            raise ValueError(f"{path}: invalid list")
        seen = set()
        for i, child in enumerate(value):
            check(child, spec["items"], f"{path}[{i}]")
            canonical = json.dumps(child, sort_keys=True)
            if canonical in seen:
                raise ValueError(f"{path}: duplicate item")
            seen.add(canonical)


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def read(path, name):
    data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    check(data, SCHEMAS[name])
    return data


def role(task):
    route = ROUTES[task["workflow"]]
    if task["step"] not in route:
        raise ValueError(f"{task['id']}: unknown workflow step")
    return route[task["step"]]


def reserved(part):
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(part)
    return PureWindowsPath(part).is_reserved()


def local(base, name):
    """Only explicit relative file paths inside the queue directory."""
    pieces = name.split("/")
    for part in pieces:
        if (not part or reserved(part) or part.startswith(".") or part.endswith((" ", "."))
                or any(c in part for c in '\\:*?"<>|\r\n\x00')
                or part.lower() in {"backups", "secrets", "credentials", "tasks.json"}
                or part.lower().endswith((".key", ".pem", ".log", ".pfx", ".env"))):
            raise ValueError(f"disallowed path: {name!r}")
    path = base.joinpath(*pieces)
    if path.resolve() != base.resolve().joinpath(*pieces) or not path.resolve().is_relative_to(base.resolve()):
        raise ValueError(f"outside scope or linked file: {name}")
    return path
