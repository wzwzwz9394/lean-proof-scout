import Std

/-! Every postage amount from eight onward can be made with stamps of value three and five. -/

namespace Postage

/-- Seven cannot be made with either stamp value or their combinations. -/
theorem seven : ¬ ∃ a b : Nat, 7 = 3 * a + 5 * b := by
  rintro ⟨a, b, h⟩
  omega

/-- The amounts 8, 9 and 10 start the three residue classes modulo 3. -/
theorem cover : ∀ n : Nat, 8 ≤ n → ∃ a b : Nat, n = 3 * a + 5 * b := by
  intro n
  induction n using Nat.strongRecOn with
  | ind n ih =>
    intro hn
    by_cases h : n < 11
    · have first : n = 8 ∨ n = 9 ∨ n = 10 := by omega
      rcases first with rfl | rfl | rfl
      · exact ⟨1, 1, rfl⟩
      · exact ⟨3, 0, rfl⟩
      · exact ⟨0, 2, rfl⟩
    · obtain ⟨a, b, ha⟩ := ih (n - 3) (by omega) (by omega)
      exact ⟨a + 1, b, by omega⟩

end Postage
