"""Estimate a Lean port from source headers or an existing graph. No project code is run."""

from __future__ import annotations

import collections
import graphlib
import gzip
import hashlib
import json
import math
import re
from pathlib import Path

MODULE = re.compile(r"[\w'][\w'!?\-]*(?:\.[\w'][\w'!?\-]*)*")
HEADER = re.compile(r"(?:(?:public|private|meta)\s+)*import\s+(?:all\s+)?(.+)")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def imports(src):
    """Read ordinary one-line imports, skipping nested comments before or among them."""
    level = 0
    result = []
    for raw in src.lstrip("\ufeff").splitlines():
        line = []
        pos = 0
        for match in re.finditer(r"/-|-\/|--", raw):
            token = match.group()
            if not level:
                line.append(raw[pos : match.start()])
                if token == "--":
                    pos = len(raw)
                    break
                if token == "-/":
                    break
                line.append(" ")
            if token == "/-":
                level += 1
            elif token == "-/":
                level -= 1
            pos = match.end()
        if not level:
            line.append(raw[pos:])
        s = "".join(line).strip()
        if not s or s in ("module", "prelude"):
            continue
        m = HEADER.fullmatch(s)
        if not m:
            if re.match(r"^(?:(?:public|private|meta)\s+)*import\b", s) or s in (
                "meta",
                "public",
                "private",
            ):
                raise ValueError("unsupported header " + s[:90])
            return list(dict.fromkeys(result))
        if not MODULE.fullmatch(m[1]):
            raise ValueError("unsupported import " + s[:90])
        result.append(m[1])
    if level:
        raise ValueError("unterminated header comment")
    return list(dict.fromkeys(result))


def version(path):
    if not path:
        return {}
    if not path.is_dir():
        raise ValueError(f"expected project directory: {path}")
    tool = path / "lean-toolchain"
    lock = path / "lake-manifest.json"
    out = {}
    if tool.is_file():
        pinned = tool.read_text(encoding="utf-8").strip().split(":")[-1].removeprefix("v")
        if pinned:
            out["lean"] = pinned
    if lock.is_file():
        data = json.loads(lock.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("packages", []), list):
            raise ValueError("bad lake-manifest.json")
        for pkg in data.get("packages", []):
            if not isinstance(pkg, dict):
                raise ValueError("bad package in lake-manifest.json")
            if str(pkg.get("name", "")).lower() == "mathlib" and pkg.get("rev"):
                rev = pkg["rev"]
                if not isinstance(rev, str) or not rev.strip():
                    raise ValueError("invalid mathlib revision")
                if "mathlib" in out and rev != out["mathlib"]:
                    raise ValueError("ambiguous mathlib revision")
                out["mathlib"] = rev
    return out


def scan(entry, roots, graph=None):
    """Resolve a closed set of project files plus a frontier of external modules."""
    roots = list(dict.fromkeys(Path(p).resolve(strict=True) for p in roots))
    if any(not p.is_dir() for p in roots):
        raise ValueError("source roots must be directories")
    todo = [entry]
    found = {}
    external = set()
    while todo:
        n = todo.pop()
        if n in found or n in external:
            continue
        if not MODULE.fullmatch(n):
            raise ValueError("unsupported module " + n)
        if graph is not None:
            meta = graph.get(n)
            if n in graph and not isinstance(meta, dict):
                raise ValueError("invalid graph node " + n)
        else:
            rel = Path(*n.split(".")).with_suffix(".lean")
            paths = [(root, root / rel) for root in roots if (root / rel).is_file()]
            if len(paths) > 1:
                raise ValueError("ambiguous module " + n)
            meta = None
            if paths:
                root, f = paths[0]
                if f.resolve() != f:
                    raise ValueError("symlinked source " + n)
                raw = f.read_bytes()
                meta = dict(
                    imports=imports(raw.decode()),
                    bytes=len(raw),
                    sha256=sha(raw),
                    path=str(f),
                    root=str(root),
                )
        if meta is None:
            if n == entry:
                raise ValueError("entry module missing")
            external.add(n)
            continue
        if (
            not isinstance(meta.get("imports"), list)
            or any(not isinstance(d, str) for d in meta["imports"])
            or type(meta.get("bytes")) is not int
            or not isinstance(meta.get("sha256"), str)
            or meta["bytes"] < 0
            or not re.fullmatch("[a-f0-9]{64}", meta["sha256"])
        ):
            raise ValueError("invalid graph node " + n)
        if graph is not None:
            meta = {k: meta[k] for k in ("imports", "bytes", "sha256")}
        found[n] = meta
        todo.extend(meta["imports"])
    order = graphlib.TopologicalSorter(
        {n: [i for i in row["imports"] if i in found] for n, row in found.items()}
    )
    return {n: found[n] for n in order.static_order()}, sorted(external)


