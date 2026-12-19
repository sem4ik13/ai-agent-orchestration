"""Retry failed compact cases from a local benchmark using full role packets."""
import argparse
import json
from pathlib import Path

from .demo_report import replay, summarize
from .discount_demo import run, save
from .local_model import MODEL, OPTIONS, infer


def retry(data, ask, output):
    summarize(data)
    if data["model"] != MODEL or data["options"] != OPTIONS:
        raise ValueError("model configuration differs")
    output.mkdir(parents=True, exist_ok=False)
    results = []
    for record in data["runs"]:
        if record["mode"] == "compact" and not record["complete"]:
            seed = record["seed"]
            replay(record, output / f"failed-{seed}")
            new = run("routed", seed, ask, output / f"retry-{seed}")
            tokens = sum(c["input"] + c["output"] for c in record["calls"] + new["calls"])
            results.append({"seed": seed, "both_attempts_tokens": tokens, "retry": new})
    save(output / "retries.json", results)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = json.loads(args.results.read_text(encoding="utf-8"))
    for item in retry(data, infer, args.output):
        print(item["seed"], item["retry"]["complete"], item["both_attempts_tokens"])


if __name__ == "__main__":
    main()
