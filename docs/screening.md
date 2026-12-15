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

The optional fields `bridge` and `lean_probe` are short explanations of how to finish
the full argument and what has already been tested in Lean. Within each status, records
with more of these two notes come first, then lower integer `difficulty` (0–100), then
the slug. The notes are user assessments. The ordering makes no probability claim.

## Interpret the result

- **SKIP** means a known conflict, a closed problem, an unavailable formal target or an
  existing resolution. A matching submission counts even if it was later rejected.
- **HOLD** means there is missing, stale or future-dated evidence and no known conflict.
- **SHORTLIST** means all supplied checks passed inside the recorded scope.

The default freshness window is 15 minutes. Override it with `--max-age MINUTES`, or use
`--at TIMESTAMP` to replay a historical decision. Avoid treating a replay as a live check.
The JSON output preserves both conflicts and missing evidence. Use `-` to read from stdin.
