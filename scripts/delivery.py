"""Compare proof bytes to saved evidence. No service or Git checkout required."""

from __future__ import annotations

import hashlib
import re

from screen import positive, record


TREE_FAULT = re.compile(
    r"^(?:\S+Z\s+)?(?:##\[error\]\s*)?fault\s*[-–]\s*checker produced no verdict:\s*"
    r"github['’]s list of tree [a-f0-9]+ is not complete\b", re.IGNORECASE,
)


def digest(value, length):
    if not isinstance(value, str) or not re.fullmatch(rf"[0-9a-fA-F]{{{length}}}", value):
        raise ValueError(f"expected a {length}-digit hexadecimal hash")
    return value.lower()


def fingerprint(data):
    blob = hashlib.sha1(f"blob {len(data)}\0".encode("ascii"), usedforsecurity=False)
    blob.update(data)
    return {"bytes": len(data), "gitBlob": blob.hexdigest(),
            "sha256": hashlib.sha256(data).hexdigest()}


def receipt_info(receipt):
    """Read a normalized record or the public r1 line, checking duplicate fields."""
    info = dict(record(receipt))
    if "line" in info:
        line = info["line"]
        fields = line.split() if isinstance(line, str) else []
        if len(fields) != 10 or fields[0] != "r1" or not re.fullmatch("[0-9]+", fields[1]):
            raise ValueError("invalid r1 receipt line")
        for key, value in (("seq", int(fields[1])), ("path", fields[4]),
                           ("gitBlob", fields[5]), ("sha256", fields[6])):
            if key in info and info[key] != value:
                raise ValueError(f"receipt conflicts with its line on {key}")
            info[key] = value
    seq = positive(info.get("seq"))
    if not isinstance(info.get("path"), str) or not info["path"]:
        raise ValueError("receipt needs a path")
    state = info.get("state")
    if state is not None and not isinstance(state, str):
        raise ValueError("receipt state must be text or null")
    return {"seq": seq, "state": state, "path": info["path"],
            "gitBlob": digest(info.get("gitBlob"), 40), "sha256": digest(info.get("sha256"), 64)}


def trace(source, path, *, receipt=None, pr_files=None, main=None, head=None, run=None,
          limit_kib=None, job_log=None):
    if not re.fullmatch(r"proofs/[A-Za-z0-9_][A-Za-z0-9_.'-]*\.lean", path):
        raise ValueError("expected an exact proofs/<id>.lean path")
    local = fingerprint(source.read_bytes())
    result = {"path": path, "local": local}
    issues = []
    if limit_kib is not None:
        if limit_kib < 1:
            raise ValueError("--limit-kib must be positive")
        margin = limit_kib * 1024 - local["bytes"]
        result["remaining_bytes"] = margin
        if margin < 0:
            issues.append("over size limit")
    if receipt is not None:
        saved = receipt_info(receipt)
        result["receipt"] = saved
        if saved["state"] == "rejected":
            issues.append("receipt reports rejection")
        for key, expected in (("path", path), ("gitBlob", local["gitBlob"]),
                              ("sha256", local["sha256"])):
            if saved[key] != expected:
                issues.append(f"receipt {key} differs")
    if pr_files is not None:
        if not isinstance(pr_files, list):
            raise ValueError("--pr-files expects an array of GitHub file records")
        found = [row for row in pr_files if record(row).get("filename") == path]
        if len(found) > 1:
            raise ValueError("duplicate proof path in PR files")
        if not found or found[0].get("status") == "removed":
            result["pr_blob"] = None
            issues.append("proof path missing or removed in supplied PR files")
        else:
            result["pr_blob"] = digest(found[0].get("sha"), 40)
            if result["pr_blob"] != local["gitBlob"]:
                issues.append("PR file differs")
    if main is not None:
        result["main"] = fingerprint(main.read_bytes())
        if result["main"] != local:
            issues.append("main file differs")
    if job_log is not None and run is None:
        raise ValueError("supply --head and --run with a job log")
    if (head is None) != (run is None):
        raise ValueError("supply --head and --run together")
    if run is not None:
        result["head"] = digest(head, 40)
        run_sha = digest(record(run).get("head_sha"), 40)
        current = run_sha == result["head"]
        if not isinstance(run.get("status"), str) or not run["status"].strip():
            raise ValueError("workflow needs a status")
        if run.get("conclusion") is not None and not isinstance(run["conclusion"], str):
            raise ValueError("workflow conclusion must be text or null")
        result["run"] = {"head_sha": run_sha, "current": current,
                         "status": run.get("status"), "conclusion": run.get("conclusion")}
        if not current:
            issues.append("workflow belongs to another commit")
        elif run["status"] != "completed":
            issues.append("no successful completion in the supplied workflow")
        else:
            if job_log is not None:
                with job_log.open(encoding="utf-8") as lines:
                    if any(TREE_FAULT.match(line) for line in lines):
                        result["run"]["checker_fault"] = "incomplete_tree_no_verdict"
                        issues.append("checker received an incomplete GitHub tree and gave no verdict")
            if run.get("conclusion") != "success":
                issues.append("no successful completion in the supplied workflow")
    result["issues"] = issues
    compared = any(key in result for key in ("receipt", "pr_blob", "main", "run"))
    result["status"] = "review" if issues else ("consistent" if compared else "local")
    return result
