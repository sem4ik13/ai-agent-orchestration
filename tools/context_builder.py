"""Build a bounded UTF-8 JSON packet for one eligible task."""
import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.contracts import ROOT, local, read, role
from tools.engine import index, validate
from tools.routing import decide


def encode(data):
    return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"


def build(rows, base, key, limit=32768, *, auto=False):
    ready = validate(rows, base)
    tasks = index(rows)
    task = tasks.get(key)
    if not task or (task not in ready and task["status"] != "in_progress"):
        raise ValueError("task unavailable for execution")
    owner = role(task)
    profile = ".agents/" + owner + ".md"
    workflow = "workflows/" + task["workflow"] + ".md"
    docs = [profile, workflow, "docs/SECURITY_AND_ENV.md", "templates/report.md"]
    decision = decide(rows, base, key) if auto else None
    if decision and decision["mode"] != "routed":
        # Retain profile and access rules even for the smallest packet.
        docs.remove(workflow)
        if decision["mode"] == "direct":
            docs.remove("templates/report.md")
    sources = {"kit/" + name: ROOT / name for name in docs}
    for name in task["inputs"]:
        sources["input/" + name] = local(base, name)
    catalog = {name for row in rows for name in row["inputs"]}
    excluded = catalog - set(task["inputs"])
    deps = {}
    for dep in task["depends"]:
        report = read(local(base, tasks[dep]["report"]), "report")
        deps[dep] = {k: report[k] for k in ("summary", "limitations", "artifacts")}
    requirements = index(read(local(base, "requirements.json"), "requirements"))
    packet = {"role": owner, "task": task, "requirement": requirements[task["requirement"]],
              "dependencies": deps, "documents": {}}
    remaining = limit
    for name, path in sources.items():
        if not path.is_file() or path.suffix.lower() not in {
                ".md", ".txt", ".json", ".py", ".ts", ".tsx", ".csv", ".yaml", ".yml"}:
            raise ValueError(f"missing or unsupported input: {name}")
        if path.stat().st_size > remaining:
            raise ValueError("context budget exceeded")
        data = path.read_bytes()
        remaining -= len(data)
        packet["documents"][name] = data.decode("utf-8-sig")
    if decision:
        packet["routing"] = decision
    if decision and decision["mode"] != "routed":
        payload = (json.dumps(packet, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
    else:
        payload = encode(packet)
    if len(payload) > limit:
        raise ValueError(f"context budget exceeded: {len(payload)} > {limit} bytes")
    return payload, len(excluded)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("queue", type=Path)
    ap.add_argument("--task", required=True)
    ap.add_argument("--max-bytes", type=int, default=32768)
    ap.add_argument("--auto", action="store_true", help="select context by risk and graph")
    ap.add_argument("--explain", action="store_true", help="print routing decision only")
    args = ap.parse_args()
    try:
        rows = read(args.queue, "tasks")
        if args.explain:
            print(json.dumps(decide(rows, args.queue.parent, args.task), indent=2))
            return 0
        data, skipped = build(rows, args.queue.parent, args.task, args.max_bytes, auto=args.auto)
        print(f"bytes={len(data)} excluded_inputs={skipped}", file=sys.stderr)
        sys.stdout.buffer.write(data)
    except (ValueError, OSError) as exc:
        print(f"invalid: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
