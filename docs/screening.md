# Preparing a screening snapshot

Start with [the synthetic batch](../examples/batch.json). Use a single JSON object, encoded
as UTF-8. The schema is local to Lean Proof Scout. Normalize upstream data before use.
No online calls, claims, comments or submissions are made by the screening commands.

## Collect evidence

1. Run `draft` on a checkout. It scans only direct children matching `statements/<slug>.lean`
   and drops any with an existing `proofs/<slug>.lean`. A stale, sparse or modified
   checkout changes what you see. Verify the branch, revision and coverage independently.
2. Inspect the original problem and the formal statement, including all bounds and quantifiers.
   Look for equivalent or renamed targets, existing literature and current activity.
3. Gather the main-branch paths, changed files of relevant PRs in every state, and the
   direct receipt ledger. A PR list alone omits direct submissions. Include original paths
   for renamed files and check attached material separately.
4. Use the earliest observation time across the checks. Keep the ledger range and the
   source revision in your research notes. Refresh the observations before relying on them.

## Top-level fields

| Field | Meaning |
| --- | --- |
| `checked_at` | ISO 8601 timestamp with a UTC offset. Leave it null until the checks are complete. |
| `coverage.main` | Set to true only after verifying the relevant paths on the upstream main branch. |
| `coverage.pulls` | Set to true only after reviewing all applicable PR pages and changed files. |
| `coverage.receipts` | Inclusive pair `[first, last]` for a consecutive range of positive integer receipt IDs. Use null when coverage is unknown. |
| `main` | Array of repository-relative paths. Include every relevant original proof. |
| `pulls` | Array of objects with a positive integer `number` and a `files` array of paths. |
| `receipts` | Array of objects with a positive integer `id` and a single `path`. Include all IDs in the declared interval. |
| `candidates` | Array of the candidate records described below. |

A PR record with no file list, an unconfirmed source, an incomplete interval or a missing
timestamp puts otherwise eligible rows on hold. A repeated receipt counts only once.
Conflicting paths for one ID are an input error. For ledgers with nonconsecutive IDs,
multi-file receipts or ambiguous ranges, retain known conflicts and leave coverage null.
The tool can detect internal gaps. It cannot establish that a supplied interval covers
the entire ledger or that a claimed snapshot is current.

## Candidate fields

| Field | Required value for the shortlist |
| --- | --- |
| `id` | Problem slug, such as `oeis-a123456` or `mo-12345`. A six-digit OEIS number prefixed with A is normalized automatically. |
| `open` | true after checking current problem status |
| `formal` | true after verifying the formal target against the original problem |
| `active` | false after checking claims, ongoing work and equivalent targets |
| `literature_clear` | true after checking for a public resolution |

Use JSON booleans. An unknown flag can be null or omitted. Keep original and equivalent
targets together during manual review. The tool rejects duplicate normalized IDs.
It compares exact, case-sensitive paths of the form `proofs/<slug>.lean`.
A path in `statements/`, a reduction or a file ending in `.R1.H2.lean` does not trigger
an original-proof match. A corresponding active effort can still justify `active: true`.

## V9 scoring for a complete submission

The default `--mode platform` favors full proofs or disproofs deliverable in a single
source file within 512 KiB. This is a screening preference. Check the current rules
for each destination separately. Published credit, points, queue delays, difficulty
and similarity to previous titles have no weight.

| Top-level field | Points | What to check |
| --- | ---: | --- |
| `route` | 30 | Show the final implication, all branches and any remaining hypotheses. A counterexample must refute the original statement. |
| `size` | 25 | Computed from `feasibility` using the table below. |
| `lean` | 20 | Locate the key declaration and test its exact type against the pinned dependencies. |
| `reduction` | 15 | Bound the finite computation or prove a uniform step. Check the largest case, memory, time and certificate growth. |
| `reuse` | 10 | Identify reusable proof code and check the changed definitions and assumptions. |

Use `{"level": 0.5, "evidence": "One stated bound remains to be proved."}` for
a promising step. Use 1 for checked evidence and 0 for no support. Missing ratings
score zero. A positive rating with no supporting text scores zero and puts the row
on hold. The top-level `lean` rating and `feasibility.lean` progress label have
different purposes. `bridge` and `lean_probe` are optional notes. The optional
integer `difficulty` ranges from 0 to 100.

The default order is status, total score, route points, delivery priority, then ID.
A higher score helps choose what to investigate. It does not predict a success
probability. `--mode math` orders by status, mathematical progress, the sum of
the four non-size components, then ID. Both modes show the delivery score.

### Estimate before committing to a port

Use `feasibility.estimated_bytes` and `feasibility.estimate_evidence`. Count
the smallest necessary set of embedded declarations once. Add the proof,
template, license notices, certificates and a margin for untested cases. Exclude
dependencies that the target allows you to import directly. Sample a representative
certificate block before extrapolating. The [import graph](porting.md) can help
identify dependencies. Its total source size is never used as the artifact size.

