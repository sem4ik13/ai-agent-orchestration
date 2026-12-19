"""Route the discount exercise from requirements. Offline replay by default."""
import argparse
import json
from pathlib import Path

from .contracts import ROOT
from .discount_demo import FIXTURE, run, save, scenario
from .local_model import infer
from .recording import verify_prompt
from .routing import decide, execute


def recorded(mode, seed):
    series = "context" if mode == "compact" else "local-02"
    path = ROOT / "benchmarks" / series / "results.json"
    runs = json.loads(path.read_text(encoding="utf-8"))["runs"]
    record = next(r for r in runs if r["mode"] == mode and r["seed"] == seed)
    calls = iter(record["calls"])

    def ask(prompt, choices, current_seed):
        c = next(calls, None)
        verify_prompt(record, c, prompt)
        return {"choice": c["choice"], "summary": c["summary"]}, {
            "input": c["input"], "output": c["output"]}

    return ask


def demonstrate(name, seed, live=False, output=None):
    rows = scenario(name)
    decision = decide(rows, FIXTURE, rows[0]["id"])

    def attempt(mode):
        ask = infer if live else recorded(mode, seed)
        result = run(mode, seed, ask, output / mode if output else None,
                     scenario_name=name, request=rows, legacy_prompt=not live)
        if not live:
            result.pop("elapsed_ms")
            result["source_verification"] = "legacy_v1_length_only"
        return result

    outcome = execute(decision, attempt)
    outcome.update(scenario=name, source="ollama" if live else "offline_replay")
    return outcome


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=["isolated", "reviewed", "critical"])
    parser.add_argument("--seed", type=int, choices=range(41, 47), default=42)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
    outcome = demonstrate(args.scenario, args.seed, args.live, args.output)
    if args.output:
        save(args.output / "decision.json", outcome)
    print(json.dumps(outcome, ensure_ascii=False, indent=2))
    return 0 if outcome["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
