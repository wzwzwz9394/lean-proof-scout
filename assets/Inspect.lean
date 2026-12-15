import Lean
import ScoutInput

/-! Read the exported theorem from a fresh module, then check the supplied proposition. -/

open Lean Elab Command

elab "#scout_check " label:str " against " wanted:term : command => do
  let env ← getEnv
  let name := label.getString.toName
  let some (.thmInfo thm) := env.find? name
    | throwError "no exported theorem named {name}"
  let some origin := env.getModuleIdxFor? name
    | throwError "missing origin for {name}"
  unless env.getModuleIdx? `ScoutInput == some origin do
    throwError "{name} was imported from another module"
  liftTermElabM do
    let goal ← Term.elabType wanted
    Term.synthesizeSyntheticMVarsNoPostponing
    let goal ← instantiateMVars goal
    if goal.hasMVar then
      throwError "the expected proposition contains unresolved variables"
    unless ← Meta.isProp goal do
      throwError "the expected type must be a proposition"
    unless ← Meta.isDefEq thm.type goal do
      throwError "statement mismatch for {name}\nexpected {goal}\nfound {thm.type}"
  let deps ← Lean.collectAxioms name
  let result := Json.mkObj [
    ("theorem", toJson name.toString),
    ("axioms", toJson (deps.map fun dep ↦ dep.toString))]
  logInfo m!"SCOUT_RESULT {result.compress}"
