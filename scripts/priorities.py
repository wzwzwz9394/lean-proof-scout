"""V9 screening for a complete proof in a single source file. No network or file I/O."""

from __future__ import annotations

KIB = 1024
BUDGET = 512 * KIB
WEIGHTS = {"route": 30, "size": 25, "lean": 20, "reduction": 15, "reuse": 10}


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _bytes(value, name):
    if value is not None and (type(value) is not int or value <= 0):
        raise ValueError(f"{name} must be a positive integer byte count")
    return value


def size_budget(data):
    """Prefer an actual artifact. Never treat a dependency tree or a plan as that file."""
    measured = _bytes(data.get("artifact_bytes"), "artifact_bytes")
    estimate = _bytes(data.get("estimated_bytes"), "estimated_bytes")
    direct = data.get("limits", {}).get("direct")
    limit = BUDGET if direct in (None, "none") else min(BUDGET, _bytes(direct, "direct"))
    size = measured if measured is not None else estimate
    basis = "measured" if measured else "estimated" if estimate else "unknown"
    plan = data.get("compression")
    if plan is None:
        plan = {}
    if not isinstance(plan, dict):
        raise ValueError("compression must be an object")
    target = _bytes(plan.get("target_bytes"), "compression.target_bytes")
    # A plausible smaller target permits a compression trial only. It never replaces size.
    trial = bool(size and target and target < size and target <= limit and _text(plan.get("evidence")))
    needs = []
    if size is None:
        band, points, action = "unknown", 0, "estimate_final_file"
        needs.append(action)
    elif size > limit:
        band, points, action = "red", 0, "compress_then_remeasure"
        if not trial:
            needs.append("document_feasible_compression")
    elif size > 450 * KIB:
        band, points, action = "orange", 10, "verify_margin"
        if not measured and not trial and not _text(data.get("margin_evidence")):
            needs.append(action)
    elif size > 350 * KIB:
        band, points, action = "yellow", 20, "track_size"
    else:
        band, points, action = "green", WEIGHTS["size"], "prioritize"
    if basis == "estimated" and not _text(data.get("estimate_evidence")):
        action = "document_estimate"
        needs.append(action)
        points = 0
    return dict(
        basis=basis, bytes=size, limit_bytes=limit,
        remaining_bytes=limit - size if size is not None else None,
        band=band, points=points, action=action, needs=needs,
        compression_trial=trial, measured_fit=measured <= limit if measured else None,
    )


def score_candidate(item, feasibility):
    """Return a five-part score and review needs. Eligibility is checked by the caller."""
    budget = size_budget(item.get("feasibility", {}))
    mode = feasibility["mode"]
    needs = list(budget["needs"]) if mode == "platform" else []
    if mode == "platform":
        # Only a documented size trial may proceed past a pure size veto.
        blockers = feasibility["channels"]["direct"]["blockers"]
        if any(reason != "oversize" for reason in blockers):
            needs.append("review_direct_route")
    parts = {}
    for name, maximum in WEIGHTS.items():
        if name == "size":
            parts[name] = budget["points"]
            continue
        field = item.get(name, {})
        if not isinstance(field, dict):
            raise ValueError(f"{name} must be an object")
        level = field.get("level", 0)
        if type(level) not in (int, float) or level not in (0, 0.5, 1):
            raise ValueError(f"{name}.level must be 0, 0.5 or 1")
        if level and not _text(field.get("evidence")):
            needs.append(name + "_evidence")
            level = 0
        parts[name] = maximum * level
    return dict(score=sum(parts.values()), parts=parts, budget=budget), needs


def order_key(row, status, mode):
    """Keep conflicts and missing evidence ahead of any ranking preference."""
    priority = row.get("feasibility", {}).get("priority", 1 if mode == "math" else 3)
    if mode == "math":
        return status, -priority, -(row["score"] - row["parts"]["size"]), row["id"]
    return status, -row["score"], -row["parts"]["route"], -priority, row["id"]
