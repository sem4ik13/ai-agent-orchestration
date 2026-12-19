"""Run a synthetic release review without modifying the workspace."""
import hashlib
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.verify_release import verify


def main():
    name = "reports/summary.csv"
    approved = b"category,count\nbooks,3\n"
    with TemporaryDirectory() as folder:
        root = Path(folder)
        manifest = root / "approved.json"
        manifest.write_text(json.dumps({name: hashlib.sha256(approved).hexdigest()}),
                            encoding="utf-8")
        cases = [
            ("wrong-root", "bundle/" + name, approved, ["extra", "missing"]),
            ("stale-copy", name, b"category,count\nbooks,2\n", ["mismatch"]),
            ("corrected", name, approved, []),
        ]
        for label, path, data, expected in cases:
            archive = root / (label + ".zip")
            with ZipFile(archive, "w") as package:
                package.writestr(path, data)
            errors = verify(manifest, archive)
            print(label, " | ".join(errors) or "OK")
            if [error.split(":")[0] for error in errors] != expected:
                raise RuntimeError(f"unexpected review result: {label}")


if __name__ == "__main__":
    main()
