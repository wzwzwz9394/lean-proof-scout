"""A local command line interface for Lean Proof Scout."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

import checkpoint
from audit import audit, audit_many, AuditError
from delivery import trace
from deps import analyze
from logs import summarize
from lookup import lookup
from schedule import priority, schedule
from screen import draft, screen, timestamp
from throughput import summarize_batch

VERSION = "9.0.0"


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
    parser.add_argument("--version", action="version", version=f"Lean Proof Scout {VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)
    checkpoint.configure(sub.add_parser("context", help="save one problem and report changes offline"))
    new = sub.add_parser("draft", help="list statement files lacking matching proofs")
    new.add_argument("root", type=Path, help="checkout containing statements/ and proofs/")
    new.add_argument("--limit", type=int)
    rank = sub.add_parser("screen", help="check an offline evidence snapshot")
    rank.add_argument("batch", help="normalized JSON snapshot or - for stdin")
    rank.add_argument("--at", help="replay as of a timestamp, e.g. 2026-01-01T12:05:00Z")
    rank.add_argument("--max-age", type=int, default=15, help="minutes, default 15")
    rank.add_argument("--mode", choices=("platform", "math"), default="platform",
                      help="rank complete proofs within 512 KiB or prioritize mathematical progress")
    rank.add_argument("--json", action="store_true")
    stats = sub.add_parser("throughput", help="count deliverable problems per million recorded tokens")
    stats.add_argument("batch", type=Path, help="saved checker results and optional total token count")
    stats.add_argument("--json", action="store_true")
    search = sub.add_parser("search", help="find lines containing all terms in local Lean sources")
    search.add_argument("roots", nargs="+", type=Path, help="Lean files or source trees")
    search.add_argument("--term", action="append", required=True, help="literal text, repeatable")
    search.add_argument("--limit", type=int, default=10, help="matches shown per root, default 10")
    search.add_argument("--json", action="store_true")
    deps = sub.add_parser("deps", help="estimate import scope and compare pinned versions")
    build = sub.add_parser("build", help="plan a memory-aware build, or run it with --run")
    for cmd in (deps, build):
        cmd.add_argument("entry", help="Lean module name, e.g. Postage")
        cmd.add_argument("--root", type=Path, action="append", default=[], required=cmd is build,
                         help="source root, repeat for additional local trees")
        cmd.add_argument("--json", action="store_true")
    deps.add_argument("--project", type=Path, help="source project containing lean-toolchain")
    deps.add_argument("--target", type=Path, help="destination project with pinned dependencies")
    deps.add_argument("--graph", type=Path, help="saved module table in place of --root")
    deps.add_argument("--trace", type=Path, help="trusted Reachable.lean output (.tsv or .tsv.gz)")
    deps.add_argument("--decl", help="exact root declaration from the supplied trace")
    deps.add_argument("--slice", type=Path, help="write reachable local declarations to a new TSV")
    deps.add_argument("--plan", type=Path, help="write the dependency order to a new JSON file")
    deps.add_argument("--sample", nargs=2, metavar=("MODULES", "SERIAL_SECONDS"),
                      help="extrapolate from a representative timed sample")
    build.add_argument("--peak-gib", type=float, required=True, help="measured peak per job")
    build.add_argument("--reserve-gib", type=float, default=3, help="system reserve, default 3")
    build.add_argument("--jobs", type=int, default=2, help="maximum concurrency, default 2")
    build.add_argument("--run", action="store_true", help="compile reviewed, trusted sources")
    build.add_argument("--lean", default="lean", help="Lean executable for --run")
    build.add_argument("--cache", type=Path, help="fresh or Scout-managed build directory")
    build.add_argument("--lib", action="append", default=[], type=Path,
                       help="trusted external Lean library root, repeat as needed")
    build.add_argument("--external-key", help="revision of the external libraries and settings")
    build.add_argument("--lane", type=Path, help="shared directory for priority audits")
    version = sub.add_parser("trace", help="compare proof bytes and saved submission records")
    version.add_argument("source", type=Path)
    version.add_argument("--path", required=True, help="expected proofs/<id>.lean path")
    version.add_argument("--receipt", type=Path, help="saved receipt JSON")
    version.add_argument("--pr-files", type=Path, help="GitHub PR files JSON array")
    version.add_argument("--main", type=Path, help="copy of the proof from upstream main")
    version.add_argument("--head", help="current PR commit SHA, paired with --run")
    version.add_argument("--run", type=Path, help="saved GitHub Actions run JSON")
    version.add_argument("--job-log", type=Path, help="saved checker log for --head and --run")
    version.add_argument("--limit-kib", type=int, help="optional file size limit in KiB")
    version.add_argument("--json", action="store_true")
    check = sub.add_parser("audit", help="check a trusted Lean theorem against a separate goal")
    batch = sub.add_parser("audit-batch", help="check several theorems in one trusted Lean file")
    for cmd in (check, batch):
        cmd.add_argument("source", type=Path)
        cmd.add_argument("--lean", default="lean", help="path to the Lean executable")
        cmd.add_argument("--timeout", type=int, default=120, help="seconds per subprocess")
        cmd.add_argument("--lane", type=Path, help="wait for cooperating builds to pause")
        cmd.add_argument("--json", action="store_true")
    check.add_argument("--checkpoint", nargs=2, metavar=("DIR", "ID"),
                       help="save this local theorem check in its matching private case")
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
        if args.command == "context":
            result, code = checkpoint.run(args)
            emit(result)
            return code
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
        elif args.command == "deps":
            result = analyze(args)
            if args.json:
                emit(result)
            else:
                print(f"{result['entry']}  modules={result['modules']} | "
                      f"source bytes={result['source_bytes']} | external={result['external_count']}")
                for field in ("mismatch", "unknown"):
                    if result[field]:
                        print(f"{field}: {', '.join(result[field])}")
                if "trace" in result:
                    t = result["trace"]
                    print(f"{t['decl']}  local declarations={t['project_declarations']} | "
                          f"local modules={t['project_modules']}")
                if "serial_seconds_if_representative" in result:
                    print("Sample-based serial seconds:", result["serial_seconds_if_representative"])
                print("Source estimate only. Verify the final proof in the target environment.")
        elif args.command == "build":
            result = schedule(args)
            if args.json:
                emit(result)
            elif result["status"] == "plan":
                print(f"PLAN  modules={result['modules']} | slots={result['slots']} | "
                      f"estimated available GiB={result['available_gib']}")
            else:
                print(f"{result['status'].upper()}  completed={result['completed']}/"
                      f"{result['total']} | reused={result['reused']}")
                if result["status"] == "built":
                    print("LEAN_PATH:", result["view"])
            if result["status"].startswith("paused"):
                return 75
        elif args.command == "trace":
            report = trace(args.source, args.path, receipt=evidence_file(args.receipt),
                           pr_files=evidence_file(args.pr_files), main=args.main, head=args.head,
                           run=evidence_file(args.run), limit_kib=args.limit_kib,
                           job_log=args.job_log)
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
        elif args.command == "throughput":
            report = summarize_batch(evidence_file(args.batch))
            if args.json:
                emit(report)
            else:
                rate = report["per_million_tokens"]
                print(f"Ready: {report['ready_count']} | per million tokens: "
                      f"{rate if rate is not None else 'unknown'}")
        elif args.command == "screen":
            text = (sys.stdin.read() if args.batch == "-"
                    else Path(args.batch).read_text(encoding="utf-8"))
            batch = json.loads(text, object_pairs_hook=unique_fields)
            now = timestamp(args.at) if args.at is not None else datetime.now(timezone.utc)
            result = screen(batch, now, args.max_age, args.mode)
            if args.json:
                emit({"as_of": now.isoformat(), "checked_at": batch.get("checked_at"),
                      "results": result})
            else:
                print(f"As of {now.isoformat()} | offline snapshot | max age {args.max_age} min")
                for row in result:
                    details = row["conflicts"] or row["missing"] or list(row["notes"].values())
                    detail = " | ".join(details) or "no recorded conflict in supplied scope"
                    print(f"{row['status'].upper():<10} {row['id']:<20} {detail}")
                    budget = row["budget"]
                    count = budget["bytes"] if budget["bytes"] is not None else "?"
                    print(f"  score={row['score']:g}/100 | {budget['band']} {budget['basis']} "
                          f"{count}/{budget['limit_bytes']} bytes | {budget['action']}")
                    if "feasibility" in row:
                        route = row["feasibility"]
                        states = " ".join(f"{k}={v['status']}" for k, v in route["channels"].items())
                        print(f"  {args.mode} | math={route['math']} lean={route['lean']} {states}")
        elif args.command in ("audit", "audit-batch"):
            with priority(args.lane):
                if args.command == "audit":
                    if args.checkpoint:
                        prepared = checkpoint.prepare_check(*args.checkpoint, args.source, args.expect)
                    report = audit(args.source, args.theorem, args.expect, args.lean, args.timeout)
                    if args.checkpoint:
                        report["checkpoint"] = checkpoint.record_check(
                            prepared, report["source_sha256"], report["goal_sha256"],
                            report["status"], "local theorem audit", theorem=args.theorem,
                            compiler=report["lean"])
                        if not args.json:
                            print("Saved revision", report["checkpoint"]["rev"])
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
    except (AuditError, OSError, ValueError, subprocess.SubprocessError, OverflowError) as exc:
        if args.command == "context" or getattr(args, "json", False):
            emit({"status": "error", "error": str(exc)})
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 1 if isinstance(exc, (AuditError, subprocess.SubprocessError)) else 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
