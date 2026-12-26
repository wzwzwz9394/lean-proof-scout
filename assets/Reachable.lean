import Lean

/-! Traverse an imported declaration in a trusted, locally compiled environment.
    stdout is a two-column manifest of reachable constants and their defining modules.
    Elaboration may require additional imports. -/
open Lean

private def directUses (c : ConstantInfo) : Array Name :=
  let base := c.type.getUsedConstants
  match c with
  | .defnInfo f => base ++ f.value.getUsedConstants
  | .opaqueInfo f => base ++ f.value.getUsedConstants
  | .thmInfo f => base ++ f.value.getUsedConstants
  | .inductInfo f => base ++ f.ctors.toArray ++ f.all.toArray
  | .recInfo f => f.rules.foldl (fun a r => a ++ r.rhs.getUsedConstants) base
  | _ => base

private def walk (env : Environment) (root : Name) : IO Unit := do
  let stdout ← IO.getStdout
  let mut rows : Array (Name × Name) := #[]
  let mut todo := #[root]
  let mut seen : NameSet := {}
  let mut axioms : NameSet := {}
  let allowed := #["propext".toName, "Classical.choice".toName, "Quot.sound".toName]
  while !todo.isEmpty do
    let name := todo.back!
    todo := todo.pop
    if seen.contains name then continue
    seen := seen.insert name
    let some info := env.checked.get.find? name
      | throw <| IO.userError s!"missing declaration {name}"
    let some idx := env.getModuleIdxFor? name
      | throw <| IO.userError s!"missing module for {name}"
    if info.isUnsafe then throw <| IO.userError s!"unsafe declaration {name}"
    if info matches .axiomInfo _ then
      unless allowed.contains name do throw <| IO.userError s!"unexpected axiom {name}"
      axioms := axioms.insert name
    let modName := env.header.moduleNames[idx.toNat]!
    rows := rows.push (name, modName)
    for dep in directUses info do
      unless seen.contains dep do todo := todo.push dep
  -- Keep partial evidence off stdout if a dependency fails validation.
  for (name, modName) in rows do
    stdout.putStrLn s!"{name}\t{modName}"
  IO.eprintln s!"root={root} declarations={rows.size} axioms={axioms.toArray}"

def main (args : List String) : IO Unit := do
  let [entry, decl] := args
    | throw <| IO.userError "usage: lean --run Reachable.lean MODULE DECLARATION"
  initSearchPath (← findSysroot (← IO.appPath).toString)
  let env ← importModules #[{ module := entry.toName }] {} (trustLevel := 0) (level := .private)
  walk env decl.toName
