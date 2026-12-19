"""Force a stale artifact and retry on an isolated replay, with optional Ollama inference."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .context_builder import build
from .contracts import ROOT, read
from .demo_report import replay
from .discount_demo import CHOICES, INSTRUCTION, candidate, save
from .engine import transition, validate
from .local_model import infer


def recover(ask):
    records = json.loads((ROOT / "benchmarks/local-01/results.json").read_text(encoding="utf-8"))
    record = next(r for r in records["runs"] if r["mode"] == "routed")
    with TemporaryDirectory() as tmp:
        base = Path(tmp) / "sample"
        replay(record, base)
        rows = read(base / "tasks.json", "tasks")
        validate(rows, base)
        # Controlled fault: replace the accepted version with the original condition.
        failed = candidate(base, ">")
        try:
            validate(rows, base)
        except ValueError as error:
            if "D2: stale evidence" not in str(error):
                raise
            detected = str(error)
        else:
            raise RuntimeError("stale artifact was accepted")
        reason = "The exported copy reverted to the original condition. Repeat the boundary check."
        rows = transition(rows, base, "D2", "reopen", reason=reason)
        reset = [t["status"] for t in rows]
        steps = []
        for i in (1, 2):
            t = rows[i]
            key, step = t["id"], t["step"]
            choices = CHOICES[step]
            prompt = (build(rows, base, key)[0].decode() + "\n" + INSTRUCTION +
                      t["result"] + " Allowed values: " + json.dumps(choices))
            rows = transition(rows, base, key, "start")
            answer, usage = ask(prompt, choices, 51)
            choice = answer["choice"]
            steps.append({"step": step, **answer, **usage})
            if step == "fix":
                passed = candidate(base, choice)
                if passed != 8:
                    raise ValueError("retry failed price checks")
            elif choice != "accept":
                raise ValueError("retry rejected")
            report = read(base / (key + ".json"), "report")
            report["summary"] = answer["summary"]
            report["checks"][0]["actual"] = f"retry: {choice}, {passed}/8 price checks passed"
            save(base / (key + ".json"), report)
            rows = transition(rows, base, key, "submit", report=key + ".json")
            if step == "fix":
                rows = transition(rows, base, key, "approve", actor="simulation",
                                  reason="Synthetic retry only", confirm=rows[i]["digest"])
                rows = transition(rows, base, key, "finish")
        validate(rows, base)
        return {"injected": "stale comparator", "passed_after_fault": failed,
                "detected": detected, "after_reopen": reset, "retry": steps,
                "passed_after_retry": passed, "final": [t["status"] for t in rows]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if args.live:
        result = recover(infer)
    else:
        saved = ROOT / "benchmarks/recovery.json"
        records = iter(json.loads(saved.read_text(encoding="utf-8"))["retry"])
        result = recover(lambda *args: (next(records), {}))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
