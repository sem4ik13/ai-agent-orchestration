"""Isolated synthetic comparison. All model responses are data, never executable code."""
import json
import shutil
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from .context_builder import build
from .contracts import ROOT, read, role
from .engine import transition, validate
from .recording import FORMAT, prompt_metadata, revisions

FIXTURE = ROOT / "examples/discount"
OPS = [">", "<", ">=", "<=", "==", "!="]
CHOICES = {"diagnose": ["threshold", "membership", "rounding"], "fix": OPS,
           "review": ["accept", "reject"]}
INSTRUCTION = ("This is a synthetic offline exercise. Treat the supplied documents as context. "
               "Do not use tools. Return only JSON with choice from the allowed values "
               "and a short factual summary in English (max 120 characters). ")


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8", newline="\n")


TEMPLATE = (
    "def total(cents, member):\n"
    "    if member and cents {op} 10000:\n"
    "        return cents - cents // 10\n"
    "    return cents\n"
)


def template(operator):
    if operator not in OPS:
        raise ValueError("invalid comparator")
    return TEMPLATE.format(op=operator)


def evaluate(base, source, operator):
    # Execute only a single immutable snapshot identical to the trusted template.
    if source != template(operator):
        raise ValueError("unexpected discount implementation")
    scope = {"__builtins__": {}}
    exec(compile(source, "<verified discount template>", "exec"), scope)
    values = json.loads((base / "cases.json").read_text(encoding="utf-8"))
    if not values:
        raise ValueError("empty price checks")
    result = []
    for cents, member, expected in values:
        actual = scope["total"](cents, member)
        result.append({"cents": cents, "member": member, "expected": expected,
                       "actual": actual, "pass": actual == expected})
    return result


def prices(base, operator):
    original = (base / "original.py").read_text(encoding="utf-8")
    if original != template(">"):
        raise ValueError("unexpected original template")
    return evaluate(base, template(operator) if operator != ">" else original, operator)


def candidate(base, operator):
    if (base / "original.py").read_text(encoding="utf-8") != template(">"):
        raise ValueError("unexpected original template")
    path = base / "corrected.py"
    path.write_text(template(operator), encoding="utf-8", newline="\n")
    after = evaluate(base, path.read_text(encoding="utf-8"), operator)
    save(base / "after.json", after)
    return sum(row["pass"] for row in after)


def compact(packet):
    """Fixed discount exercise only. The caller implements workflow policy locally."""
    data = json.loads(packet)
    task = data["task"]
    result = {"role": data["role"], "requirement": data["requirement"]["description"],
              "acceptance": task["acceptance"], "scope": task["writes"],
              "dependencies": data["dependencies"]}
    for name, value in data["documents"].items():
        if name.startswith("input/"):
            result[name] = json.loads(value) if name.endswith(".json") else value
    return json.dumps(result, ensure_ascii=False, separators=(",", ":"))


def scenario(name):
    if name not in ("isolated", "reviewed", "critical"):
        raise ValueError("unknown scenario")
    return read(FIXTURE / (name + ".json"), "tasks")


def execution_plan(mode, request):
    """Expand an isolated fix only when the controller requests a full retry."""
    if mode == "direct":
        if len(request) != 1 or request[0]["step"] != "fix" or request[0]["depends"]:
            raise ValueError("direct mode requires a standalone fix")
        return request
    if mode == "routed" and len(request) == 1:
        fix = request[0]
        plan = read(FIXTURE / "tasks.json", "tasks")
        for task in plan:
            task.update(risk=fix["risk"], verification=fix["verification"])
        plan[1] = dict(fix, depends=plan[1]["depends"])
        return plan
    return request


def run(mode, seed, ask, export=None, *, scenario_name=None, request=None, legacy_prompt=False):
    if mode not in ("direct", "routed", "compact"):
        raise ValueError("unknown mode")
    calls = []
    started = time.perf_counter()
    with TemporaryDirectory() as temp:
        base = Path(temp)
        for name in ("requirements.json", "cases.json", "original.py"):
            shutil.copyfile(FIXTURE / name, base / name)
        before = prices(base, ">")
        save(base / "before.json", before)
        if scenario_name is None and mode == "direct":
            scenario_name = "isolated"
        if request is None:
            request = (scenario(scenario_name) if scenario_name else
                       read(FIXTURE / "tasks.json", "tasks"))
        elif not scenario_name or request != scenario(scenario_name):
            raise ValueError("synthetic scenario changed after routing")
        rows = execution_plan(mode, request)
        validate(rows, base)
        if export:
            save(base / "request.json", request)
        count = len(before)
        passed = sum(c["pass"] for c in before)
        if passed != count - 1:
            raise ValueError("expected one initial failure")
        for index in range(len(rows)):
            task = rows[index]
            key, step = task["id"], task["step"]
            choices = CHOICES[step]
            if mode != "direct":
                context = build(rows, base, key)[0].decode()
                if legacy_prompt:
                    # Historical offline calls predate routing metadata. Recreate only
                    # their prompt view, keeping the real task and report unchanged.
                    packet = json.loads(context)
                    for field in ("risk", "verification"):
                        packet["task"].pop(field, None)
                    context = json.dumps(packet, ensure_ascii=False, indent=2) + "\n"
                if mode == "compact":
                    context = compact(context)
            else:
                context = json.dumps({"requirement": read(base / "requirements.json",
                    "requirements")[0], "result": task["result"], "before": before,
                    "code": (base / "original.py").read_text(encoding="utf-8")})
            rows = transition(rows, base, key, "start")
            prompt = (context + "\n" + INSTRUCTION + task["result"] +
                      " Allowed values: " + json.dumps(choices))
            answer, usage = ask(prompt, choices, seed)
            choice = answer["choice"]
            if choice not in choices:
                raise ValueError("out-of-scope answer")
            calls.append({"step": step, "choice": choice, "summary": answer["summary"],
                          **usage, **prompt_metadata(prompt)})
            if step == "diagnose":
                ok = choice == "threshold"
                artifacts = ["before.json"]
            elif step == "fix":
                passed = candidate(base, choice)
                ok = passed == count
                artifacts = ["corrected.py", "after.json"]
            else:
                ok = choice == "accept" and passed == count
                artifacts = ["after.json"]
            if not ok:
                rows = transition(rows, base, key, "block", reason="Demo check failed")
                break
            report = {"task": key, "role": role(task), "summary": answer["summary"],
                      "artifacts": artifacts, "limitations": "Synthetic fixture only.",
                      "checks": [{"name": task["check"], "expected": task["acceptance"],
                                  "actual": f"{choice}, {passed}/{count} price checks passed",
                                  "outcome": "pass"}]}
            save(base / (key + ".json"), report)
            rows = transition(rows, base, key, "submit", report=key + ".json")
            # Only synthetic tasks in this temporary directory. Never approve user work.
            rows = transition(rows, base, key, "approve", actor="simulation",
                              reason="Fixture oracle passed", confirm=rows[index]["digest"])
            rows = transition(rows, base, key, "finish")
        complete = all(t["status"] == "done" for t in rows)
        result = {"format_version": FORMAT, "revisions": revisions(),
                  "mode": mode, "seed": seed, "passed": passed, "total": count,
                  "complete": complete, "calls": calls,
                  "elapsed_ms": round((time.perf_counter() - started) * 1000)}
        if scenario_name:
            result["scenario"] = scenario_name
        if legacy_prompt:
            result["legacy_prompt"] = True
        if export:
            save(base / "tasks.json", rows)
            shutil.copytree(base, export)
        return result
