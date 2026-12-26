---
name: lean-proof-scout
description: "Rank complete proofs for direct submission within 512 KiB, search Lean libraries, compare toolchains, trace declarations, resume a proof from STATE.md, summarize changes across problems, plan builds, audit theorems and compare submission evidence."
---

# Lean Proof Scout

Resolve `scripts/scout.py` relative to this skill. Run commands from the user's Lean project
so its toolchain and imports remain in effect. The Python commands use the standard library.

## Resume or hand off a proof

Use the [checkpoint guide](docs/context.md) for long or interrupted proofs. Start
one new private case per problem with `context init`. For a continuation, run
`context show DIR ID` before reloading notes. Recheck changed inputs. Keep one
owner per goal and use a fresh context for a new problem. Preserve reasoning depth.
Save precise conclusions, lemma locations, failure conditions and the next step at
milestones and before a handoff. Do not store conversation transcripts or secrets.

Use `context recall` before repeating a reviewed lookup. Store its scope, revision
and source files with `context remember`. For trusted single-file trials, use
`context compile` and keep full logs local. Inspect the first relevant error with
`context errors`. Use `context show DIR ID --since N` or `context board MANIFEST`
for progress reports. Expand only the evidence needed to resolve a question.
Read-only requests must leave the state and board cursors unchanged.

## Choose a problem

1. For a local checkout with `statements/` and `proofs/`, run
   `python3 "$SCOUT" draft "$CHECKOUT" --limit 20`. A draft contains unreviewed paths.
2. Use the [snapshot format](docs/screening.md) to normalize the supplied evidence. Inspect
   full proof paths separately in direct receipts, main and all PRs. Preserve missing evidence
   as unknown. Check equivalent statements, active work and published results separately.
3. Run `python3 "$SCOUT" screen "$BATCH" --json`. Include the observation time, receipt
   interval and any gaps in the answer. Recheck time-sensitive claims before acting.
   A shortlist applies only to the supplied scope. It grants no claim or submission rights.
4. V9 defaults to `--mode platform`. Score the complete route, single-file size, Lean
   results, verification cost and reusable proofs. Estimate only the required declarations,
   certificate and wrapper. Above 450 KiB test headroom. Above 512 KiB first require
   a credible compression trial. Recheck the final bytes against both channel limits.
   Use `--mode math` when the user prioritizes mathematical progress.
   Report the mathematical argument, Lean environment, official verdict and the
   status of each channel separately. Keep auxiliary results distinct from the full claim.

Use `throughput` on a [reviewed batch](docs/screening.md#compare-completed-batches)
to count complete deliverable roots per million tokens. Leave unknown usage unestimated.

## Search before starting a proof

Identify the exact goal and the lemma needed for the hardest step. Search local sources
with `python3 "$SCOUT" search "$MATHLIB" "$LIBRARY" --term "$TERM" --json`.
Follow the [reuse checklist](docs/reuse.md) to compare equivalent formulations, prior
proofs and specialist libraries. Record the revision, declaration, extra hypotheses
and remaining gap. Mark unavailable sources as unchecked. Inspect any candidate in
the pinned environment before depending on it. Keep unpublished text local.

## Assess a port

Compare the pinned Mathlib checkout, DeepMind formal-papers, OpenAI Math and relevant
specialist libraries. Record the exact revisions and what each theorem leaves to prove.
Run `python3 "$SCOUT" deps "$MODULE" --root "$SRC" --target "$TARGET" --json`.
Read the [porting guide](docs/porting.md) for replaying a trusted declaration trace
and building a minimal reproducible example. Keep the original project intact.

Plan large builds first with `build` and a measured `--peak-gib`. Only use `--run` for
trusted sources in an authorized workspace with a dedicated cache. Let local audits
take priority through a shared `--lane`. Resume paused work after resources are
available. A compiled module still requires an independent theorem check.

## Test the mathematical step

Write down the exact quantified goal and one implication that would finish it. Try the least
established premise first. For a finite prefix plus an infinite tail, give the last covered
index, the first tail index and a proof that the two ranges meet. For a recurrence, check
all initial states and show that the transition preserves the claimed invariant. For a
counterexample, prove the witness satisfies every premise and violates the conclusion.

If two experiments only extend a numerical cutoff, state the remaining infinite obligation
and identify what new lemma, bound or certificate would justify another attempt.

## Check a theorem

Use an independent goal from a trusted specification. Keep every binder, hypothesis and
boundary. Inspect the Lean code and imports before running them. For a trusted file, run
`python3 "$SCOUT" audit "$FILE" "$THEOREM" --expect "$GOAL" --json`. For existing
Lake dependencies, prefix the command with `lake env` from the project root.

For several theorems in one file, use
`python3 "$SCOUT" audit-batch "$FILE" "$MANIFEST" --json`. Map each theorem name to
its independent goal file, relative to the [manifest](examples/Postage.goals.json).
Include the final target when evaluating a complete claim. Check every row, including
`error` and `fail` rows, and report any omitted obligations separately.

Report the exact target, statement result, axiom list, toolchain and any unresolved
assumptions. A local audit covers the named theorem in the loaded environment. Keep it
separate from a project build, official verdict, receipt, merged PR and public credit.
See [the audit boundary](README.md#what-the-audit-checks) for limitations.

## Review prior logs

Use `python3 "$SCOUT" summarize "$PATH_TO_LOG_OR_BATCH" --json` on saved text reports.
When the expected count or final declaration is known, add `--expect-logs N` or
`--require NAME`. See the [log format](docs/logs.md). Report auxiliary results,
missing cases and rejected axioms separately. Never infer a solved problem from
an exit code, a count of lemmas or a matching declaration name. A fresh theorem
check requires the trusted source and an independently supplied goal.

## Compare versions after submission

Run `python3 "$SCOUT" trace "$FILE" --path "$PROOF_PATH" --receipt "$RECEIPT" --json`
with the [available evidence](docs/delivery.md). Compare PR files and main separately.
Match a workflow's commit to the PR head before interpreting the log. Distinguish a
receipt, a checker verdict, a landed file and public credit. Report missing evidence.
The command only reads saved inputs. A request to inspect status grants no permission
to publish, retry, close a PR or contact maintainers.