def trace(path, decl, entry, nodes, slice_file=None):
    counts = collections.Counter()
    selected = []
    seen = set()
    stream = gzip.open if path.suffix == ".gz" else open
    with stream(path, "rt", encoding="utf-8") as f:
        for j, line in enumerate(f):
            parts = line.rstrip("\r\n").split("\t")
            if len(parts) != 2:
                raise ValueError(f"invalid TSV at line {j + 1}")
            name, mod = parts
            if j == 0 and (name, mod) != (decl, entry):
                raise ValueError("wrong trace root")
            if not name or not mod or name in seen:
                raise ValueError("malformed/duplicate trace entry")
            seen.add(name)
            counts[mod] += 1
            if slice_file and mod in nodes:
                selected.append(line)
    if not seen:
        raise ValueError("empty trace")
    used = {n: counts[n] for n in nodes if n in counts}
    if slice_file:
        with slice_file.open("x", encoding="utf-8") as f:
            f.writelines(selected)
    return dict(
        decl=decl,
        visited=len(seen),
        project_declarations=sum(used.values()),
        project_modules=len(used),
        other_modules=len(counts) - len(used),
        project_source_bytes=sum(nodes[n]["bytes"] for n in used),
        unobserved_modules=len(nodes) - len(used),
    ), used


def analyze(args):
    if bool(args.trace) != bool(args.decl) or (args.slice and not args.trace):
        raise ValueError("pair --trace FILE with --decl NAME before requesting --slice")
    if args.graph and args.root:
        raise ValueError("choose --graph or --root")
    if args.plan and args.slice and args.plan.resolve() == args.slice.resolve():
        raise ValueError("choose separate --plan and --slice files")
    for dest in (args.plan, args.slice):
        if dest and (dest.exists() or dest.is_symlink()):
            raise ValueError(f"choose a new output path: {dest}")
    g = json.loads(args.graph.read_text(encoding="utf-8")) if args.graph else None
    if args.graph and not isinstance(g, dict):
        raise ValueError("invalid graph")
    if g is not None and isinstance(g.get("order"), list):
        table = {}
        for record in g["order"]:
            if not isinstance(record, dict) or not isinstance(record.get("module"), str):
                raise ValueError("bad record in saved plan")
            name = record["module"]
            if name in table:
                raise ValueError("duplicate module in saved plan")
            table[name] = record
        g = table
    if g is None and not args.root:
        raise ValueError("supply --root or --graph")
    nodes, external = scan(args.entry, args.root, g)
    source = version(args.project or (args.root[0] if args.root else None))
    target = version(args.target)
    mismatch = [k for k in source if k in target and source[k] != target[k]]
    unknown = [k for k in ("lean", "mathlib") if not source.get(k) or not target.get(k)]
    digest = sha(
        json.dumps(sorted((n, v["sha256"], v["imports"]) for n, v in nodes.items())).encode()
    )
    out = dict(
        entry=args.entry,
        origin="recorded_graph" if g is not None else "local_headers",
        graph_sha256=digest,
        modules=len(nodes),
        source_bytes=sum(v["bytes"] for v in nodes.values()),
        external_count=len(external),
        external_sample=external[:12],
        source=source,
        target=target,
        mismatch=mismatch,
        unknown=unknown,
        scope="source estimate only",
    )
    used = {}
    out["next_steps"] = []
    if mismatch:
        out["next_steps"].append("probe_changed_interfaces_in_target")
    if unknown:
        out["next_steps"].append("identify_missing_toolchain_or_mathlib")
    if external:
        out["next_steps"].append("review_external_imports_against_allowlist")
    if not args.trace:
        out["next_steps"].append("trace_verified_root_before_extracting")
    if args.sample:
        count, sec = args.sample
        if not count.isdecimal() or int(count) <= 0 or not 0 < float(sec) < float("inf"):
            raise ValueError("use --sample MODULES SERIAL_SECONDS with positive values")
        estimate = float(sec) / int(count) * len(nodes)
        if not math.isfinite(estimate):
            raise ValueError("sample estimate exceeds numeric range")
        out["serial_seconds_if_representative"] = round(estimate, 2)
    if args.trace:
        out["next_steps"].append("rebuild_reachable_declarations_with_elaboration_dependencies")
        t, used = trace(args.trace, args.decl, args.entry, nodes, args.slice)
        out["trace"] = t
    if args.plan:
        # Keep the full import list. A declaration trace omits elaboration-time dependencies.
        data = dict(
            **out,
            external=external,
            order=[
                dict(
                    module=n,
                    bytes=m["bytes"],
                    imports=m["imports"],
                    sha256=m["sha256"],
                    reachable=used.get(n, 0) if args.trace else None,
                )
                for n, m in nodes.items()
            ],
        )
        with args.plan.open("x", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    return out
