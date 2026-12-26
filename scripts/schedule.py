"""Plan or resume a memory-aware Lean source build. Does not run Lake or submit proofs."""

from __future__ import annotations

from concurrent import futures
import contextlib
import graphlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from deps import scan, sha

GIB = 1024**3


def available():
    if sys.platform == "darwin":
        stat = subprocess.check_output(["/usr/bin/vm_stat"], text=True)
        match = re.search(r"page size of (\d+)", stat)
        if not match:
            raise ValueError("vm_stat did not report a page size")
        size = int(match[1])
        counts = {k: int(v) for k, v in re.findall(r"^([^:\n]+):\s+(\d+)", stat, re.MULTILINE)}
        # Count only half the inactive pool and never count compressed pages as free.
        if not {"Pages free", "Pages inactive"} <= counts.keys():
            raise ValueError("missing vm_stat counters")
        return size * (
            counts["Pages free"]
            + counts.get("Pages speculative", 0)
            + counts["Pages inactive"] // 2
        )
    if sys.platform == "linux":
        match = re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text())
        if not match:
            raise ValueError("MemAvailable is missing")
        n = int(match[1]) * 1024
        group = Path("/sys/fs/cgroup")
        if (group / "memory.max").exists():
            cap = (group / "memory.max").read_text().strip()
            if cap.isdigit():
                n = min(n, max(0, int(cap) - int((group / "memory.current").read_text())))
        return n
    raise ValueError("requires macOS or Linux memory readings")


