"""Separate evidence for mathematical closure, Lean closure, and two delivery channels."""

from __future__ import annotations


def nonempty(x):
    return isinstance(x, str) and bool(x.strip())


def assess_route(data, mode):
    if not isinstance(data, dict):
        raise ValueError("feasibility must be an object")
    math = data.get("math", "unknown")
    lean = data.get("lean", "unknown")
    if math not in ("unknown", "idea", "conditional", "full") or lean not in (
        "unknown",
        "partial",
        "independent_full",
        "locked_full",
    ):
        raise ValueError("unknown math or Lean status")
    if (
        math != "unknown" or lean != "unknown" or data.get("tested_locked") is not None
    ) and not nonempty(data.get("evidence")):
        raise ValueError("supply feasibility.evidence for reported progress")
    if lean in ("independent_full", "locked_full") and math != "full":
        raise ValueError("a full Lean proof requires math=full")
    probe = data.get("probe", {})
    limits = data.get("limits", {})
    if not isinstance(probe, dict) or not isinstance(limits, dict):
        raise ValueError("invalid probe or limits")
    mismatch = probe.get("mismatch", [])
    if not isinstance(mismatch, list) or any(x not in ("lean", "mathlib") for x in mismatch):
        raise ValueError("invalid version comparison")
    size = data.get("artifact_bytes")
    if size is not None and (type(size) is not int or size <= 0):
        raise ValueError("invalid artifact_bytes")
    for field in ("tested_locked", "imports_allowed"):
        if data.get(field) is not None and type(data[field]) is not bool:
            raise ValueError("expected boolean " + field)
    if any(key not in ("direct", "pr") for key in limits):
        raise ValueError("expected direct or pr in feasibility.limits")
    if lean == "locked_full" and data.get("tested_locked") is False:
        raise ValueError("conflicting locked build evidence")
    rules = nonempty(data.get("rules"))
    tested = (data.get("tested_locked") is True or lean == "locked_full") and nonempty(
        data.get("evidence")
    )
    issues = []
    unknown = []
    if data.get("tested_locked") is False:
        issues.append("locked_probe_failed")
    elif not tested:
        unknown.append("port_or_test_locked" if mismatch else "test_locked")
    if not rules:
        unknown.append("check_current_rules")
    if data.get("imports_allowed") is False:
        issues.append("forbidden_import")
    elif data.get("imports_allowed") is not True:
        unknown.append("check_imports")
    channels = {}
    for name in ("direct", "pr"):
        cap = limits.get(name)
        if cap not in (None, "none") and (type(cap) is not int or cap <= 0):
            raise ValueError('channel cap must be positive bytes, "none" or missing')
        stops = issues.copy()
        missing = unknown.copy()
        if cap is None:
            missing.append("check_limit")
        elif type(cap) is int and size is not None and size > cap:
            stops.append("oversize")
        if size is None:
            missing.append("measure_bytes")
        if lean != "locked_full":
            missing.append("complete_locked_proof")
        channels[name] = dict(
            status="blocked" if stops else "unknown" if missing else "preflight_only",
            blockers=stops,
            needs=missing,
        )
    possible = sum(c["status"] != "blocked" for c in channels.values())
    # Keep route priority separate from the original eligibility checks.
    if mode == "platform":
        if not possible:
            priority = 0
        elif possible == 1:
            priority = 1
        elif all(c["status"] == "preflight_only" for c in channels.values()):
            priority = 5
        elif tested and rules and data.get("imports_allowed") is True:
            priority = 4
        elif mismatch and not tested:
            priority = 2
        else:
            priority = 3
    elif mode == "math":
        priority = {"unknown": 1, "idea": 2, "conditional": 3, "full": 4}[math]
    else:
        raise ValueError("invalid mode")
    cost = {
        k: probe[k]
        for k in (
            "modules",
            "source_bytes",
            "trace",
            "external_count",
            "mismatch",
            "unknown",
            "serial_seconds_if_representative",
            "next_steps",
        )
        if k in probe
    }
    return dict(
        math=math,
        lean=lean,
        channels=channels,
        artifact_bytes=size,
        cost=cost,
        priority=priority,
        mode=mode,
        official_check_required=True,
    )