| Final UTF-8 source size | Band | Points | Action |
| --- | --- | ---: | --- |
| Up to 350 KiB | green | 25 | Prioritize |
| Over 350 through 450 KiB | yellow | 20 | Track size during assembly |
| Over 450 through the ceiling | orange | 10 | Check remaining space before allocating a full run |
| Over the ceiling | red | 0 | Hold unless a measured compression trial is justified |
| Missing size or estimate evidence | unverified | 0 | Supply a measurement or a supported estimate |

One KiB is 1,024 bytes. Exactly 524,288 bytes fits the V9 budget. A tighter known
`limits.direct` takes precedence, even in the green band. Review PR limits separately.
Use `artifact_bytes` only for the actual completed file. This measurement takes
precedence over an estimate. Leave it unset for drafts, partial builds and archives.

For orange estimates supply `margin_evidence` with the tested worst-case allowance or
a concrete compression plan. A plan under `feasibility` looks like this.

```json
{
  "estimated_bytes": 550000,
  "estimate_evidence": "430000 for the proof and mandatory imports, 120000 for the expanded table.",
  "compression": {
    "target_bytes": 470000,
    "evidence": "A checked recurrence replaces the expanded table with 40000 bytes."
  }
}
```

The target must be positive, smaller than the current size and within the ceiling.
An over-budget route with a supported target may be shortlisted for a compression
trial only. It keeps the red band, zero size points and all actual channel blockers.
Inspect `budget.action`, `needs` and the signed `remaining_bytes`. After any edit
measure again, audit the same file and repeat the destination's official checks.
Estimated sizes and compression plans can never supply `measured_fit=true`.

## Route evidence

Run [the route example](../examples/routes.json) with `--mode platform` and
`--mode math`. The first prefers `demo-bridge` because of its tested induction
step and bounded last case. The second prefers `demo-port` because its mathematics
is complete. Neither mode relaxes a conflict or fills in missing coverage.

Supply these fields under a candidate's `feasibility` object.

| Field | Meaning |
| --- | --- |
| `math` | `unknown`, `idea`, `conditional` or `full` in increasing order of mathematical progress |
| `lean` | `unknown`, `partial`, `independent_full` or `locked_full` for the proof in the target project |
| `evidence` | Nonempty description of the source, verified step and remaining gap for any progress or compiler claim |
| `probe` | Optional JSON output of [deps](porting.md). A Lean or Mathlib mismatch suggests testing the affected interface. |
| `tested_locked` | Boolean or null for the result of a small test in the pinned target environment |
| `imports_allowed`, `rules` | Boolean or null for permitted imports, plus the rule revision and date you checked |
| `artifact_bytes` | Measured size of the actual submission file. Leave unknown until it exists. |
| `limits.direct`, `limits.pr` | Positive byte limits per channel. Use `"none"` for a verified absence of a cap or null for missing evidence. |

Both full Lean states require `math=full`. `independent_full` records success outside
the target environment. A locked build and a successful official check are separate
results. The tool checks the consistency of supplied fields. Verify all claims against
the underlying files.

Pinned tests and both delivery channels break ties in platform mode. A failed
locked build or forbidden import puts the direct route on hold. A PR-only size
issue remains visible separately. Math mode retains the warnings. Check
`feasibility.channels` for `blocked`, `unknown` and `preflight_only`. No score
implies official acceptance, permission to submit or priority over another author.

## Interpret the result

- **SKIP** means a known conflict, a closed problem, an unavailable formal target or an
  existing resolution. A matching submission counts even if it was later rejected.
- **HOLD** means evidence is missing, stale or future-dated, or a required size
  or direct-route check is pending in platform mode. There is no known conflict.
- **SHORTLIST** means all supplied checks passed inside the recorded scope.

The default freshness window is 15 minutes. Override it with `--max-age MINUTES`, or use
`--at TIMESTAMP` to replay a historical decision. Avoid treating a replay as a live check.
The JSON output preserves both conflicts and missing evidence. Use `-` to read from stdin.

## Compare completed batches

Run `python3 scripts/scout.py throughput examples/throughput.json --json`. This
[synthetic batch](../examples/throughput.json) contains two checks of one root and
one oversized result. It yields one eligible problem over two million tokens.

Supply `total_tokens` once for the entire batch, including screening, failed
attempts, retries and verification. With unavailable usage omit it or use null.
The report then leaves `per_million_tokens` null. Keep token accounting consistent
when comparing batches.

Each entry in `checks` needs a root `problem` slug and the final `sha256` digest,
the measured `proof_bytes`, `exit_code: 0`, `unchanged: true`, `accepted: true`
and `verdict: "accepted"` from an unmodified official checker.
Set `direct_ready: true` only after checking that the exact file covers the
original statement and meets current direct-submission requirements. Missing
confirmations and artifacts over 524,288 bytes do not count. Normalize equivalent
targets before aggregation. Retried proofs, disproofs and two submission channels
count once per normalized root ID. A subproblem or a local example cannot stand in
for a full result. The command summarizes supplied evidence, without verifying
hashes against files or consulting a service.