def capacity(free, peak, reserve, jobs, running):
    # Reserve a full peak for every live child, including newly started ones.
    return max(0, min(jobs, int((free / GIB - reserve) // peak)) - running)


@contextlib.contextmanager
def lock(lane, name, blocking=True, shared=False):
    if sys.platform not in ("darwin", "linux"):
        raise ValueError("build locks require macOS or Linux")
    import fcntl

    p = lane / name
    if p.is_symlink():
        raise ValueError("symlinked lock")
    with p.open("a") as f:
        mode = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
        fcntl.flock(f.fileno(), mode if blocking else mode | fcntl.LOCK_NB)
        yield


@contextlib.contextmanager
def priority(lane):
    if lane is None:
        yield
        return
    lane.mkdir(parents=True, exist_ok=True)
    # Block new admissions before waiting for the active batch to drain.
    with lock(lane, "admission.lock"), lock(lane, "builder.lock"):
        yield


def keys(nodes, compiler, external, libs):
    context = [compiler, external, list(map(str, libs)), "scout-v1-lean-j1"]
    result = {}
    for name, m in nodes.items():
        inputs = [(i, result.get(i)) for i in m["imports"]]
        result[name] = sha(
            json.dumps([context, name, m["sha256"], inputs], sort_keys=True).encode()
        )
    return result


def compile_one(lean, view, libs, name, meta, obj):
    src = Path(meta["path"])
    rel = Path(*name.split(".")).with_suffix(".olean")
    if obj.is_symlink():
        raise ValueError("unexpected symlink")
    if not obj.exists():
        with tempfile.TemporaryDirectory(dir=obj.parent) as tmp:
            folder = Path(tmp) / "artifacts"
            folder.mkdir()
            out = folder / rel.name
            env = {**os.environ, "LEAN_PATH": os.pathsep.join(map(str, [view, *libs]))}
            if sha(src.read_bytes()) != meta["sha256"]:
                raise ValueError("changed input " + name)
            subprocess.run(
                [lean, "-j1", "-R", meta["root"], "-o", str(out), str(src)],
                env=env,
                cwd=tmp,
                stdin=subprocess.DEVNULL,
                stdout=sys.stderr,
                check=True,
            )
            if sha(src.read_bytes()) != meta["sha256"] or not out.is_file():
                raise ValueError("input changed or no .olean for " + name)
            sums = {f.name: sha(f.read_bytes()) for f in folder.iterdir() if f.is_file()}
            (folder / "hashes.json").write_text(json.dumps(sums))
            folder.rename(obj)
    sums = json.loads((obj / "hashes.json").read_text())
    if not isinstance(sums, dict) or rel.name not in sums:
        raise ValueError("missing .olean for " + name)
    dest = (view / rel).parent
    dest.mkdir(parents=True, exist_ok=True)
    if dest.resolve() != dest:
        raise ValueError("unexpected view symlink")
    for filename, digest in sums.items():
        artifact = obj / filename
        if (
            Path(filename).name != filename
            or filename in (".", "..")
            or artifact.is_symlink()
            or not artifact.is_file()
            or sha(artifact.read_bytes()) != digest
        ):
            raise ValueError("bad checkpoint for " + name + " — use a fresh isolated cache")
        link = dest / filename
        if not link.exists():
            os.link(artifact, link)
        if link.is_symlink() or not link.samefile(artifact):
            raise ValueError("stale build view for " + name)


def build(a, nodes):
    # Resolve an Elan proxy in the caller's project, before switching to a temporary cwd.
    selected = shutil.which(str(a.lean))
    if not selected:
        raise ValueError("Lean executable not found")
    prefix = subprocess.check_output([selected, "--print-prefix"], text=True, timeout=30).strip()
    lean = str(Path(prefix).resolve() / "bin" / "lean")
    info = subprocess.check_output([lean, "--version"], text=True, timeout=30).strip()
    libs = [p.resolve(strict=True) for p in a.lib]
    if not all(p.is_dir() for p in libs):
        raise ValueError("invalid library root")
    digests = keys(nodes, [lean, info, sha(Path(lean).read_bytes())], a.external_key, libs)
    cache = a.cache.resolve()
    marker = cache / "scout-cache-v1"
    if not marker.is_file():
        if cache.exists() and any(cache.iterdir()):
            raise ValueError("supply a new or managed Scout cache")
        cache.mkdir(parents=True, exist_ok=True)
        with marker.open("x") as f:
            f.write("v1\n")
    if marker.is_symlink() or marker.read_text() != "v1\n":
        raise ValueError("unknown cache")
    lane = a.lane.resolve() if a.lane else cache
    lane.mkdir(parents=True, exist_ok=True)
    store = cache / "objects"
    view = cache / "views" / digests[a.entry]
    for p in (store, view):
        p.mkdir(parents=True, exist_ok=True)
        if p.resolve() != p:
            raise ValueError("cache symlinks are unsupported")
    sorter = graphlib.TopologicalSorter(
        {n: [i for i in m["imports"] if i in nodes] for n, m in nodes.items()}
    )
    sorter.prepare()
    completed = reused = 0
    active = {}
    queue = []

    def status(reason):
        return dict(
            status=reason,
            completed=completed,
            reused=reused,
            total=len(nodes),
            view=str(view),
            entry=a.entry,
            compiler=info,
        )

    with contextlib.ExitStack() as stack:
        stack.enter_context(lock(cache, "cache.lock", False))
        stack.enter_context(lock(lane, "builder.lock", False))
        pool = stack.enter_context(futures.ThreadPoolExecutor(max_workers=a.jobs))
        while sorter.is_active():
            queue.extend(sorter.get_ready())
            stop = None
            while queue and len(active) < a.jobs:
                name = queue[-1]
                obj = store / digests[name]
                hit = obj.is_dir()
                try:
                    with lock(lane, "admission.lock", False, True):
                        if not hit and not capacity(
                            available(), a.peak_gib, a.reserve_gib, a.jobs, len(active)
                        ):
                            stop = "paused_memory"
                            break
                        queue.pop()
                        task = pool.submit(compile_one, lean, view, libs, name, nodes[name], obj)
                        active[task] = (name, hit)
                except BlockingIOError:
                    stop = "paused_priority"
                    break
            if not active:
                if stop:
                    return status(stop)
                raise ValueError("no schedulable modules")
            for task in futures.wait(active, return_when=futures.FIRST_COMPLETED)[0]:
                name, hit = active.pop(task)
                task.result()
                sorter.done(name)
                completed += 1
                reused += int(hit)
    for n, m in nodes.items():
        if sha(Path(m["path"]).read_bytes()) != m["sha256"]:
            raise ValueError("changed source " + n)
    return status("built")


def schedule(a):
    if a.jobs < 1 or not all(math.isfinite(x) and x > 0 for x in (a.peak_gib, a.reserve_gib)):
        raise ValueError("positive finite memory and jobs required")
    if a.run and not (a.cache and a.external_key and a.external_key.strip()):
        raise ValueError("run requires --cache and --external-key")
    if sys.platform not in ("darwin", "linux"):
        raise ValueError("build requires macOS or Linux")
    nodes, external = scan(a.entry, a.root)
    if a.run:
        try:
            return build(a, nodes)
        except BlockingIOError as e:
            raise ValueError("lane or cache busy, resume after the current check") from e
    free = available()
    return dict(
        status="plan",
        modules=len(nodes),
        external_count=len(external),
        external=external[:12],
        available_gib=round(free / GIB, 2),
        slots=min(len(nodes), capacity(free, a.peak_gib, a.reserve_gib, a.jobs, 0)),
    )
