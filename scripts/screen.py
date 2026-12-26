"""Screen normalized, local snapshots. Positive conflicts override missing evidence."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re

from feasibility import assess_route


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("expected an ISO date and time with UTC offset")
    iso = value[:-1] + "+00:00" if value.endswith("Z") else value
    parsed = datetime.fromisoformat(iso)
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include a UTC offset")
    return parsed.astimezone(timezone.utc)


def canonical(raw):
    if not isinstance(raw, str):
        raise ValueError("each candidate needs a string id")
    slug = raw.strip().lower()
    if re.fullmatch(r"a[0-9]{6}", slug):
        slug = "oeis-" + slug
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise ValueError(f"invalid problem slug {raw!r}")
    return slug


def rows(obj, key):
    items = obj.get(key, [])
    if not isinstance(items, list):
        raise ValueError(f"{key} must be an array")
    return items


def record(obj):
    if not isinstance(obj, dict):
        raise ValueError("expected a JSON object")
    return obj


def positive(n):
    if type(n) is not int or n < 1:
        raise ValueError("expected a positive integer identifier")
    return n


def add(index, path, reason):
    if (not isinstance(path, str) or path != path.strip() or "\\" in path
            or any(seg in ("", ".", "..") for seg in path.split("/"))):
        raise ValueError("use a repository-relative file path without dot segments")
    index[path].add(reason)


def evidence(batch):
    coverage = record(batch.get("coverage", {}))
    hits = defaultdict(set)
    missing = []
    for key in ("main", "pulls"):
        if coverage.get(key) is not True or key not in batch:
            missing.append(f"{key} coverage unconfirmed")
    for path in rows(batch, "main"):
        add(hits, path, "on main")
    for pr in rows(batch, "pulls"):
        number = positive(record(pr).get("number"))
        files = rows(pr, "files")
        if not files:
            missing.append(f"PR #{number} lacks file paths")
        for path in files:
            add(hits, path, f"PR #{number}")

    seen = {}
    for receipt in rows(batch, "receipts"):
        number = positive(record(receipt).get("id"))
        path = receipt.get("path")
        if number in seen and seen[number] != path:
            raise ValueError(f"conflicting paths for receipt #{number}")
        seen[number] = path
        add(hits, path, f"receipt #{number}")
    span = coverage.get("receipts")
    if span is None:
        missing.append("receipt range unconfirmed")
    else:
        if not isinstance(span, list) or len(span) != 2:
            raise ValueError("coverage.receipts needs [first, last]")
        first, last = map(positive, span)
        if first > last or any(n < first or n > last for n in seen):
            raise ValueError("inconsistent receipt range")
        gaps = last - first + 1 - len(seen)
        if gaps:
            missing.append(f"{gaps} missing receipt(s) in {first}..{last}")
    return hits, missing


def screen(batch, now, max_age, mode="platform"):
    if mode not in ("platform", "math"):
        raise ValueError("choose platform or math")
    default_priority = assess_route({}, mode)["priority"]
    hits, shared = evidence(record(batch))
    if max_age < 1:
        raise ValueError("--max-age must be positive")
    if batch.get("checked_at") is None:
        shared.append("missing check time")
    else:
        age = now - timestamp(batch["checked_at"])
        if age < timedelta(0):
            shared.append("check time is in the future")
        elif age.total_seconds() > max_age * 60:
            shared.append("stale snapshot")

    results = []
    seen = set()
    for item in rows(batch, "candidates"):
        slug = canonical(record(item).get("id"))
        if slug in seen:
            raise ValueError(f"duplicate candidate {slug}")
        seen.add(slug)
        path = f"proofs/{slug}.lean"
        conflicts = sorted(hits.get(path, ()))
        missing = shared.copy()
        for key, expected in (
            ("open", True), ("formal", True), ("active", False), ("literature_clear", True)
        ):
            value = item.get(key)
            if value is None:
                missing.append(f"{key} unknown")
            elif type(value) is not bool:
                raise ValueError(f"{slug}.{key} must be true, false or null")
            elif value != expected:
                conflicts.append(f"{key}={str(value).lower()}")
        difficulty = item.get("difficulty")
        if difficulty is not None and (type(difficulty) is not int or not 0 <= difficulty <= 100):
            raise ValueError(f"{slug}.difficulty must be an integer in 0..100")
        notes = {}
        for key in ("bridge", "lean_probe"):
            value = item.get(key, "")
            if not isinstance(value, str):
                raise ValueError(f"{slug}.{key} must be text")
            if value.strip():
                notes[key] = value.strip()
        route = None
        if "feasibility" in item:
            route = assess_route(item["feasibility"], mode)
            if mode == "platform" and not route["priority"]:
                missing.append("both delivery channels blocked, review the route")
        status = "skip" if conflicts else "hold" if missing else "shortlist"
        results.append({
            "id": slug, "status": status, "proof": path, "difficulty": difficulty,
            "conflicts": conflicts, "missing": missing, "notes": notes,
        })
        if route is not None:
            results[-1]["feasibility"] = route
    if "candidates" not in batch:
        raise ValueError("missing candidates array")

    def order(result):
        level = ("shortlist", "hold", "skip").index(result["status"])
        difficulty = result["difficulty"]
        score = difficulty if difficulty is not None else 101
        priority = result.get("feasibility", {}).get("priority", default_priority)
        return level, -priority, -len(result["notes"]), score, result["id"]

    return sorted(results, key=order)


def draft(root: Path, limit=None):
    """Produce a partially filled snapshot from a trusted local checkout."""
    if limit is not None and limit < 1:
        raise ValueError("--limit must be positive")
    statements, proofs = root / "statements", root / "proofs"
    if not statements.is_dir() or not proofs.is_dir():
        raise ValueError("checkout needs both statements/ and proofs/")
    candidates = []
    for path in sorted(statements.glob("*.lean")):
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", path.stem) or not path.is_file():
            continue
        if (proofs / path.name).exists() or canonical(path.stem) != path.stem:
            continue
        candidates.append({
            "id": path.stem, "open": None, "formal": None, "active": None,
            "literature_clear": None, "bridge": "", "lean_probe": "",
        })
        if limit is not None and len(candidates) >= limit:
            break
    return {
        "checked_at": None,
        "coverage": {"main": False, "pulls": False, "receipts": None},
        "main": [], "pulls": [], "receipts": [], "candidates": candidates,
    }
