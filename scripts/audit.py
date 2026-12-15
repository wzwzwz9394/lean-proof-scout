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


def decode_report(output, target):
    reports = []
    for line in output.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict) or entry.get("severity") != "information":
            continue
        data = entry.get("data")
        if isinstance(data, str) and data.startswith(MARKER):
            reports.append(json.loads(data[len(MARKER):]))
    if len(reports) != 1 or not isinstance(reports[0], dict):
        raise AuditError("expected exactly one Lean audit report")
    report = reports[0]
    deps = report.get("axioms")
    if (report.get("theorem") != target or not isinstance(deps, list)
            or not all(isinstance(dep, str) for dep in deps)):
        raise AuditError("Lean returned a malformed or mismatched report")
    return sorted(set(deps))


def audit(source: Path, target: str, goal: Path, lean: str, timeout: int):
    if not NAME.fullmatch(target):
        raise ValueError("use a fully qualified Lean name with plain ASCII components")
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    proof = source.read_bytes()
    contract = goal.read_bytes()
    expected = contract.decode("utf-8").strip()
    if not expected:
        raise ValueError("the expected proposition is empty")
    inspector = INSPECTOR.read_text(encoding="utf-8")
    command = f'\n#scout_check "{target}" against (\n{expected}\n)\n'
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
        output = invoke(lean, ["--json", "--stdin"], timeout, code=inspector + command, env=env)
    axioms = decode_report(output, target)
    rejected = sorted(set(axioms) - STANDARD)
    return {
        "status": "fail" if rejected else "pass",
        "theorem": target,
        "statement": "definitionally equal",
        "axioms": axioms,
        "rejected_axioms": rejected,
        "lean": version,
        "source_sha256": hashlib.sha256(proof).hexdigest(),
        "goal_sha256": hashlib.sha256(contract).hexdigest(),
    }
