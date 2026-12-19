"""Apply one explicit action to a local tasks.json."""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.contracts import read
from tools.engine import audit, index, reopen_stale, transition


def update(path, key, action, **options):
    if path.name != "tasks.json" or path.is_symlink():
        raise ValueError("use a regular tasks.json in its own project directory")
    lock = path.with_suffix(".lock")
    with lock.open("x") as stream:
        stream.write(str(os.getpid()))
    temp = None
    try:
        previous = path.read_bytes()
        original = read(path, "tasks")
        if action == "reopen-stale":
            rows = reopen_stale(original, path.parent, **options)
        else:
            rows = transition(original, path.parent, key, action, **options)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                         dir=path.parent, delete=False) as out:
            temp = Path(out.name)
            json.dump(rows, out, ensure_ascii=False, indent=2)
            out.write("\n")
            out.flush()
            os.fsync(out.fileno())
        if path.read_bytes() != previous:
            raise ValueError("queue changed during update")
        backups = path.parent / "backups"
        if backups.is_symlink() or backups.resolve() != path.parent.resolve() / "backups":
            raise ValueError("invalid backup directory")
        backups.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=backups, suffix=".json", delete=False) as saved:
            saved.write(previous)
        if Path(saved.name).read_bytes() != previous:
            raise ValueError("backup verification failed")
        if path.read_bytes() != previous:
            raise ValueError("queue changed before commit")
        temp.replace(path)
        if action == "reopen-stale":
            return {"changed": [t["id"] for t, old in zip(rows, original) if t != old]}
        return index(rows)[key]
    finally:
        if temp:
            temp.unlink(missing_ok=True)
        lock.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("queue", type=Path)
    parser.add_argument("task", nargs="?")
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("start", "finish", "unblock"):
        actions.add_parser(name)
    for name in ("block", "reopen"):
        actions.add_parser(name).add_argument("--reason", required=True)
    actions.add_parser("submit").add_argument("--report", required=True)
    actions.add_parser("audit")
    recovery = actions.add_parser("reopen-stale")
    recovery.add_argument("--confirm", required=True)
    recovery.add_argument("--reason", required=True)
    approval = actions.add_parser("approve")
    for name in ("actor", "reason", "confirm"):
        approval.add_argument("--" + name, required=True)
    args = vars(parser.parse_args())
    try:
        path, key, action = args.pop("queue"), args.pop("task"), args.pop("action")
        if (key is None) != (action in ("audit", "reopen-stale")):
            parser.error("provide a task ID only for single-task commands")
        if action == "audit":
            task = audit(read(path, "tasks"), path.parent)
        else:
            task = update(path, key, action, **args)
        print(json.dumps(task, ensure_ascii=False, indent=2))
    except (OSError, ValueError) as exc:
        print(f"invalid: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
