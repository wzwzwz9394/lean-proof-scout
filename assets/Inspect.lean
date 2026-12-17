import Lean
import ScoutInput

/-! Check each expected proposition separately against the same compiled module. -/

open Lean Elab Command

private def inspectGoal (name : Name) (expected : String) : CommandElabM (Array Name) := do
  let env ← getEnv
  let some (.thmInfo thm) := env.find? name
    | throwError "no exported theorem named {name}"
  let some origin := env.getModuleIdxFor? name
    | throwError "missing origin for {name}"
  unless env.getModuleIdx? `ScoutInput == some origin do
    throwError "{name} was imported from another module"
  -- Parse a single term so a broken goal cannot consume the next check.
  let wanted ← match Parser.runParserCategory env `term expected with
    | .ok term => pure term
    | .error reason => throwError "expected one Lean proposition for {name}\n{reason}"
  liftTermElabM <| Term.withoutErrToSorry do
    let goal ← Term.elabType wanted
    Term.synthesizeSyntheticMVarsNoPostponing
    let goal ← instantiateMVars goal
    if goal.hasMVar then
      throwError "the expected proposition contains unresolved variables"
    if goal.hasSorry then
      throwError "the expected proposition contains a placeholder"
    unless ← Meta.isProp goal do
      throwError "the expected type must be a proposition"
    unless ← Meta.isDefEq thm.type goal do
      throwError "statement mismatch for {name}\nexpected {goal}\nfound {thm.type}"
  Lean.collectAxioms name

elab "#scout_check " label:str " against " wanted:str : command => do
  let name := label.getString.toName
  let result ← try
    let deps ← inspectGoal name wanted.getString
    pure <| Json.mkObj [
      ("theorem", toJson name.toString),
      ("axioms", toJson (deps.map fun dep ↦ dep.toString))]
  catch ex =>
    if ex.isInterrupt then throw ex
    let message ← ex.toMessageData.toString
    pure <| Json.mkObj [("theorem", toJson name.toString), ("error", toJson message)]
  logInfo m!"SCOUT_RESULT {result.compress}"
