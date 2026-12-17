"""Regression tests against the actual Lean executable, including failed proofs."""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from audit import AuditError, audit, decode_report  # noqa: E402


class ReportTests(unittest.TestCase):
    def test_missing_mismatched_or_ambiguous(self):
        message = json.dumps({"severity": "information", "data":
                              'SCOUT_RESULT {"theorem":"x","axioms":[]}'})
        for bad in ("", message, message + "\n" + message):
            with self.assertRaises(AuditError):
                decode_report(bad, "y")

    def test_invalid_name(self):
        with self.assertRaises(ValueError):
            audit(Path("unused"), "x\n#eval 1", Path("unused"), "lean", 10)


@unittest.skipUnless(shutil.which("lean"), "Lean is missing from PATH")
class LeanTests(unittest.TestCase):
    def run_proof(self, source, expected="True", target="result"):
        with TemporaryDirectory(prefix="test with spaces ") as temp:
            proof = Path(temp) / "Test.lean"
            goal = Path(temp) / "Expected.goal"
            proof.write_text(source + "\n", encoding="utf-8")
            goal.write_text(expected + "\n", encoding="utf-8")
            return audit(proof, target, goal, "lean", 60)

    def test_postage_cli_from_another_directory(self):
        proof = ROOT / "examples/Postage.lean"
        goal = ROOT / "examples/Postage.goal"
        with TemporaryDirectory() as tmp:
            command = [sys.executable, str(ROOT / "scripts/scout.py"), "audit", str(proof),
                       "Postage.cover", "--expect", str(goal), "--json"]
            result = subprocess.run(command, cwd=tmp, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["status"], "pass")
            self.assertEqual(report["source_sha256"], hashlib.sha256(proof.read_bytes()).hexdigest())
            self.assertEqual(report["goal_sha256"], hashlib.sha256(goal.read_bytes()).hexdigest())
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_transitive_sorry(self):
        report = self.run_proof("theorem helper : True := by sorry\ntheorem result : True := helper")
        self.assertEqual(report["status"], "fail")
        self.assertIn("sorryAx", report["rejected_axioms"])

    def test_extra_axiom(self):
        report = self.run_proof("axiom premise : True\ntheorem result : True := premise")
        self.assertEqual(report["rejected_axioms"], ["premise"])

    def test_weaker_statement(self):
        with self.assertRaisesRegex(AuditError, "statement mismatch"):
            self.run_proof("theorem result (h : True) : True := h")

    def test_unresolved_goal(self):
        with self.assertRaises(AuditError):
            self.run_proof("theorem result : True := trivial", "_")

    def test_placeholder_in_expected_proposition(self):
        goal = "((fun _ : True => True) (by sorry))"
        with self.assertRaisesRegex(AuditError, "contains a placeholder"):
            self.run_proof("theorem result : True := trivial", goal)

    def test_imported_theorem(self):
        with self.assertRaisesRegex(AuditError, "imported from another module"):
            self.run_proof("import Std", "∀ n : Nat, n + 0 = n", "Nat.add_zero")

    def test_def_instead_of_theorem(self):
        with self.assertRaisesRegex(AuditError, "no exported theorem"):
            self.run_proof("def result : True := trivial")

    def test_invalid_proof(self):
        with self.assertRaises(AuditError):
            self.run_proof("theorem result : False := by exact True.intro", "False")

    def test_comments_are_not_axioms(self):
        report = self.run_proof("-- sorry\ntheorem result : True := trivial")
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["axioms"], [])


if __name__ == "__main__":
    unittest.main()
