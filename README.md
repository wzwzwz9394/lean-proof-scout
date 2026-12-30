# Lean Proof Scout

[Download v9.0.0](https://github.com/wzwzwz9394/lean-proof-scout/releases/download/v9.0.0/lean-proof-scout-v9.0.0.zip) · [Release notes](https://github.com/wzwzwz9394/lean-proof-scout/releases/tag/v9.0.0) · [Quick start](#try-it-in-two-minutes) · [Codex skill](#use-as-a-skill)

Lean Proof Scout helps you choose which mathematical problem to tackle next.
V9 ranks complete proofs and disproofs by their prospects for direct submission
in a single file within 512 KiB. Search local Lean libraries, estimate the cost
of a port and check a theorem against an independent goal.

**Python standard library · Lean 4.33.1 · No account or API key required**

A proof can pass a local audit while a pull request still points to an older file.
Scout checks the mathematical claim and the submitted bytes separately. All commands
work offline.

| Command | What you supply | What you get |
| --- | --- | --- |
| [`context`](docs/context.md) | A private case directory and a stable problem ID | A resumable proof record, versioned findings and changes since your last review |
| `draft` | A local registry with `statements/` and `proofs/` | A JSON checklist of statements without matching proof files |
| [`screen`](docs/screening.md) | A normalized snapshot of evidence | Priorities for mathematical progress or delivery, with conflicts and missing checks |
| [`throughput`](docs/screening.md#compare-completed-batches) | Recorded token usage and reviewed checks | Distinct deliverable problems per million tokens |
| [`search`](docs/reuse.md) | One or more Lean trees and literal terms | Matching lines, file locations and counts per source |
| [`deps`](docs/porting.md) | A module, source roots and optional declaration trace | Import order, pinned version differences and reachable local declarations |
| [`build`](docs/porting.md) | Source roots and a measured memory peak per job | A read-only capacity estimate or a resumable build on macOS and Linux |
| `audit` | A trusted Lean source, theorem name and independent goal | Type comparison, transitive axioms and file hashes |
| `audit-batch` | One trusted Lean source and a JSON manifest of named goals | One compilation with a separate result for each goal |
| `summarize` | A saved Lean log or a directory of cases | Declaration counts, auxiliary results and records that need review |
| [`trace`](docs/delivery.md) | A proof and saved receipt, PR, workflow or main-branch evidence | Version differences, stale checks and an optional byte budget |

## Try it in two minutes

Extract the release ZIP and open a terminal in the `lean-proof-scout` folder.
Use Python 3.9 or newer. Screening runs without Lean. Check your version with
`python3 scripts/scout.py --version` (expected output `Lean Proof Scout 9.0.0`).

**Upgrading from V8?** Keep your case directories and saved evidence outside the
installation. In old snapshots, add `feasibility.estimated_bytes` and
`feasibility.estimate_evidence`, or use `feasibility.artifact_bytes` for a measured
final file. Missing size evidence can put a candidate on hold in the default
mode. Use [the size bands](docs/screening.md#estimate-before-committing-to-a-port)
to decide when to check the remaining space.

### 1. Replay a screening decision

```sh
python3 scripts/scout.py screen examples/batch.json --at 2026-01-01T12:05:00Z
```

This example is synthetic. The replay time keeps it reproducible.
The [V9 score](docs/screening.md#v9-scoring-for-a-complete-submission) gives 30 points to
the mathematical route, 25 to file size, 20 to available Lean results, 15 to verification
cost and 10 to proof reuse. Missing size estimates put new delivery candidates on hold.
Add a supported estimate or a final byte count before ranking an older snapshot.

| Result | Problem | Why |
| --- | --- | --- |
| SHORTLIST | `demo-cover` | A reduction and a subproblem appear in the evidence. Neither supplies the original proof. |
| HOLD | `demo-unknown` | The activity and literature checks are missing. |
| SKIP | `demo-queue` | Receipt 31 already names the original proof, even with no active solver. |
| SKIP | `demo-merged` | A proof is present on main. |
| SKIP | `demo-pr` | PR 6 includes the exact proof path. |

To start from your own registry, replace the path below. Keep real snapshots in a local,
untracked directory. [How to prepare evidence](docs/screening.md) describes every field.

```sh
mkdir -p local
python3 scripts/scout.py draft /path/to/registry --limit 20 > local/batch.json
python3 scripts/scout.py screen local/batch.json --json
```

To see how the goal changes the shortlist, compare the two modes on a
[second example](examples/routes.json). One project has a full independent proof but
exceeds a submission limit. The other already compiles its key step in the target project.

```sh
python3 scripts/scout.py screen examples/routes.json --at 2026-01-01T12:05:00Z --mode platform
python3 scripts/scout.py screen examples/routes.json --at 2026-01-01T12:05:00Z --mode math
```

The default mode puts `demo-bridge` first. Math mode puts `demo-port` first
because its independent proof is complete. Both reports flag the PR size limit.

Measure each full result once across retries and channels. Try the synthetic
[throughput example](docs/screening.md#compare-completed-batches).

```sh
python3 scripts/scout.py throughput examples/throughput.json --json
```

Fresh drafts start on hold. The tool reads the evidence you supply. It cannot infer
that all submissions, equivalent statements, or publications have been found.

### 2. Look for reusable results

```sh
python3 scripts/scout.py search examples --term theorem --term cover
```

This finds the line declaring `cover` in `Postage.lean`. Supply several source directories
to compare libraries with a separate result limit for each. A hit can still contain
an extra assumption or a placeholder. [How to verify a candidate](docs/reuse.md).

### 3. Estimate a port

```sh
python3 scripts/scout.py deps Postage --root examples --project . --json
```

This scans the example without executing Lean. It reports one local module and an
external import of `Std`. The [porting walkthrough](docs/porting.md) shows how to
compare project versions, plan a build, reuse verified checkpoints and find the
declarations that `Postage.cover` actually uses.

### 4. Check a proof

Install [Lean 4](https://lean-lang.org/install/) and run `lean --version` in this folder.
The bundled `lean-toolchain` selects Lean 4.33.1 with Elan. The example uses only Lean's
standard library. If Lean is installed elsewhere, add `--lean /path/to/lean` to the command.

```sh
python3 scripts/scout.py audit examples/Postage.lean Postage.cover --expect examples/Postage.goal
```

```text
PASS  Postage.cover | definitionally equal
Axioms: Quot.sound, propext
```

The example proves that stamps worth 3 and 5 can make every amount from 8 onward.
The three base cases are 8 = 3 + 5, 9 = 3 + 3 + 3 and 10 = 5 + 5. For each larger
amount, subtract 3, appeal to the induction hypothesis and add one stamp.

Try changing the lower bound in a **copy** of [the goal](examples/Postage.goal) to 9.
The modified claim is still true. The audit rejects it because its type differs from the
contract of [the supplied theorem](examples/Postage.lean).

### 5. Check several goals in one compilation

Is eight the **smallest** cutoff `k` such that every amount `n ≥ k` can be made?
The proof above establishes coverage from eight onward. You also need to rule out seven.
Check both obligations in the same file with one command.

```sh
python3 scripts/scout.py audit-batch examples/Postage.lean examples/Postage.goals.json
```

The [manifest](examples/Postage.goals.json) is a nonempty JSON object. Each key is
an exported theorem name. Each value is a path to a trusted goal file. Relative paths
start in the manifest's directory. Duplicate theorem names are rejected.

```json
{
  "Postage.seven": "Seven.goal",
  "Postage.cover": "Postage.goal"
}
```

Expect `Batch  passed=2 failed=0`. Add `--json` to get ordered results with a hash
for each goal, plus the source hash and Lean version. Each row reports `pass`,
`fail` for disallowed axioms, or `error` for a goal that could not be verified.
Both failures and errors count toward `failed`. A missing theorem or a mismatched
statement leaves the other results visible. A source compilation error or timeout
stops the batch. All checks in the batch share one inspector process and its timeout.

Only the names in the manifest are checked. Include the final theorem if you need
to verify it alongside its lemmas.

### 6. Review saved axiom reports

Use this command to check the contents of [a saved log](examples/Postage.log) without
running Lean. It also works on a directory with a `Lean.log` file for each case.

```sh
python3 scripts/scout.py summarize examples/Postage.log --require Postage.cover
```

Try replacing `Postage.cover` with `Postage.missing`. The command reports the missing
declaration and exits with status 1 even though the log records a successful Lean run.
The summary counts recorded declarations. To check the actual claim, use `audit` with
the source and a separate goal. [Batch layout and exit codes](docs/logs.md).

### 7. Compare submitted versions

```sh
python3 scripts/scout.py trace examples/Postage.lean --path proofs/demo-cover.lean \
  --receipt examples/Postage.receipt.json --pr-files examples/Postage.files.json --limit-kib 512
```

The synthetic receipt and PR both match the file. The receipt still says `queued`.
Try the same command with `--limit-kib 1` and a larger source file to see separate
warnings for the size and the changed bytes. [Trace evidence and exit codes](docs/delivery.md).

### 8. Resume a proof

```sh
mkdir -p local
case_dir=$(mktemp -d ./local/cover.XXXXXX)
python3 scripts/scout.py context init "$case_dir" demo-cover \
  --statement examples/Postage.goal --pin lean-toolchain \
  --target "Every amount from eight onward" --next "Check the three base cases"
python3 scripts/scout.py context save "$case_dir" demo-cover \
  --proved "8, 9 and 10 are representable" --next "Subtract 3 for every n above 10"
python3 scripts/scout.py context show "$case_dir" demo-cover --since 1
```

The final command shows only the two changes since the first revision. The
[checkpoint guide](docs/context.md) covers failed routes, a multi-case board,
source-bound lookups, compact diagnostics and opt-in `audit --checkpoint`.
Keep the generated `STATE.md` and `.scout-context/` private.

## What the audit checks

1. Compile an unchanged copy of the source in a temporary module called `ScoutInput`.
2. Import the compiled module into a separate Lean process. Require an exported theorem
   declared in that module. An imported theorem or a definition fails this check.
3. Parse each goal as one proposition, reject unresolved variables and explicit
   placeholders, then ask Lean to compare it with the theorem type by definitional
   equality. Extra assumptions and changed bounds can fail this check.
4. Collect transitive axioms. The allowlist contains `propext`, `Classical.choice` and
   `Quot.sound`. A dependency on `sorryAx`, including through a helper, fails the audit.

Use `--json` for the exact axiom list, compiler version and SHA-256 hashes of both inputs.
The default timeout is 120 seconds per Lean process. Use `--timeout SECONDS` to change it.
An audit exits with 0 on success, 1 for a failed Lean check and 2 for a usage or input error.
A valid screen exits with 0 even when every candidate is on hold.

**Scope.** Use trusted Lean sources, imports, manifests and goal files. Lean can execute
code during elaboration. This tool provides no sandbox. Each goal is one closed Lean proposition
elaborated in the imported environment. Use fully qualified names and specify all binders.
The command supports ordinary ASCII theorem names and single files that can be compiled
under a temporary module name. The audit checks only the named theorem and its dependencies.
It does not independently compare the definitions behind the goal, audit all declarations,
verify textual identity or replace a registry's official checker.

For a Lake project, build the required imports first and run from the project root
with its matching toolchain. The script inherits `LEAN_PATH`.

```sh
lake env python3 /path/to/lean-proof-scout/scripts/scout.py audit MyProof.lean MySpace.result --expect MyGoal.txt --json
```

## Use as a skill

The repository root is also a [Codex skill](SKILL.md). To install it, place the
extracted `lean-proof-scout` folder under `~/.codex/skills/`. Check that
`~/.codex/skills/lean-proof-scout/SKILL.md` exists. Keep local evidence outside the
installed copy. Start a new session and try the following request.

> Use $lean-proof-scout to audit Postage.cover against the supplied goal. Explain why the three base cases are sufficient.

The command line works independently of the skill.

## Examples from public contributions

[Four merged proof cases](docs/cases.md) illustrate how to review a two-way classification,
an infinite tail, a partial final block and a counterexample with distinct bounds. Each links to a
specific upstream revision. The examples predate this toolkit.

## Development

```sh
lean --version
python3 -B -m unittest discover -s tests -v
```

With no `lean` on `PATH` the Lean integration tests are skipped. Build coordination
tests also require macOS or Linux. Check the test summary.
[Contribution guidelines](CONTRIBUTING.md) explain how to add a reproducible case.

Maintained by [wzwzwz9394](https://github.com/wzwzwz9394). [MIT license](LICENSE).
