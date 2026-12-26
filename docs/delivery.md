# Comparing a proof with saved submission records

A local check, a receipt, a PR check and a file on main can each refer to different
versions. Start from the exact bytes you audited. The following example uses
synthetic records and needs only Python 3.9 or newer.

```sh
python3 scripts/scout.py trace examples/Postage.lean --path proofs/demo-cover.lean \
  --receipt examples/Postage.receipt.json --pr-files examples/Postage.files.json \
  --limit-kib 512 --json
```

The file is 856 bytes with LF line endings. The result is `consistent` even though the
receipt is still `queued`. Adding a space changes both hashes. A file may still pass
Lean after that change, but the old receipt identifies different bytes.

## Inputs

Use the exact repository path, including a step suffix if applicable. All comparisons
are optional. With just a source and `--path`, the command computes the raw SHA-256
and the SHA-1 Git blob ID, including Git's blob header. Files are read as bytes.
No Git filters, line-ending conversions, network requests or Lean commands run.

| Option | Evidence to save |
| --- | --- |
| `--receipt FILE` | [Normalized example](../examples/Postage.receipt.json) with positive integer `seq`, `path`, `gitBlob`, `sha256` and optional `state`. A public LTS `/r/<seq>` JSON record with an `r1` ledger line also works. |
| `--pr-files FILE` | [Example](../examples/Postage.files.json) using the GitHub pull request files array. Include all pages in a single flat array. The exact `filename` must identify one present file. Its `sha` is a blob ID. |
| `--main FILE` | A local copy of the upstream file at that path and a known revision. Record the revision separately. |
| `--head SHA --run FILE` | Current PR head commit and one GitHub Actions run object with `head_sha`, `status` and `conclusion`. Use the full 40-digit commit IDs. |
| `--limit-kib N` | Optional positive size cap, with 1 KiB equal to 1,024 bytes. Negative margin means the file is too large. Check the target's current allowance. |

For example, suppose an earlier version passed. Its saved workflow record looks like this.

```json
{"head_sha":"1111111111111111111111111111111111111111","status":"completed","conclusion":"success"}
```

Save it to `local/run.json` and supply the **new** head.

```sh
python3 scripts/scout.py trace examples/Postage.lean --path proofs/demo-cover.lean \
  --pr-files examples/Postage.files.json --run local/run.json \
  --head 2222222222222222222222222222222222222222
```

The report flags a stale workflow and exits 1 even when the PR blob matches the source.
The file list and head must come from the same PR revision. Recheck the head after
collecting the files. Verify the run's repository, event and job independently.

## Interpreting the result

| Exit | Meaning |
| --- | --- |
| 0 | `local` for a fingerprint alone or `consistent` for the supplied comparisons with no flagged issues. |
| 1 | `review` for mismatched evidence, excessive size, a rejected receipt, a stale run or a run without a successful completion. Read each issue. |
| 2 | Input error, such as ambiguous JSON, malformed hashes, inconsistent receipt fields or missing files. |

An omitted source stays unchecked. A run-only comparison checks the commit IDs and
reported workflow state. It cannot bind the local file to that commit without
additional file evidence. The command does not verify receipt signatures, reconstruct
ledger history or infer a Lean verdict from a successful workflow. Inspect the exact
job log and check public credit separately.

## An incomplete GitHub tree

With `--head` and `--run`, add `--job-log FILE` for a saved checker log from that
same attempt. Scout checks diagnostic lines only for a completed run at the supplied
head. A matching incomplete-tree fault adds `incomplete_tree_no_verdict` to the run
and flags it for review. A copied shell command mentioning that message is ignored.
Verify the log's provenance and look for a later verdict or a separate direct receipt.
The tool never retries a workflow or updates a PR.

## Two cases worth distinguishing

- A [proof PR](https://github.com/lefttosolve2/open-math-agents/pull/324562) and a
  [direct receipt](https://lefttosolve.com/r/110844) for A074766 used different
  compression levels. Check each artifact against its own record and size limit.
- An older job can fail even when a later version succeeds. For A397051, compare the
  [PR history](https://github.com/lefttosolve2/open-math-agents/pull/323809/commits)
  with the [workflow for the updated commit](https://github.com/lefttosolve2/open-math-agents/actions/runs/50586979332).
  A runner shutdown calls for checking the logs and other delivery channels before
  deciding whether to retry.

Keep real records in an untracked directory. Share hashes and public links as needed.
Redact credentials and private paths from any report before sharing.
