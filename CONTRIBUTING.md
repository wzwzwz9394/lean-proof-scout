# Contributing

A useful report includes a minimal reproducible input, the exact command, the Python and
Lean versions, the expected result and the observed output. Prefer synthetic snapshots.
Remove private paths, unpublished proofs, contact details and credentials.

For a screening change, add a test showing how incomplete evidence is handled. For an
audit change, include a valid proof and a failing proof that differs in one meaningful
way. Keep the Python runtime dependency-free. Use only material you can share under
the project license, credit reused work and link to upstream examples when possible.

Run from the repository root with Lean 4.33.1 on your path.

```sh
lean --version
python3 -B -m unittest discover -s tests -v
```

State which tests ran and whether any were skipped. Keep pull requests focused.
