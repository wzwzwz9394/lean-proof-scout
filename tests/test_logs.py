"""Exercise log summaries independently of any private project files."""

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
from logs import summarize  # noqa: E402

STEP = "'Example.step' does not depend on any axioms\n"
END = "'Example.final' depends on axioms: [Classical.choice, propext, Quot.sound]\n"


class SummaryTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def log(self, case, content):
        path = self.root / case / "Lean.log"
        path.parent.mkdir()
        path.write_text(content, encoding="utf-8")
        return path

    def run_cli(self, *args):
        cmd = [sys.executable, str(ROOT / "scripts/scout.py"), "summarize", *args, "--json"]
        result = subprocess.run(cmd, cwd=self.root, text=True, capture_output=True)
        return result.returncode, json.loads(result.stdout)

    def test_batch_retains_auxiliary_scope(self):
        header = ("Lean (version 4.33.1, Release)\nOriginal statement git blob " + "a" * 40
                  + "\nLocal auxiliary results only.\n" + "0" * 64 + "  Example.lean\n")
        p = self.log("a", header + "Exit 0\n" + STEP)
        self.log("b", STEP + END + "Exit 0\n")
        result = summarize(self.root, expect_logs=2)
        self.assertEqual(result["status"], "recorded")
        self.assertEqual(result["cases"], 2)
        self.assertEqual(result["auxiliary_cases"], 1)
        self.assertEqual(result["declarations"], 3)
        self.assertEqual(result["logs"][0]["sha256"], hashlib.sha256(p.read_bytes()).hexdigest())
        self.assertNotIn(str(self.root), json.dumps(result))

    def test_required_per_case(self):
        self.log("a", "Exit 0\n" + STEP)
        self.log("b", "Exit 0\n" + STEP + END)
        code, result = self.run_cli(".", "--require", "Example.step", "--require", "Example.final")
        self.assertEqual(code, 1)
        self.assertEqual(result["flagged_cases"], 1)
        self.assertIn("missing required declaration Example.final", result["logs"][0]["issues"])
        self.assertFalse(result["logs"][1]["issues"])

    def test_rejected_axioms_survive_duplicate(self):
        self.log("a", "Exit 0\n'Example.step' depends on axioms: [sorryAx, Extra]\n" + STEP)
        doc = summarize(self.root)
        self.assertEqual(doc["status"], "review")
        self.assertEqual(doc["declarations"], 1)
        self.assertEqual(doc["logs"][0]["declarations"][0]["axioms"], ["Extra", "sorryAx"])
        self.assertEqual(len(doc["logs"][0]["issues"]), 2)

    def test_incomplete_or_failed_log(self):
        for i, content in enumerate((STEP, "Exit 0\n", STEP + "Exit 1\n", STEP + "Exit 0\nExit 0\n",
                                     "Exit 0\nerror: build failed\n" + END,
                                     "Exit 0\n'other' depends on axioms: [propext,]\n" + END,
                                     "Exit 0\n'other' depends on axioms: [propext\n" + END)):
            with self.subTest(content=content):
                p = self.log(str(i), content)
                self.assertEqual(summarize(p)["status"], "review")

    def test_missing_and_unreadable_cases(self):
        (self.root / "missing").mkdir()
        self.log("binary", "").write_bytes(b"\xff")
        self.log("good", "Exit 0\n" + END)
        result = summarize(self.root)
        self.assertEqual(result["flagged_cases"], 2)
        self.assertEqual(result["cases"], 3)
        self.assertEqual(result["declarations"], 1)

    def test_existing_subset_does_not_cover_requested_count(self):
        self.log("a", "Exit 0\n" + STEP)
        code, result = self.run_cli(".", "--expect-logs", "2")
        self.assertEqual(code, 1)
        self.assertEqual(result["issues"], ["expected 2 cases, found 1"])

    def test_invalid_input(self):
        for args in [(".",), ("missing",), (".", "--expect-logs", "0"), (".", "--require", "a b")]:
            with self.subTest(args=args):
                self.assertEqual(self.run_cli(*args)[0], 2)

    def test_symlinks_do_not_duplicate_cases(self):
        p = self.log("a", "Exit 0\n" + END)
        try:
            (self.root / "alias").symlink_to(p.parent, target_is_directory=True)
        except OSError:
            self.skipTest("symbolic links are unavailable")
        with self.assertRaises(ValueError):
            summarize(self.root)

    def test_saved_example(self):
        example = str(ROOT / "examples/Postage.log")
        code, report = self.run_cli(example, "--require", "Postage.cover")
        self.assertEqual(code, 0)
        self.assertEqual(report["logs"][0]["declarations"], [
            {"name": "Postage.cover", "axioms": ["Quot.sound", "propext"]}])

    @unittest.skipUnless(shutil.which("lean"), "Lean is missing from PATH")
    def test_live_lean_output(self):
        source = ("theorem plain : True := trivial\n#print axioms plain\n"
                  "theorem extEq {p q : Prop} (h : p ↔ q) : p = q := propext h\n"
                  "#print axioms extEq\n")
        run = subprocess.run(["lean", "--stdin"], input=source, text=True, capture_output=True,
                             timeout=60, cwd=ROOT)
        self.assertEqual(run.returncode, 0, run.stderr)
        p = self.log("live", run.stdout + f"Exit {run.returncode}\n")
        report = summarize(p, ["plain", "extEq"])
        self.assertEqual(report["status"], "recorded")
        self.assertEqual(report["logs"][0]["declarations"],
                         [{"name": "extEq", "axioms": ["propext"]},
                          {"name": "plain", "axioms": []}])


if __name__ == "__main__":
    unittest.main()
