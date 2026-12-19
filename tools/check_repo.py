"""Check distributable sources, local links, JSON, queues and recorded metrics."""
import json
import re

from .contracts import ROOT, SCHEMAS, read, schema, unique
from .demo_report import summarize
from .engine import validate

TOP = {"README.md", "README_RU.md", "CHANGELOG.md", "AGENTS.md", "LICENSE",
       "pyproject.toml", ".gitattributes", ".gitignore", "SECURITY.md",
       "ROADMAP.md", "CONTRIBUTING.md"}
DIRECTORIES = {".agents", ".github", "benchmarks", "core", "docs", "examples",
               "integrations", "schemas", "templates", "tests", "tools", "workflows"}
SKIP = {".git", ".venv", "work", "backups", "dist", "__pycache__", ".ruff_cache",
        ".pytest_cache", ".idea", ".vscode"}
PRIVATE = re.compile(
    r"(?i)(?:\b[a-z]:[\\/]|/(?:home|Users)/[^\s/]+/|[\w.+-]+@[\w.-]+\.[a-z]{2,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:ghp_|sk-)[a-z0-9_-]{20,}"
    r"|(?:password|secret|api_key)\s*[:=]\s*['" + '"' + r"][^'\s]{6,})"
)


def sources(base=ROOT):
    def visit(folder):
        for p in sorted(folder.iterdir()):
            if p.name in SKIP:
                continue
            if p.is_symlink() or p.resolve() != p.absolute():
                raise ValueError(f"linked path: {p.name}")
            if p.is_dir():
                if folder == base and p.name not in DIRECTORIES:
                    raise ValueError(f"unexpected directory: {p.name}")
                yield from visit(p)
            else:
                name = p.relative_to(base).as_posix()
                if folder == base:
                    allowed = name in TOP
                else:
                    allowed = (p.suffix in {".json", ".py", ".md"}
                               or name == ".github/workflows/ci.yml")
                if not allowed or p.name.startswith(".env") or not p.is_file():
                    raise ValueError(f"unexpected file: {name}")
                yield name, p
    return dict(visit(base))


def check():
    files = sources()
    required = TOP | {".github/workflows/ci.yml", "examples/discount/tasks.json"}
    if required - files.keys():
        raise ValueError(f"missing release files: {sorted(required - files.keys())}")
    links = 0
    for name, path in files.items():
        text = path.read_text(encoding="utf-8")
        if PRIVATE.search(text) or PRIVATE.search(name):
            raise ValueError(f"review possible private data in {name}")
        if path.suffix == ".json":
            json.loads(text, object_pairs_hook=unique)
            if path.name == "tasks.json":
                validate(read(path, "tasks"), path.parent)
            if path.name == "results.json":
                summarize(json.loads(text))
        if path.suffix == ".md":
            for ref in re.findall(r"\]\(([^)]+)\)", text):
                if ref.startswith(("https://", "#")):
                    continue
                target = (path.parent / ref.split("#")[0]).resolve()
                if not target.is_relative_to(ROOT) or target.relative_to(ROOT).as_posix() not in files:
                    raise ValueError(f"broken link: {name} -> {ref}")
                links += 1
    for key in SCHEMAS:
        path = ROOT / "schemas" / (key + ".schema.json")
        if json.loads(path.read_text(encoding="utf-8")) != schema(key):
            raise ValueError(f"outdated schema: {key}")
    print(f"OK: {len(files)} source files, {links} local links")
    return files


if __name__ == "__main__":
    check()
