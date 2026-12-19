"""Versioned recording metadata for the discount exercise."""
import hashlib

from .contracts import ROOT

FORMAT = 2


def prompt_metadata(prompt):
    content = prompt.encode("utf-8")
    return {"prompt_bytes": len(content), "prompt_sha256": hashlib.sha256(content).hexdigest()}


def revisions():
    names = [".agents/archaeologist_qa.md", ".agents/developer.md", ".agents/reviewer.md",
             "tools/routing.py", "tools/context_builder.py", "workflows/bugfix.md"]
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in names}


def verify_prompt(record, call, prompt):
    version = record.get("format_version", 1)
    if version not in (1, FORMAT):
        raise ValueError("unsupported recording version")
    actual = prompt_metadata(prompt)
    if not call or call.get("prompt_bytes") != actual["prompt_bytes"]:
        raise ValueError("recorded context size differs")
    if version == FORMAT or "prompt_sha256" in call:
        if call.get("prompt_sha256") != actual["prompt_sha256"]:
            raise ValueError("recorded prompt SHA-256 differs")
