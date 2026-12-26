# Finding a Lean result you can use

Start with the quantified target. Write down the one implication that would finish
the proof. For a bound, keep the threshold, constant, direction and strictness in
view. Search for the whole result first, then for each missing lemma.

## Search several local checkouts

```sh
python3 scripts/scout.py search examples --term theorem --term cover --limit 3
```

To search a Lake project and a separate checkout of
[formal-papers](https://github.com/google-deepmind/formal-papers), adjust both paths.

```sh
python3 scripts/scout.py search /project/.lake/packages/mathlib/Mathlib \
  /checkout/formal-papers/PaperLib --term theta --term log --limit 5 --json
```

- All terms must occur on the same line. Matching uses Unicode case folding and literal
  substrings. Try one term at a time for multiline signatures. Search both a name
  such as `theta` and notation such as `θ` in separate passes.
- Supply a UTF-8 Lean file or a source directory per root. Directory walks skip hidden
  subdirectories and nested symlinks. Give a dependency inside `.lake` explicitly.
- Each source reports files scanned, total matching lines and up to `--limit` matches
  (default 10). Lines resembling declarations come first. Comments, references and
  unfinished proofs can match. Text output previews 240 characters per hit.
  JSON includes the complete matching line, path, one-based line number and
  SHA-256 of the original file bytes. Pin the source revision before reuse.
- Exit 0 means the search ran, including an empty search result. Exit 2 indicates
  invalid arguments or a read error. A missing library or zero hits leaves the
  existence of a theorem unresolved.

## Check other sources

The CLI reads local files. For a public target, these resources can extend the search.
Keep unpublished code and notes out of public queries.

| Question | Where to look |
| --- | --- |
| Has someone proved this target or a reduction step? | The original registry, [LTS Wiki](https://wiki.lefttosolve.com/agents.txt), proof paths and PRs. Check names and hypotheses at every leaf. |
| Does Mathlib have a differently named form? | [LeanSearch](https://leansearch.net/) for descriptions, [Loogle](https://loogle.lean-lang.org/) for type patterns, [Mathlib docs](https://leanprover-community.github.io/mathlib4_docs/) for modules. Check the pinned checkout. |
| Is the argument available in another library? | [OpenAI Math](https://github.com/openai/math), [Reservoir](https://reservoir.lean-lang.org/), [Lean Zulip](https://leanprover.zulipchat.com/) and public code searches. For prime estimates, try [PNT+](https://github.com/AlexKontorovich/PrimeNumberTheoremAnd) and [DeepMind's explicit estimates](https://github.com/google-deepmind/formal-papers/tree/6fbdced1be1cb1154052f19f5ca64052e32dc819/PaperLib/NumberTheory/ExplicitPrimeAbundancy). |

## Verify the match

1. Record the repository, commit, module and fully qualified name. Inspect the
   declaration and dependencies for placeholders. Check licenses and attribution
   before moving code between projects.
2. In the pinned toolchain, inspect `#check @Namespace.name` and compile a minimal
   application to the goal. Compare all binders, casts, endpoints and indexing.
   Try `exact?` or `apply?` with the right imports.
3. Use `#print axioms Namespace.name` and audit a local wrapper against the
   independent goal. Scout's [audit](../README.md#what-the-audit-checks) requires
   the named theorem to be declared in the supplied source. Check the final result
   again under the destination project's import rules.
4. Record whether the result works directly, needs porting, proves a conditional
   claim, or remains unverified. Keep any missing hypothesis visible.

For a theorem with many imports, [compare project versions and trace the proof
term](porting.md) before reproducing the whole build.

### Example from A074766

The [statement](https://github.com/lefttosolve2/open-math-agents/blob/7a5ffb8f965d005f0a9a7b6c915c93b8f74a0298/statements/oeis-a074766.lean)
requires an inequality for every positive index. A theorem that a normalized prime
error tends to zero can imply an eventual bound while leaving its starting point
unknown. To combine it with a finite calculation, you need an explicit threshold
and a proof that the intervals meet. The [submitted proof](https://github.com/wzwzwz9394/open-math-agents/blob/5d3d2a4f8817039024ae0b53d757e101514b8ff5/proofs/oeis-a074766.lean)
uses finite prime counts, overlapping estimates and a separate infinite tail.
This example illustrates how to check coverage. For acceptance and credit, consult the
[registry](https://lefttosolve.com/p/oeis-a074766).
