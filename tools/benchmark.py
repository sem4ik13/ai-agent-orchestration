"""Run a paired Ollama benchmark. Output always goes to a new directory."""
import argparse
from pathlib import Path

from .discount_demo import run, save
from .local_model import infer, model_info
from .recording import FORMAT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pairs", type=int, choices=range(1, 11), default=3)
    parser.add_argument("--context-study", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    info = {"format_version": FORMAT, **model_info(),
            "planned_pairs": args.pairs, "runs": []}
    info["modes"] = ["routed", "compact"] if args.context_study else ["direct", "routed"]
    _, info["warmup_excluded"] = infer("Choose ok and summarize in one word.", ["ok"], 1)
    print("warmup", info["warmup_excluded"], flush=True)
    for i in range(args.pairs):
        modes = info["modes"].copy()
        if i % 2:
            modes.reverse()
        for mode in modes:
            result = run(mode, 41 + i, infer, args.output / mode if i == 0 else None)
            info["runs"].append(result)
            save(args.output / "results.json", info)
            print(i + 1, mode, result["passed"], result["complete"], result["elapsed_ms"], flush=True)


if __name__ == "__main__":
    main()
