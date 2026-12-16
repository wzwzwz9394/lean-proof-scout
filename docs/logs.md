# Reviewing saved Lean output

Use `summarize` to see what an earlier run recorded. This command never invokes Lean,
loads a module or follows a path printed inside a log. A minimal input contains
one process exit record and at least one plain-text `#print axioms` result.

```text
Exit 0
'Postage.cover' depends on axioms: [propext, Quot.sound]
```

To reproduce [this example](../examples/Postage.log), run the following from the repository
root with Lean on your path. The script prints the exit code of the same process that
checks the proof. It leaves the example source unchanged.

```sh
python3 - <<'PY'
from pathlib import Path
import subprocess

source = Path("examples/Postage.lean").read_text(encoding="utf-8")
result = subprocess.run(["lean", "--stdin"], text=True, capture_output=True,
                        input=source + "\n#print axioms Postage.cover\n")
print("Exit", result.returncode)
print(result.stdout, end="")
print(result.stderr, end="")
raise SystemExit(result.returncode)
PY
```

## Review multiple cases

Use a dedicated batch directory. Place a file named `Lean.log` inside each case folder.
Every visible, immediate subdirectory counts as one case. A missing file will be flagged.
An absent directory can be detected by checking the expected number of cases.

```text
local/run/
  case-a/Lean.log
  case-b/Lean.log
```

```sh
python3 scripts/scout.py summarize local/run --expect-logs 2 --json
python3 scripts/scout.py summarize local/run --require Example.final
```

Each `--require NAME` must appear in **every** case. Repeat the flag for multiple
obligations. You can also supply one log directly when cases use different names.
The summary counts distinct names within each log, including flagged declarations.
The same name in two separate cases counts twice. A repeated name in one log is
flagged and its dependencies are combined.

## Read the result

- **RECORDED (0)** means the supplied log records were consistent with the requested
  checks. A successful run alone does not establish any particular statement.
- **REVIEW (1)** means the expected count differs or a case needs attention. Examples
  include a missing declaration, a nonzero exit, a repeated exit line, an unknown line,
  invalid UTF-8 or an axiom outside the [allowlist](../README.md#what-the-audit-checks).
- **Input error (2)** covers invalid paths, an empty batch or invalid options.

The parser accepts one-line axiom lists and the form
`'Example.step' does not depend on any axioms`. Include the actual exit status as
`Exit N`. The line `Local auxiliary results only.` marks a case as auxiliary. Without
it, scope remains unspecified. Optional metadata include a Lean version banner,
`Original statement git blob` followed by a 40-digit hex ID, and SHA-256 file listings.
The parser recognizes these lines without validating their claims. For this format,
use plain text, one declaration per line, without terminal colors or names containing spaces.

JSON reports contain case labels, declaration names, dependencies and a SHA-256
digest of each readable log. Keep private reports local. A log can be incomplete or
edited. To check a theorem against an independent proposition, run
[`audit`](../README.md#what-the-audit-checks) on the trusted source. Use the project's
official checker separately when you need a submission verdict.
