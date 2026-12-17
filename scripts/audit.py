"""Run a two-stage Lean audit in a throwaway module, never in the source tree."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

INSPECTOR = Path(__file__).resolve().parents[1] / "assets" / "Inspect.lean"
STANDARD = frozenset({"propext", "Classical.choice", "Quot.sound"})
MARKER = "SCOUT_RESULT "
NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9']*(?:\.[A-Za-z_][A-Za-z_0-9']*)*")


class AuditError(Exception):
    """A Lean invocation failed or its result could not be verified."""


def invoke(lean, args, timeout, *, code=None, env=None):
    try:
        proc = subprocess.run(
            [lean, *args], input=code, env=env, timeout=timeout,
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
    except subprocess.TimeoutExpired as exc:
        raise AuditError(f"Lean exceeded the {timeout}s per-process limit") from exc
    except FileNotFoundError as exc:
        raise AuditError("Lean executable not found. Set --lean or add Lean to PATH.") from exc
    if proc.returncode:
        messages = []
        for line in proc.stdout.splitlines():
            try:
                item = json.loads(line)
            except ValueError:
                messages.append(line)
                continue
            if isinstance(item, dict) and item.get("severity") == "error":
                pos = item.get("pos", {})
                messages.append(f"line {pos.get('line', '?')}: {item.get('data')}")
        details = "\n".join([*messages, proc.stderr]).strip()
        raise AuditError(details or f"Lean exited with status {proc.returncode}")
    return proc.stdout


def decode_reports(output, targets):
    """Require exactly one unambiguous inspector result per requested name."""
    reports = {}
    wanted = set(targets)
    for line in output.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict) or entry.get("severity") != "information":
            continue
        data = entry.get("data")
        if not isinstance(data, str) or not data.startswith(MARKER):
            continue
        try:
            report = json.loads(data[len(MARKER):])
        except ValueError as exc:
            raise AuditError("invalid JSON in Lean audit report") from exc
        name = report.get("theorem") if isinstance(report, dict) else None
        if not isinstance(name, str) or name not in wanted or name in reports:
            raise AuditError("unexpected or duplicate theorem in Lean audit report")
        if set(report) == {"theorem", "error"} and isinstance(report["error"], str):
            reports[name] = {"status": "error", "theorem": name, "error": report["error"]}
            continue
        deps = report.get("axioms")
        if (set(report) != {"theorem", "axioms"} or not isinstance(deps, list)
                or not all(isinstance(dep, str) for dep in deps)):
            raise AuditError("malformed Lean axiom report")
        rejected = sorted(set(deps) - STANDARD)
        reports[name] = {
            "status": "fail" if rejected else "pass",
            "theorem": name,
            "statement": "definitionally equal",
            "axioms": sorted(set(deps)),
            "rejected_axioms": rejected,
        }
    if reports.keys() != wanted:
        raise AuditError("missing Lean report for " + ", ".join(sorted(wanted - reports.keys())))
    return reports


def decode_report(output, target):
    """Return the dependencies of a single theorem for existing callers."""
    result = decode_reports(output, [target])[target]
    if "error" in result:
        raise AuditError(result["error"])
    return result["axioms"]


def audit_many(source: Path, goals: dict[str, Path], lean: str, timeout: int):
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    if not goals:
        raise ValueError("provide at least one theorem and goal")
    commands = []
    hashes = {}
    for target, path in goals.items():
        if not isinstance(target, str) or not NAME.fullmatch(target):
            raise ValueError("use a fully qualified Lean name with plain ASCII components")
        contract = path.read_bytes()
        expected = contract.decode("utf-8").strip()
        if not expected:
            raise ValueError(f"the expected proposition is empty for {target}")
        hashes[target] = hashlib.sha256(contract).hexdigest()
        literal = json.dumps(expected, ensure_ascii=False)
        commands.append(f'#scout_check "{target}" against {literal}\n')
    proof = source.read_bytes()
    inspector = INSPECTOR.read_text(encoding="utf-8")
    code = inspector + "\n" + "".join(commands)
    version = invoke(lean, ["--version"], timeout).strip()
    with TemporaryDirectory(prefix="lean-proof-scout-") as scratch:
        module = Path(scratch) / "ScoutInput.lean"
        module.write_bytes(proof)
        obj = module.with_suffix(".olean")
        invoke(lean, ["--json", "-R", scratch, "-o", str(obj), str(module)], timeout)
        if not obj.is_file():
            raise AuditError("Lean produced no module")
        paths = [scratch]
        if os.getenv("LEAN_PATH"):
            paths.append(os.environ["LEAN_PATH"])
        env = dict(os.environ, LEAN_PATH=os.pathsep.join(paths))
        output = invoke(lean, ["--json", "--stdin"], timeout, code=code, env=env)
    reports = decode_reports(output, goals)
    rows = [dict(reports[name], goal_sha256=hashes[name]) for name in goals]
    passed = sum(row["status"] == "pass" for row in rows)
    return {
        "status": "pass" if passed == len(rows) else "fail",
        "lean": version,
        "source_sha256": hashlib.sha256(proof).hexdigest(),
        "passed": passed,
        "failed": len(rows) - passed,
        "results": rows,
    }


def audit(source: Path, target: str, goal: Path, lean: str, timeout: int):
    """Keep the original single-theorem return format and exception behavior."""
    batch = audit_many(source, {target: goal}, lean, timeout)
    row = batch["results"][0]
    if "error" in row:
        raise AuditError(row["error"])
    return dict(row, lean=batch["lean"], source_sha256=batch["source_sha256"])
