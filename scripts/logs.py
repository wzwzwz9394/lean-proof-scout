"""Summarize saved Lean axiom reports without running Lean or loading source files."""

from __future__ import annotations

import hashlib
from pathlib import Path
import re

from audit import STANDARD

AXIOMS = re.compile(
    r"'(?P<name>[^ \t]+)' (?:does not depend on any axioms|depends on axioms: \[(?P<deps>.+)\])"
)
HEADER = re.compile(
    r"Lean \(version .+\)|Original statement git blob [0-9a-f]{40}|[0-9a-f]{64}  .+"
)
AUXILIARY = "Local auxiliary results only."


def inspect_log(path: Path, label: str, required):
    """Count each declaration once per log and retain evidence of any conflict."""
    result = {"label": label, "scope": "unspecified", "declarations": [], "issues": []}
    issues = result["issues"]
    if path.is_symlink() or not path.is_file():
        issues.append("missing or non-regular log")
        return result
    try:
        raw = path.read_bytes()
        lines = raw.decode("utf-8").splitlines()
    except (OSError, UnicodeError):
        issues.append("cannot read log as UTF-8")
        return result

    result["sha256"] = hashlib.sha256(raw).hexdigest()
    records = {}
    exits = []
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if not line or HEADER.fullmatch(line):
            continue
        if not line.isprintable():
            issues.append(f"unexpected control character on line {number}")
            continue
        if line == AUXILIARY:
            result["scope"] = "auxiliary"
            continue
        if re.fullmatch(r"Exit -?[0-9]+", line):
            exits.append(line)
            continue
        match = AXIOMS.fullmatch(line)
        if not match:
            issues.append(f"unrecognized line {number}")
            continue
        name, deps = match.groups()
        axioms = {item.strip() for item in deps.split(",")} if deps else set()
        if "" in axioms:
            issues.append(f"malformed axiom list on line {number}")
            continue
        if name in records:
            issues.append(f"duplicate declaration on line {number}")
        records.setdefault(name, set()).update(axioms)

    if exits != ["Exit 0"]:
        issues.append("expected one successful exit record")
    if not records:
        issues.append("no axiom reports")
    for name in required:
        if name not in records:
            issues.append(f"missing required declaration {name}")
    for name, deps in sorted(records.items()):
        rejected = sorted(deps - STANDARD)
        if rejected:
            issues.append(f"{name} uses {', '.join(rejected)}")
        result["declarations"].append({"name": name, "axioms": sorted(deps)})
    return result


def summarize(source: Path, required=(), expect_logs=None):
    """Read one log or a batch root containing one directory per case."""
    if expect_logs is not None and expect_logs < 1:
        raise ValueError("--expect-logs must be positive")
    if any(not n or not n.isprintable() or " " in n for n in required):
        raise ValueError("--require needs a declaration name without spaces")
    if source.is_symlink():
        raise ValueError("provide a directory or log directly, without a symbolic link")
    if source.is_file():
        logs = [inspect_log(source, source.name, required)]
    elif source.is_dir():
        logs = []
        for folder in sorted(source.iterdir()):
            if folder.name.startswith("."):
                continue
            if folder.is_symlink():
                raise ValueError("batch directories must not contain symbolic links")
            if folder.is_dir():
                logs.append(inspect_log(folder / "Lean.log", folder.name, required))
        if not logs:
            raise ValueError("no case directories found, supply a log or a batch root")
    else:
        raise ValueError("provide an existing log file or batch directory")

    issues = []
    if expect_logs is not None and len(logs) != expect_logs:
        issues.append(f"expected {expect_logs} cases, found {len(logs)}")
    flagged = sum(bool(log["issues"]) for log in logs)
    return {
        "status": "review" if flagged or issues else "recorded",
        "cases": len(logs),
        "auxiliary_cases": sum(log["scope"] == "auxiliary" for log in logs),
        "declarations": sum(len(log["declarations"]) for log in logs),
        "flagged_cases": flagged,
        "required": list(required),
        "issues": issues,
        "logs": logs,
    }
