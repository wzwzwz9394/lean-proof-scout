"""A local command line interface for Lean Proof Scout."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

from audit import audit, audit_many, AuditError
from delivery import trace
from logs import summarize
from lookup import lookup
from screen import draft, screen, timestamp


def unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError(f"duplicate JSON field {key!r}")
        fields[key] = value
    return fields


def load_goals(manifest):
    entries = json.loads(manifest.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
    if not isinstance(entries, dict) or not entries:
        raise ValueError("expected a nonempty JSON object mapping theorem names to goal files")
    if any(not isinstance(v, str) or not v.strip() for v in entries.values()):
        raise ValueError("each theorem needs a nonempty goal file path")
    return {name: manifest.parent / filename for name, filename in entries.items()}


def evidence_file(path):
    if path is None:
        return None
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
    if data is None:
        raise ValueError(f"empty evidence in {path}")
    return data


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    new = sub.add_parser("draft", help="list statement files lacking matching proofs")
    new.add_argument("root", type=Path, help="checkout containing statements/ and proofs/")
    new.add_argument("--limit", type=int)
    rank = sub.add_parser("screen", help="check an offline evidence snapshot")
    rank.add_argument("batch", help="normalized JSON snapshot or - for stdin")
    rank.add_argument("--at", help="replay as of a timestamp, e.g. 2026-01-01T12:05:00Z")
    rank.add_argument("--max-age", type=int, default=15, help="minutes, default 15")
    rank.add_argument("--json", action="store_true")
    search = sub.add_parser("search", help="find lines containing all terms in local Lean sources")
    search.add_argument("roots", nargs="+", type=Path, help="Lean files or source trees")
    search.add_argument("--term", action="append", required=True, help="literal text, repeatable")
    search.add_argument("--limit", type=int, default=10, help="matches shown per root, default 10")
    search.add_argument("--json", action="store_true")
    version = sub.add_parser("trace", help="compare proof bytes and saved submission records")
    version.add_argument("source", type=Path)
    version.add_argument("--path", required=True, help="expected proofs/<id>.lean path")
    version.add_argument("--receipt", type=Path, help="saved receipt JSON")
    version.add_argument("--pr-files", type=Path, help="GitHub PR files JSON array")
    version.add_argument("--main", type=Path, help="copy of the proof from upstream main")
    version.add_argument("--head", help="current PR commit SHA, paired with --run")
    version.add_argument("--run", type=Path, help="saved GitHub Actions run JSON")
    version.add_argument("--limit-kib", type=int, help="optional file size limit in KiB")
    version.add_argument("--json", action="store_true")
    check = sub.add_parser("audit", help="check a trusted Lean theorem against a separate goal")
    batch = sub.add_parser("audit-batch", help="check several theorems in one trusted Lean file")
    for cmd in (check, batch):
        cmd.add_argument("source", type=Path)
        cmd.add_argument("--lean", default="lean", help="path to the Lean executable")
        cmd.add_argument("--timeout", type=int, default=120, help="seconds per subprocess")
        cmd.add_argument("--json", action="store_true")
    check.add_argument("theorem", help="fully qualified exported theorem name")
    check.add_argument("--expect", type=Path, required=True, help="file with one Lean proposition")
    batch.add_argument("manifest", type=Path, help="JSON mapping theorem names to goal files")
    summary = sub.add_parser("summarize", help="read saved Lean axiom reports offline")
    summary.add_argument("source", type=Path, help="one log or a root with CASE/Lean.log files")
    summary.add_argument("--require", action="append", default=[], metavar="NAME",
                         help="check for this declaration in each log, repeat for more names")
    summary.add_argument("--expect-logs", type=int, metavar="N", help="expected number of cases")
    summary.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def emit(value):
    print(json.dumps(value, indent=2, ensure_ascii=False))


def print_trace(report):
    local = report["local"]
    print(f"{report['status'].upper()}  {report['path']} | {local['bytes']} bytes")
    print(f"SHA-256  {local['sha256']}\nGit blob {local['gitBlob']}")
    if "remaining_bytes" in report:
        print(f"Size margin: {report['remaining_bytes']:+d} bytes")
    if "receipt" in report:
        r = report["receipt"]
        print(f"Receipt #{r['seq']}  {r['state'] or 'unknown'}  {r['path']}  {r['gitBlob']}")
    if "pr_blob" in report:
        print("PR blob ", report["pr_blob"] or "absent")
    if "main" in report:
        print("Main blob", report["main"]["gitBlob"])
    if "run" in report:
        run = report["run"]
        label = "current" if run["current"] else "STALE"
        print(f"Workflow {label}  {run['head_sha']}  {run['status']}  {run['conclusion']}")
    for issue in report["issues"]:
        print("  Review:", issue)
    print("Offline comparison only. No verdict or credit inferred.")


def print_summary(report):
    print(f"{report['status'].upper()}  cases={report['cases']} | "
          f"declarations={report['declarations']} | auxiliary={report['auxiliary_cases']} | "
          f"flagged={report['flagged_cases']}")
    for issue in report["issues"]:
        print(f"  {issue}")
    for log in report["logs"]:
        print(f"  {log['label']}  declarations={len(log['declarations'])} | scope={log['scope']}")
        for issue in log["issues"]:
            print(f"    {issue}")
    print("Saved output only. No statement comparisons or official checks were run.")


def print_audit(result):
    label = f"{result['status'].upper()}  {result['theorem']}"
    if "error" in result:
        print(f"{label} | {result['error']}")
        return
    print(f"{label} | {result['statement']}")
    print("Axioms:", ", ".join(result["axioms"]) or "none")
    if result["rejected_axioms"]:
        print("Rejected:", ", ".join(result["rejected_axioms"]))


def main(argv=None):
    args = arguments(argv)
    try:
        if args.command == "draft":
            emit(draft(args.root, args.limit))
        elif args.command == "search":
            result = lookup(args.roots, args.term, args.limit)
            if args.json:
                emit(result)
            else:
                for source in result["sources"]:
                    print(f"{source['root']}  files={source['files']} hits={source['hits']} "
                          f"shown={len(source['matches'])}")
                    for row in source["matches"]:
                        print(f"  {row['path']}:{row['line']}  {row['text'][:240]}")
                print("Text matches only. Check the type, dependencies and axioms before reuse.")
        elif args.command == "trace":
            report = trace(args.source, args.path, receipt=evidence_file(args.receipt),
                           pr_files=evidence_file(args.pr_files), main=args.main, head=args.head,
                           run=evidence_file(args.run), limit_kib=args.limit_kib)
            if args.json:
                emit(report)
            else:
                print_trace(report)
            return 1 if report["issues"] else 0
        elif args.command == "summarize":
            report = summarize(args.source, args.require, args.expect_logs)
            if args.json:
                emit(report)
            else:
                print_summary(report)
            return 0 if report["status"] == "recorded" else 1
        elif args.command == "screen":
            text = (sys.stdin.read() if args.batch == "-"
                    else Path(args.batch).read_text(encoding="utf-8"))
            batch = json.loads(text, object_pairs_hook=unique_fields)
            now = timestamp(args.at) if args.at is not None else datetime.now(timezone.utc)
            result = screen(batch, now, args.max_age)
            if args.json:
                emit({"as_of": now.isoformat(), "checked_at": batch.get("checked_at"),
                      "results": result})
            else:
                print(f"As of {now.isoformat()} | offline snapshot | max age {args.max_age} min")
                for row in result:
                    details = row["conflicts"] or row["missing"] or list(row["notes"].values())
                    detail = " | ".join(details) or "no recorded conflict in supplied scope"
                    print(f"{row['status'].upper():<10} {row['id']:<20} {detail}")
        elif args.command in ("audit", "audit-batch"):
            if args.command == "audit":
                report = audit(args.source, args.theorem, args.expect, args.lean, args.timeout)
            else:
                goals = load_goals(args.manifest)
                report = audit_many(args.source, goals, args.lean, args.timeout)
            if args.json:
                emit(report)
            else:
                if args.command == "audit":
                    print_audit(report)
                else:
                    for row in report["results"]:
                        print_audit(row)
                    print(f"Batch  passed={report['passed']} failed={report['failed']}")
                print(report["lean"])
            return 0 if report["status"] == "pass" else 1
    except (AuditError, OSError, ValueError) as exc:
        if getattr(args, "json", False):
            emit({"status": "error", "error": str(exc)})
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 1 if isinstance(exc, AuditError) else 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
