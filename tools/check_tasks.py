"""Validate and route the next tasks without changing the queue."""
import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.contracts import read, role
from tools.engine import validate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("queue", type=Path)
    parser.add_argument("--role")
    args = parser.parse_args()
    try:
        tasks = read(args.queue, "tasks")
        ready = validate(tasks, args.queue.parent)
        if args.role:
            ready = [t for t in ready if role(t) == args.role]
    except (OSError, ValueError) as error:
        print(f"invalid: {error}", file=sys.stderr)
        return 1
    print(f"ready={len(ready)} total={len(tasks)}")
    for task in ready:
        print(task["id"], role(task), task["result"], sep=" | ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
