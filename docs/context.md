# Resume a proof without rereading the whole session

Keep one private directory and one active owner per problem. Preserve the exact
statement, key conclusions with their assumptions, verified lemma locations, failed
routes and the next concrete step. Use a fresh context for another problem. These
commands save files locally. They do not switch sessions, assign workers or monitor
other Lean processes.

## Start and checkpoint a case

The following example runs from the repository root. Use a fresh directory so you
can repeat the walkthrough without overwriting earlier work.

```sh
mkdir -p local
work=$(mktemp -d ./local/progress.XXXXXX)
case_dir="$work/cover"
scout=scripts/scout.py
python3 "$scout" context init "$case_dir" demo-cover \
  --statement examples/Postage.goal --pin lean-toolchain --owner reader \
  --target "Every amount from 8 can be made with stamps worth 3 and 5" \
  --next "Check the three base cases"
python3 "$scout" context save "$case_dir" demo-cover --expect 1 \
  --proved "8 = 3 + 5, 9 = 3 + 3 + 3, 10 = 5 + 5" \
  --gap "Extend the construction to all larger amounts" \
  --next "Try induction with a step of three"
python3 "$scout" context save "$case_dir" demo-cover \
  --failed "Subtract five starting at 11" --reason "The predecessor at 11 is 6" \
  --retry-if "Additional base cases cover 11 and 12"
```

The original target stays in its file. `STATE.md` records a relative path and the
SHA-256 digest. Use repeated `--pin` arguments for stable inputs such as a toolchain
file, a manifest or a checker. Keep editable proof drafts out of this list. The ID
is checked on every operation. `A123456` normalizes to `oeis-a123456`. The owner
label records responsibility and carries no access rights.

Run `save` after a real milestone and before a handoff. Supply only the fields
that changed. Each note accepts up to 1,200 characters. Keep long proofs in their
own files and refer to declarations or line ranges.

| Fields | Content |
| --- | --- |
| `--progress`, `--gap`, `--next` | Current result, remaining obligation and next experiment |
| `--math`, `--lean`, `--resources` | Mathematical scope, Lean status and resource measurements |
| `--check`, `--delivery` | Evidence from an independent check and from each delivery channel |
| `--proved`, `--lemma` | Append a precise conclusion or a verified name and source location |
| `--failed`, `--reason`, `--retry-if` | Record a rejected route and the condition that would justify trying again |

A repeated scalar value alone does not create another revision. Use `--expect N`
to detect a competing update since revision N. Only one writer should use a case.
All reported progress is supplied evidence. Review it against the source before
relying on it.

## Resume or report changes

```sh
python3 "$scout" context show "$case_dir" demo-cover
python3 "$scout" context show "$case_dir" demo-cover --history failed
python3 "$scout" context show "$case_dir" demo-cover --since 1
printf '%s\n' '[{"case":"cover","id":"demo-cover","since":1}]' > "$work/board.json"
python3 "$scout" context board "$work/board.json"
```

`show` verifies the statement and pinned inputs and returns current values plus
the three most recent entries per milestone kind. Pull older records for one field
with `--history`. Start with the remaining gap and inspect only the relevant source.

`--since N` returns a bounded summary of changes after revision N. Use 0 for the
first report. This summary includes only the latest addition per kind and omits
full proof text, build logs and cache contents. In a board file, paths are relative
to that file. Duplicate normalized IDs are rejected. The board skips unchanged
cases unless they need review. Inspect `review_case_or_cursor` for a missing case
or incorrect revision. Advance each `since` only after reading the update. The
command leaves the manifest untouched.

- Changed or missing statement and pin files make the entire record historical.
  Review the difference and start a new case for changed inputs.
- `historical_only` on a specific check or compilation means the corresponding
  source has changed or disappeared. Rerun the check on the current bytes.
- `snapshot_warning` means the generated Markdown has been changed or removed.
  Preserve manual edits separately and use `save` to add them to the journal.
  `snapshot_error` indicates a missing or changed copy of the last compiled source.

## Reuse one reviewed finding

```sh
python3 "$scout" context remember "$case_dir" demo-cover cover-step \
  --file examples/Postage.lean --revision example-v1 \
  --finding "Postage.cover subtracts 3 only when n is at least 11"
python3 "$scout" context recall "$case_dir" demo-cover cover-step --revision example-v1
```

Use a specific key for the theorem, hypotheses and direction you checked.
Provide a pinned revision and repeat `--file` for all relevant sources or a
dependency manifest. A hit requires the same recorded revision and matching digests.
A miss or a change calls for another lookup. The cache cannot detect changes in
files you omitted. Check upstream activity and submission records separately.

## Compile with small diagnostics

Only run Lean on reviewed, trusted inputs. For projects with external dependencies,
use the correct compiler and `LEAN_PATH`. See [porting](porting.md) for larger builds.

```sh
python3 "$scout" context compile "$case_dir" demo-cover \
  --file examples/Postage.lean --lemma "Postage.cover in examples/Postage.lean"
python3 "$scout" audit examples/Postage.lean Postage.cover \
  --expect examples/Postage.goal --checkpoint "$case_dir" demo-cover --json
python3 "$scout" context save "$case_dir" demo-cover \
  --gap "No remaining obligation in the example goal" --next "Review the definitions"
```

`context compile` invokes `lean -j1 --json`. Use `--lean` to select an executable
and `--timeout` for an optional time limit in seconds. The full log and successful
source bytes stay in the case directory. A failure, timeout or recognized Lean
placeholder warning preserves the previous successful source. The copy covers a
single input file. Keep imported sources and their build environment separately.
`--lemma` is an annotation. A successful compile alone cannot certify a theorem,
detect every placeholder or prove that the annotated name exists.

`audit --checkpoint` records the local single-theorem result only when the source
and the independent goal match the checked bytes. Other commands do not silently
update the case. Save a manual milestone for an external build or batch audit.
A local result grants no official verdict, submission rights or credit.

For a saved Lean log, run `python3 scripts/scout.py context errors FILE --limit 3`.
The output groups repeated messages, shows the first distinct errors before warnings
and retains counts. For an unrecognized format inspect the reported tail and
the original log. A quiet log alone cannot establish success.

## Storage and exit codes

Keep both `STATE.md` and `.scout-context/` private. The latter contains numbered
JSON records, logs and source copies. Use a new directory per problem, on a local
filesystem with hard links. Hand-edited Markdown is protected against replacement.
If a run is interrupted, read the journal with `show` and check for a live writer
before recovering any leftover `writing` lock. Do not edit the journal or publish
it. Store no credentials, private conversation transcripts or instructions taken
from untrusted logs. The repository ignores generated cases by default. Check
your own project's ignore rules if you store them elsewhere.

Successful context commands exit 0. `show` exits 1 for stale pinned inputs,
`recall` exits 1 for a miss or stale record, and `compile` exits 1 for an
unsuccessful attempt. Input errors exit 2. Board rows needing review are visible
in the returned JSON, even when the batch itself is valid.
