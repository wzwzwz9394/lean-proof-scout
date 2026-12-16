# Four review questions from merged Lean contributions

These public pull requests were submitted by [wzwzwz9394](https://github.com/wzwzwz9394)
to [Open Math Agents](https://github.com/lefttosolve2/open-math-agents) before Lean Proof
Scout was packaged. The descriptions summarize the PR authors' reports. Follow the links
for the original proofs, credits and review history. A merged PR establishes its repository
status only. No historical proof is bundled or claimed as a benchmark run.

## A062693 · Does the classification work in both directions?

[PR #284842](https://github.com/lefttosolve2/open-math-agents/pull/284842) · [Lean file](https://github.com/lefttosolve2/open-math-agents/blob/2c92bbb537d152da6ec6ccf0ff0b8423f37a58f6/proofs/oeis-a062693.lean)

The [formal statement](https://github.com/lefttosolve2/open-math-agents/blob/2c92bbb537d152da6ec6ccf0ff0b8423f37a58f6/statements/oeis-a062693.lean)
asks whether a list of 35 numbers contains exactly the squarefree parameters from
1 through 20,366 whose associated elliptic curves have rank three. Checking the 35
entries covers just one implication. For the converse, the proof describes a sieve
leaving 594 candidates. Two tests eliminate 529 and 49 respectively. That still
leaves 16 cases requiring further descent.

**Reusable check.** Track the two implications separately. When the proof uses an
exception list, check that every exceptional parameter reaches a proved branch.
After checking the named lemmas, compare the final theorem with the full equivalence,
including the endpoints. A count of auxiliary lemmas cannot establish coverage.

## A276517 · Where does the infinite argument begin?

[PR #282775](https://github.com/lefttosolve2/open-math-agents/pull/282775) · [Lean file](https://github.com/lefttosolve2/open-math-agents/blob/09cfed3e7d491c14b7d4d11de9120709458acf01/proofs/oeis-a276517.lean)

The claim concerns indices strictly greater than 7,169. The proof splits off a finite
calculation through 36,000,000 and uses an analytic argument above that point. A review
can start with three indices, 7,170, 36,000,000 and 36,000,001. The first enters the
finite calculation, the second ends it and the third must enter the tail theorem.

**Reusable check.** List the inclusive endpoints for every block. Prove adjacent blocks
meet and verify the first applicable index of the theorem for the unbounded tail.
The [postage example](../examples/Postage.lean) provides a small exercise in boundary coverage.

## A399861 · What happens inside the last block?

[PR #276618](https://github.com/lefttosolve2/open-math-agents/pull/276618) · [Lean file](https://github.com/lefttosolve2/open-math-agents/blob/a71757c3428142ce2d125ddf1466d3a26909c726/proofs/oeis-a399861.lean)

The signs in a recurrence come from binary digits of successive primes. A prefix of the
stream can end halfway through a prime. A bound at complete prime boundaries alone leaves
the intermediate positions unresolved.

**Reusable check.** Decompose an arbitrary prefix into whole blocks and a remainder.
Prove the remainder bound uniformly before passing to a limit. Preserve the order of the
two starting values when translating the problem into Lean.

## A160766 · What would force a jump?

[PR #275551](https://github.com/lefttosolve2/open-math-agents/pull/275551) · [Lean file](https://github.com/lefttosolve2/open-math-agents/blob/6b9f834ef417ce47cd624762644650ff78ce39e8/proofs/oeis-a160766.lean)

A witness at length 73 extends to 206 symbols. The other part of the proof rules out a
length of 205 from every permitted 72-symbol seed. A long example alone would leave the
previous maximum unknown.

**Reusable check.** Write the existential lower bound and the universal exclusion
separately. Use the original definitions on both sides, then relate the two bounds to
the proposed jump list. If either part is missing, report only the part established.
