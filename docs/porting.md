# How much of a Lean project does one theorem need?

A project's imports tell you which files the compiler loads. The final proof term gives
a second view of the constants the theorem uses. Keep both lists. A module can supply
notation, instances, macros or tactics during elaboration without contributing a
constant to the final proof.

The following example uses the bundled postage proof. Run it from the checkout root
with Python 3.9+ and an existing Lean 4.33.1 installation. The analysis command can run
without Lean. The optional build coordinator supports macOS and Linux.

## 1. Inspect the import graph

```sh
mkdir -p local
work=$(mktemp -d ./local/postage.XXXXXX)
python3 scripts/scout.py deps Postage --root examples --project . \
  --plan "$work/imports.json" --json
```

`Postage` is a module name, so `--root examples` selects `examples/Postage.lean`.
Here there is one local module and one external import, `Std`. Supply additional
`--root` arguments to follow other local libraries. An unresolved import is a
boundary to investigate. It could be a normal library or a missing source tree.

- Add `--target /path/to/target-project` to compare the source and destination
  `lean-toolchain` files and the Mathlib revisions in their `lake-manifest.json`
  files. Missing pins stay unknown. A mismatch calls for a small compilation test.
- `source_bytes` sums the original bytes of local source files. Measure the final
  submission separately with [trace](delivery.md). For a rough serial time estimate,
  `--sample 5 40` describes five representative modules built in 40 seconds.
- `--plan` writes a new file with dependency order, source hashes, the external
  frontier and any declaration counts. Replay the saved inputs using
  `--graph "$work/imports.json"` instead of `--root`. A module table keyed by name
  with `imports`, `bytes` and `sha256` fields also works. A replay trusts the table.
  Refresh it before working with changed sources.
- The scanner handles ordinary one-line imports, nested comments, `module`,
  `public`, `meta` and `import all`. Check quoted identifiers, generated modules,
  custom preprocessing and implicit imports separately. Ambiguous modules and
  cycles cause an error. The scanner never runs a Lake configuration or Lean code.

## 2. Estimate capacity and build an isolated copy

Use measured peak memory from a representative job. The following numbers are
illustrative. The first command reads the source headers and current memory counters.

```sh
python3 scripts/scout.py build Postage --root examples --peak-gib 1 --jobs 2
```

For trusted sources, add `--run` and choose an empty cache directory. Review all
source files, the compiler, imports and external libraries first. Lean can execute
code during compilation. Scout provides no sandbox.

```sh
python3 scripts/scout.py build Postage --root examples --peak-gib 1 \
  --run --cache "$work/cache" --external-key "std-4.33.1" \
  --lane "$work/lane" --json > "$work/build.json"
```

Check for exit 0 and `status=built` before using the resulting view. Repeat the same
command to reuse unchanged modules. The command invokes `lean -j1 -R` directly.
Use `--lean` to select a compiler. Each `--lib` adds a trusted external compiled
library directory. The command sets its own `LEAN_PATH` for compilation. For a
project that needs a generator, plugin, custom flags or Lake targets, use its reviewed
build instructions instead.

- `--external-key` identifies all external library builds and relevant settings.
  Change it whenever those inputs change. The cache also tracks the compiler,
  sources and transitive module keys. Scout checks saved artifact hashes on reuse.
  Keep the cache private and treat its linked views as read-only. If a digest
  fails, use a new cache. The cache cannot authenticate its own contents.
- The defaults are two workers and 3 GiB in reserve. `--reserve-gib` sets the
  reserve. Before starting a compiler, Scout sets aside the stated peak for every
  active job. It estimates capacity using free, speculative and half of inactive
  pages on macOS, or Linux MemAvailable and a visible cgroup v2 limit. These are
  estimates. Lower concurrency if memory pressure grows.
- A shared `--lane` directory coordinates one batch build and local priority
  audits. Supplying the same directory to `audit` or `audit-batch` stops new work
  from entering, waits for current jobs to finish, then runs the audit. Other
  processes are unaffected. Each build should have a separate cache.
- Exit 75 indicates a pause for memory or an audit. Rerun after resources become
  available. A busy lane or an invalid input returns 2. Compilation failures
  return 1. A successful build alone says nothing about the intended theorem.

## 3. Inspect the theorem and replay the trace

The helper imports the compiled module. Use a trusted build from the exact source
revision under inspection and the same compiler. Keep the complete output only if
the helper finishes successfully. The example includes only the standard library.

```sh
(
  set -eC
  view=$(python3 -c 'import json,sys; b=json.load(open(sys.argv[1])); assert b["status"]=="built"; print(b["view"])' "$work/build.json")
  LEAN_PATH="$view" lean -j1 --run assets/Reachable.lean Postage Postage.cover \
    > "$work/cover.tsv"
  python3 scripts/scout.py deps Postage --root examples --project . \
    --trace "$work/cover.tsv" --decl Postage.cover \
    --slice "$work/keep.tsv" --plan "$work/replay.json" --json
)
```

The helper follows constants through types, values, constructors and recursor rules.
It fails on missing or unsafe declarations and axioms outside `propext`,
`Classical.choice` and `Quot.sound`. Each output line contains a declaration and its
defining module, separated by a tab. `Postage.cover` is the first row. The separate
theorem `Postage.seven` is absent because the proof never uses it.

`--trace` accepts plain or gzip-compressed TSV. It checks the requested root, module
and duplicate entries. The reader cannot establish that an arbitrary saved trace is
complete or matches current source bytes. Keep the compiler version and graph digest
alongside it. `--slice` creates a local declaration list. Use it to guide extraction
in a separate copy, preserve attribution and licenses, and compile after each change.
The command never deletes source files.

## 4. Check the target independently

```sh
python3 scripts/scout.py audit examples/Postage.lean Postage.cover \
  --expect examples/Postage.goal --lane "$work/lane"
```

Compare definitions and every premise against the original problem. Repeat the
complete audit and the destination project's official checks on the final artifact.
Record each result separately from a receipt, a merged change or public credit.
