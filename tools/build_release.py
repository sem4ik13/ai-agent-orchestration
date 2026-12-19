"""Build a versioned offline source bundle. No Git operations or uploads."""
import hashlib
import json
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from .check_repo import check
from .contracts import ROOT
from .verify_release import verify


def main():
    files = check()
    config = files["pyproject.toml"].read_text(encoding="utf-8")
    version = re.search(r'^version = "([0-9.]+(?:rc[0-9]+)?)"$', config, re.M)
    if not version:
        raise ValueError("invalid project version")
    tag = "v" + version[1].replace("rc", "-rc.")
    stem = "ai-agent-orchestration-" + tag
    output = ROOT / "dist" / tag
    if output.resolve() != output:
        raise ValueError("unexpected output path")
    output.mkdir(parents=True, exist_ok=False)
    archive = output / (stem + ".zip")
    manifest = output / "manifest.json"
    hashes = {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in files.items()}
    manifest.write_text(json.dumps(hashes, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8", newline="\n")
    with ZipFile(archive, "x") as bundle:
        for name in sorted(files):
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            bundle.writestr(info, files[name].read_bytes(), compress_type=ZIP_DEFLATED,
                            compresslevel=9)
    errors = verify(manifest, archive)
    if errors:
        raise ValueError(errors)
    lines = [hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name
             for p in (archive, manifest)]
    (output / "SHA256SUMS").write_text("\n".join(lines) + "\n",
                                        encoding="utf-8", newline="\n")
    print("Verified", archive.name, lines[0].split()[0])


if __name__ == "__main__":
    main()
