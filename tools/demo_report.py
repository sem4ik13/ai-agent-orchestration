"""Offline replay of recorded choices and summary of paired runs."""
import argparse
import json
from pathlib import Path
from statistics import median

from .discount_demo import run
from .recording import FORMAT, verify_prompt


def replay(record, export=None):
    calls = iter(record["calls"])

    def recorded(prompt, choices, seed):
        call = next(calls, None)
        verify_prompt(record, call, prompt)
        return {"choice": call["choice"], "summary": call["summary"]}, {}

    result = run(record["mode"], record["seed"], recorded, export,
                 scenario_name=record.get("scenario"),
                 legacy_prompt=record.get("legacy_prompt", False))
    if next(calls, None) or any(result[k] != record[k] for k in ("passed", "complete", "total")):
        raise ValueError("replay disagrees with recorded results")


def summarize(data):
    runs = data["runs"]
    version = data.get("format_version", 1)
    if version not in (1, FORMAT) or any(r.get("format_version", 1) != version for r in runs):
        raise ValueError("unsupported or mixed recording versions")
    modes = data.get("modes", ["direct", "routed"])
    pairs = {(r["seed"], r["mode"]) for r in runs}
    expected = {(41 + i, m) for i in range(data["planned_pairs"]) for m in modes}
    if pairs != expected or len(runs) != len(expected):
        raise ValueError("incomplete or duplicate pairs")
    summary = {}
    for mode in modes:
        rows = [r for r in runs if r["mode"] == mode]
        metrics = {}
        for field in ("input", "output", "tokens", "calls", "elapsed_ms"):
            values = []
            for row in rows:
                calls = row["calls"]
                if field == "tokens":
                    value = sum(c["input"] + c["output"] for c in calls)
                elif field == "calls":
                    value = len(calls)
                elif field == "elapsed_ms":
                    value = row[field]
                else:
                    value = sum(c[field] for c in calls)
                values.append(value)
            metrics[field] = {"median": median(values), "min": min(values), "max": max(values)}
        summary[mode] = {"complete": sum(r["complete"] for r in rows), **metrics}
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    data = json.loads(args.results.read_text(encoding="utf-8"))
    print(json.dumps(summarize(data), indent=2))
    if args.replay:
        if data.get("format_version", 1) == 1:
            print("Legacy v1: prompt length only, no original prompt digest")
        for record in data["runs"]:
            replay(record)
        print("Offline replay OK:", len(data["runs"]))


if __name__ == "__main__":
    main()
