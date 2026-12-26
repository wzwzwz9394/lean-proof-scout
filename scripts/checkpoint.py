"""Per-problem progress, bounded summaries and version-bound local evidence."""

from __future__ import annotations

import argparse
from collections import deque
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import uuid

PRIVATE = ".scout-context"
FIELDS = ("progress", "gap", "next", "math", "lean", "resources", "check", "delivery")
DIAGNOSTIC = re.compile(r"(?:^|:\s+)(?:error|fatal|warning)(?:\([^)]*\))?\s*:", re.I)


def note(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 1200:
        raise ValueError(
            "use a nonempty note up to 1200 characters, link longer details by location"
        )
    return " ".join(value.split())


def short(value, limit=200):
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def problem(text):
    text = text.strip().lower()
    if re.fullmatch(r"a\d{6}", text):
        text = "oeis-" + text
    if not re.fullmatch(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", text):
        raise ValueError("expected a single problem ID")
    return text


def digest(path):
    if not path.is_file():
        raise ValueError(f"missing input file {path}")
    result = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def bind(case, path):
    """All CLI input filenames are relative to the caller. Store paths relative to the case."""
    return {"path": os.path.relpath(path, case), "sha256": digest(path)}


def changed(case, entries):
    outdated = []
    for entry in entries:
        try:
            if digest(case / entry["path"]) == entry["sha256"]:
                continue
        except (OSError, ValueError):
            pass
        outdated.append(entry["path"])
    return outdated


def diagnostics(path, limit=3):
    """Keep the first distinct errors, then warnings. Never treat a quiet log as success."""
    if not 1 <= limit <= 12:
        raise ValueError("diagnostic limit must be 1..12")
    tail = deque(maxlen=limit)
    errors, warnings = [], []
    placeholder = False
    counts = {"error": 0, "warning": 0}
    with path.open(encoding="utf-8", errors="replace") as lines:
        for raw in lines:
            line = raw.strip()
            if not line:
                continue
            tail.append(short(line, 280))
            item = None
            if line.startswith("{"):
                try:
                    item = json.loads(line)
                except ValueError:
                    pass
            if isinstance(item, dict) and "severity" in item:
                severity = item["severity"]
                if severity not in ("error", "warning"):
                    continue
                pos = item.get("pos")
                pos = pos if isinstance(pos, dict) else {}
                filename = Path(str(item.get("fileName", ""))).name
                line = f"{filename}:{pos.get('line', '?')}:{pos.get('column', '?')} {severity} {item.get('data', '')}"
            else:
                match = DIAGNOSTIC.search(line)
                if not match:
                    continue
                severity = "warning" if "warning" in match[0].lower() else "error"
            if severity == "warning" and re.search(r"declaration uses\s+['`]?sorry\b", line, re.I):
                placeholder = True
            counts[severity] += 1
            group = errors if severity == "error" else warnings
            snippet = short(line, 280)
            if len(group) < limit and snippet not in group:
                group.append(snippet)
    return {
        "counts": counts,
        "placeholder_warning": placeholder,
        "excerpts": (errors + warnings)[:limit],
        "tail_if_unclassified": [] if errors or warnings else list(tail),
    }


def journal(case, slug):
    folder = case / PRIVATE
    if not folder.is_dir() or folder.is_symlink():
        raise ValueError("no local checkpoint for this case")
    events = []
    for file in sorted(folder.glob("r*.json")):
        if file.is_symlink() or file.name != f"r{len(events) + 1:08d}.json":
            raise ValueError("invalid checkpoint sequence")
        row = json.loads(file.read_text(encoding="utf-8"))
        if (
            not isinstance(row, dict)
            or row.get("id") != slug
            or row.get("rev") != len(events) + 1
            or row.get("schema") != 1
        ):
            raise ValueError("wrong problem, revision or checkpoint format")
        events.append(row)
    if not events or "statement" not in events[0]:
        raise ValueError("missing initial checkpoint")
    return events


def inputs(events):
    return [events[0]["statement"], *events[0]["pins"]]


def summary(events, since=0):
    """Project the most recent value per field and a bounded number of additions."""
    if not 0 <= since <= len(events):
        raise ValueError("revision outside this case")
    result = {}
    for event in events[since:]:
        for field in (*FIELDS, "attempt", "compiled", "audit"):
            if field in event:
                result[field] = event[field]
    keys = [e["cache"]["key"] for e in events[since:] if "cache" in e]
    if keys:
        result["recent_keys"] = list(dict.fromkeys(reversed(keys)))[:5]
    for key in ("proved", "failed", "lemma"):
        rows = [e[key] for e in events[since:] if key in e]
        if rows:
            result[key] = rows[-3:]
            if len(rows) > 3:
                result[key + "_earlier"] = len(rows) - 3
    return result


def label(ref):
    return f"{ref['path']} ({ref['sha256']})"


def render(events):
    first = events[0]
    info = summary(events)
    lines = [
        f"# {first['id']}",
        "",
        f"Revision {len(events)} · {events[-1]['time']}",
        "",
        "Generated local snapshot. Run show to check input versions before resuming.",
        "",
        "## Target",
        "",
        first["target"],
        "",
        "Statement · " + label(first["statement"]),
        "Owner · " + first.get("owner", "unassigned"),
    ]
    for pin in first["pins"]:
        lines.append("Pinned input · " + label(pin))
    lines += ["", "## Current work", ""]
    for key in FIELDS:
        if key in info:
            lines.append(f"- {key.capitalize()} · {info[key]}")
    for key, title in (
        ("proved", "Mathematical results"),
        ("lemma", "Lemma locations"),
        ("failed", "Failed routes"),
    ):
        if key not in info:
            continue
        lines += ["", "## " + title, ""]
        for item in info[key]:
            if key == "failed":
                item = f"{item['route']} — {item['reason']}. Retry if {item['retry_if']}"
            lines.append("- " + item)
        if key + "_earlier" in info:
            lines.append(f"- {info[key + '_earlier']} older entries in the local history")
    for key, title in (
        ("attempt", "Latest Lean run"),
        ("compiled", "Last successful compilation"),
        ("audit", "Latest recorded check"),
    ):
        if key not in info:
            continue
        rec = info[key]
        lines += ["", "## " + title, "", "- Source · " + label(rec["source"])]
        lines += [f"- {k} · {v}" for k, v in rec.items() if k != "source"]
    if "recent_keys" in info:
        lines += ["", "## Recent lookup keys", "", *["- " + key for key in info["recent_keys"]]]
    return "\n".join(lines) + "\n"


def write_text(path, text, *, replace=False, binary=False):
    """Publish only complete files. Never replace an existing journal entry."""
    mode = {"mode": "wb"} if binary else {"mode": "w", "encoding": "utf-8"}
    with tempfile.NamedTemporaryFile(**mode, dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
        try:
            tmp.write(text)
            tmp.flush()
            os.fsync(tmp.fileno())
        except BaseException:
            temp.unlink()
            raise
    try:
        if replace:
            os.replace(temp, path)
        else:
            os.link(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def current(case, slug):
    events = journal(case, slug)
    stale = changed(case, inputs(events))
    if stale:
        raise ValueError("statement or pinned input changed, review and initialize a fresh case")
    return events


def commit(case, slug, before, patch):
    folder = case / PRIVATE
    state = case / "STATE.md"
    lock = folder / "writing"
    lock.mkdir()
    try:
        if before:
            if current(case, slug) != before:
                raise ValueError("checkpoint advanced, reread before saving")
            if state.is_symlink() or (
                state.exists() and state.read_bytes() != render(before).encode()
            ):
                raise ValueError(
                    "STATE.md has local edits, preserve them outside the generated file"
                )
        elif os.path.lexists(state):
            raise ValueError("STATE.md already exists")
        revision = len(before) + 1
        event = dict(
            patch,
            schema=1,
            id=slug,
            rev=revision,
            time=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )
        text = render([*before, event])
        write_text(folder / f"r{revision:08d}.json", json.dumps(event, ensure_ascii=False) + "\n")
        write_text(state, text, replace=bool(before))
        return {"id": slug, "rev": revision, "updated": list(patch)}
    finally:
        lock.rmdir()


def show(case, slug, since=None, history=None):
    events = journal(case, slug)
    stale = changed(case, inputs(events))
    fields = summary(events)
    result = {"id": slug, "rev": len(events)}
    if history:
        if since is not None:
            raise ValueError("choose a history field or an incremental report")
        result["history"] = [{"rev": e["rev"], history: e[history]} for e in events if history in e]
    elif since is None:
        result.update({k: events[0][k] for k in ("target", "statement", "pins", "owner")})
        result["work"] = fields
    else:
        changes = summary(events, since)
        delta = {k: short(changes[k]) for k in FIELDS if k in changes}
        for k in ("proved", "lemma", "failed"):
            if k in changes:
                latest = changes[k][-1]
                delta[k] = short(latest["route"] if k == "failed" else latest)
        for k in ("attempt", "audit"):
            if k in changes:
                delta[k] = changes[k]["status"]
        if "attempt" in changes and changes["attempt"]["warnings"]:
            delta["warnings"] = changes["attempt"]["warnings"]
        if "audit" in changes:
            delta["scope"] = changes["audit"]["scope"]
        result.update(since=since, changes=delta)
    for k in ("compiled", "audit"):
        if k in fields and changed(case, [fields[k]["source"]]):
            result.setdefault("historical_only", []).append(k)
    if "compiled" in fields and changed(
        case,
        [
            {
                "path": fields["compiled"]["snapshot"],
                "sha256": fields["compiled"]["source"]["sha256"],
            }
        ],
    ):
        result["snapshot_error"] = "missing or changed successful source copy"
    if stale:
        result["stale_inputs"] = stale
        result["historical_only"] = ["all"]
    state = case / "STATE.md"
    if state.is_symlink() or not state.is_file() or state.read_bytes() != render(events).encode():
        result["snapshot_warning"] = "STATE.md missing or edited, showing the journal"
    return result


def remember(case, slug, events, args):
    record = {
        "key": note(args.key),
        "revision": note(args.revision),
        "finding": note(args.finding),
        "files": [bind(case, p) for p in args.file],
    }
    return commit(case, slug, events, {"cache": record})


def recall(case, slug, events, args):
    key = note(args.key)
    for event in reversed(events):
        record = event.get("cache")
        if not record or record["key"] != key:
            continue
        if record["revision"] != note(args.revision) or changed(case, record["files"]):
            return {"id": slug, "key": key, "status": "stale"}
        return {"id": slug, "status": "hit", **record}
    return {"id": slug, "key": key, "status": "miss"}


def save(case, slug, events, args):
    if args.expect is not None and args.expect != len(events):
        raise ValueError("checkpoint advanced, reread before saving")
    updates = {}
    for key in (*FIELDS, "proved", "lemma"):
        value = getattr(args, key)
        if value is not None:
            updates[key] = note(value)
    if any(v is not None for v in (args.failed, args.reason, args.retry_if)):
        updates["failed"] = {
            "route": note(args.failed),
            "reason": note(args.reason),
            "retry_if": note(args.retry_if),
        }
    if not updates:
        raise ValueError("supply at least one changed field")
    previous = summary(events)
    updates = {
        key: value
        for key, value in updates.items()
        if key not in FIELDS or previous.get(key) != value
    }
    if not updates:
        return {"id": slug, "rev": len(events), "updated": []}
    return commit(case, slug, events, updates)


def compile_file(case, slug, events, args):
    src = bind(case, args.file)
    version = subprocess.check_output([args.lean, "--version"], text=True, timeout=30).strip()
    log = case / PRIVATE / (uuid.uuid4().hex + ".log")
    with log.open("xb") as out:
        try:
            proc = subprocess.run(
                [args.lean, "-j1", "--json", str(args.file)],
                stdout=out,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                timeout=args.timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            proc = None
    if changed(case, [src]):
        raise ValueError(f"source changed during compilation, review {log}")
    report = diagnostics(log)
    status = "timeout" if proc is None else "failed"
    if proc is not None and proc.returncode == 0 and not report["counts"]["error"]:
        status = "placeholder" if report["placeholder_warning"] else "compiled"
    attempt = {
        "status": status,
        "source": src,
        "version": short(version),
        "log": os.path.relpath(log, case),
        "warnings": report["counts"]["warning"],
    }
    patch = {"attempt": attempt}
    if status == "compiled":
        snapshot = case / PRIVATE / (src["sha256"] + ".lean.txt")
        if not os.path.lexists(snapshot):
            raw = args.file.read_bytes()
            if hashlib.sha256(raw).hexdigest() != src["sha256"]:
                raise ValueError("source changed before checkpoint")
            write_text(snapshot, raw, binary=True)
        if snapshot.is_symlink() or digest(snapshot) != src["sha256"]:
            raise ValueError("bad local source snapshot")
        patch["compiled"] = dict(attempt, snapshot=os.path.relpath(snapshot, case))
        if args.lemma:
            patch["lemma"] = note(args.lemma)
    result = commit(case, slug, events, patch)
    result.update(status=status, log=attempt["log"], diagnostics=report)
    return result, (0 if status == "compiled" else 1)


def prepare_check(case, slug, source, goal):
    """Bind a supplied independent goal to the active case before starting a check."""
    case = Path(case).resolve()
    slug = problem(slug)
    events = current(case, slug)
    if digest(goal) != events[0]["statement"]["sha256"]:
        raise ValueError("expected goal differs from the checkpoint statement")
    return case, slug, events, bind(case, source)


def record_check(prepared, source_hash, goal_hash, status, scope, **details):
    case, slug, events, source = prepared
    if (
        source["sha256"] != source_hash
        or events[0]["statement"]["sha256"] != goal_hash
        or changed(case, [source])
    ):
        raise ValueError("checked bytes differ from the checkpoint, inspect the original result")
    audit = dict(status=status, scope=scope, source=source, **details)
    return commit(case, slug, events, {"audit": audit})


def board(path):
    """Read each requested case once, leaving acknowledgement to the caller."""
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise ValueError("expected an array of case, id and since records")
    seen = set()
    updates = []
    for row in rows:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("id"), str)
            or not isinstance(row.get("case"), str)
            or not row["case"].strip()
            or type(row.get("since")) is not int
            or row["since"] < 0
        ):
            raise ValueError("each board row needs a case, id and nonnegative since revision")
        slug = problem(row["id"])
        if slug in seen:
            raise ValueError("duplicate problem in board: " + slug)
        seen.add(slug)
        try:
            result = show((path.parent / row["case"]).resolve(), slug, row["since"])
        except (OSError, ValueError):
            updates.append({"id": slug, "status": "review_case_or_cursor"})
            continue
        if result.get("stale_inputs"):
            result["stale_inputs"] = len(result["stale_inputs"])
        if result["rev"] != row["since"] or result.keys() - {"id", "since", "rev", "changes"}:
            updates.append(result)
    return {"checked": len(rows), "updates": updates}


def configure(parser):
    actions = parser.add_subparsers(dest="action", required=True)
    init = actions.add_parser("init", help="start one isolated problem directory")
    init.add_argument("--statement", required=True, type=Path, help="exact independent target file")
    init.add_argument("--target", required=True, help="short statement or target description")
    init.add_argument("--owner", default="unassigned", help="local owner label")
    init.add_argument(
        "--pin", type=Path, action="append", default=[], help="version input, repeatable"
    )
    init.add_argument("--next", required=True, help="next concrete step")
    save_cmd = actions.add_parser("save", help="record a milestone or a failed route")
    for field in (*FIELDS, "proved", "lemma", "failed", "reason", "retry-if"):
        save_cmd.add_argument("--" + field)
    save_cmd.add_argument("--expect", type=int, help="require this revision before saving")
    show_cmd = actions.add_parser("show", help="resume one case or read only recent changes")
    show_cmd.add_argument("--since", type=int, help="last revision already reported")
    show_cmd.add_argument(
        "--history", choices=(*FIELDS, "proved", "lemma", "failed", "audit", "attempt")
    )
    remember_cmd = actions.add_parser(
        "remember", help="index a reviewed result against its sources"
    )
    remember_cmd.add_argument("--file", type=Path, action="append", required=True)
    remember_cmd.add_argument(
        "--finding", required=True, help="result, hypotheses and remaining gap"
    )
    recall_cmd = actions.add_parser(
        "recall", help="recheck a local result against the current revision"
    )
    compile_cmd = actions.add_parser("compile", help="run trusted Lean and checkpoint the result")
    compile_cmd.add_argument("--file", type=Path, required=True)
    compile_cmd.add_argument("--lean", default="lean")
    compile_cmd.add_argument("--timeout", type=int, help="optional timeout in seconds")
    compile_cmd.add_argument(
        "--lemma", help="short milestone and declaration location if compilation succeeds"
    )
    for cmd in (init, save_cmd, show_cmd, remember_cmd, recall_cmd, compile_cmd):
        cmd.add_argument("case", type=Path, help="private directory with one generated STATE.md")
        cmd.add_argument("id", type=problem)
    for cmd in (remember_cmd, recall_cmd):
        cmd.add_argument("key", type=note)
        cmd.add_argument(
            "--revision", required=True, type=note, help="source revision or immutable version"
        )
    board_cmd = actions.add_parser("board", help="show only changed cases and review warnings")
    board_cmd.add_argument("manifest", type=Path)
    errors = actions.add_parser("errors", help="show bounded diagnostics from a saved Lean log")
    errors.add_argument("log", type=Path)
    errors.add_argument("--limit", type=int, default=3)


def run(args):
    if args.action == "board":
        return board(args.manifest), 0
    if args.action == "errors":
        return diagnostics(args.log, args.limit), 0
    case, slug = args.case.resolve(), args.id
    if args.action == "init":
        first = {
            "target": note(args.target),
            "statement": bind(case, args.statement),
            "pins": [bind(case, p) for p in args.pin],
            "owner": note(args.owner),
            "next": note(args.next),
        }
        if os.path.lexists(case / "STATE.md") or os.path.lexists(case / PRIVATE):
            raise ValueError("choose a fresh case, existing state is preserved")
        case.mkdir(mode=0o700, parents=True, exist_ok=True)
        (case / PRIVATE).mkdir(mode=0o700)
        return commit(case, slug, [], first), 0
    if args.action == "show":
        report = show(case, slug, args.since, args.history)
        return report, 1 if "stale_inputs" in report else 0
    events = current(case, slug)
    if args.action == "save":
        return save(case, slug, events, args), 0
    if args.action == "remember":
        return remember(case, slug, events, args), 0
    if args.action == "recall":
        report = recall(case, slug, events, args)
        return report, 0 if report["status"] == "hit" else 1
    if args.action == "compile":
        if args.timeout is not None and args.timeout <= 0:
            raise ValueError("use a positive timeout")
        if args.file.suffix != ".lean":
            raise ValueError("supply a trusted Lean source")
        return compile_file(case, slug, events, args)
    raise ValueError("unknown action")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    configure(parser)
    args = parser.parse_args(argv)
    try:
        result, code = run(args)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        result, code = {"status": "error", "error": str(exc)}, 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
