"""Compare a local ZIP against an independently approved file manifest."""
import argparse
import hashlib
import json
import re
import sys
import zlib
from pathlib import Path
from zipfile import BadZipFile, ZipFile


def unique_entries(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError(f"duplicate manifest key: {name!r}")
        result[name] = value
    return result


def verify(manifest, archive):
    expected = json.loads(Path(manifest).read_text(encoding="utf-8"),
                          object_pairs_hook=unique_entries)
    if not isinstance(expected, dict) or not expected:
        raise ValueError("expected a nonempty manifest object")
    for name, digest in expected.items():
        if ("\\" in name or ":" in name or "\x00" in name
                or any(p in ("", ".", "..") for p in name.split("/"))
                or not isinstance(digest, str)
                or not re.fullmatch("[0-9a-f]{64}", digest)):
            raise ValueError(f"invalid manifest entry: {name!r}")

    seen = set()
    errors = []
    with ZipFile(archive) as package:
        for item in package.infolist():
            name = item.filename
            if name in seen:
                errors.append(f"duplicate: {name!r}")
                continue
            seen.add(name)
            if name not in expected:
                errors.append(f"extra: {name!r}")
                continue
            digest = hashlib.sha256()
            with package.open(item) as stream:
                for block in iter(lambda: stream.read(65536), b""):
                    digest.update(block)
            if digest.hexdigest() != expected[name]:
                errors.append(f"mismatch: {name!r}")
    errors.extend(f"missing: {name!r}" for name in sorted(expected.keys() - seen))
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest")
    parser.add_argument("archive")
    args = parser.parse_args()
    try:
        errors = verify(args.manifest, args.archive)
    except (ValueError, OSError, BadZipFile, RuntimeError, EOFError, zlib.error) as error:
        print(f"invalid: {error}", file=sys.stderr)
        return 1
    if errors:
        print(*errors, sep="\n", file=sys.stderr)
        return 1
    print("OK: paths and SHA-256 match")
    return 0


if __name__ == "__main__":
    sys.exit(main())
