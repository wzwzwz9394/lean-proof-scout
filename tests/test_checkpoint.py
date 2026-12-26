"""Private, per-problem state should survive a new process without mixing workspaces."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import checkpoint  # noqa: E402


class Checkpoints(unittest.TestCase):
    def command(self, *args, code=0):
        cmd = [sys.executable, "-B", str(ROOT / "scripts/checkpoint.py"), *args]
        run = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True, check=False)
        self.assertEqual(run.returncode, code, run.stderr + run.stdout)
        return json.loads(run.stdout)

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.case = self.root / "one"
        self.statement = self.root / "target.goal"
        self.statement.write_text("True\n")
        self.source = self.root / "Proof.lean"
        self.source.write_text("theorem demo : True := True.intro\n")
        self.pin = self.root / "lean-toolchain"
        self.pin.write_text("test-revision-1")
        self.args = [self.case, "A999999"]
        self.init = [
            "--statement",
            self.statement,
            "--pin",
            self.pin,
            "--target",
            "An exact goal",
            "--next",
            "Check the base",
            "--owner",
            "local",
        ]
        self.command("init", *self.args, *self.init)

    def test_revision_and_duplicate_update(self):
        saved = self.command(
            "save", *self.args, "--expect", "1", "--gap", "Tail", "--next", "Induct"
        )
        self.assertEqual(saved["rev"], 2)
        self.command("save", *self.args, "--expect", "1", "--gap", "Stale update", code=2)
        self.assertEqual(self.command("save", *self.args, "--gap", "Tail")["rev"], 2)
        delta = self.command("show", *self.args, "--since", "1")
        self.assertEqual(delta["changes"], {"gap": "Tail", "next": "Induct"})
        self.assertNotIn("statement", delta)
        self.assertEqual(self.command("show", *self.args, "--since", "2")["changes"], {})
        self.command("show", *self.args, "--since", "5", code=2)

    def test_separate_targets_and_manual_files(self):
        self.command("init", *self.args, *self.init, code=2)
        self.command("save", self.case, "A999998", "--progress", "Wrong target", code=2)
        self.command("show", self.case, "oeis-a999999")
        self.command("show", self.case, "A999999.R1", code=2)
        state = self.case / "STATE.md"
        state.write_text("private edits")
        self.command("save", *self.args, "--progress", "Changed", code=2)
        self.assertEqual(state.read_text(), "private edits")
        result = self.command("show", *self.args)
        self.assertEqual(result["rev"], 1)
        self.assertIn("snapshot_warning", result)

    def test_failure_needs_a_reopening_condition(self):
        self.command("save", *self.args, "--failed", "A", "--reason", "Wrong sign", code=2)
        for i in range(4):
            self.command(
                "save",
                *self.args,
                "--failed",
                "route-" + str(i),
                "--reason",
                "Wrong sign",
                "--retry-if",
                "Stronger bound",
            )
        short = self.command("show", *self.args)["work"]
        self.assertEqual(short["failed_earlier"], 1)
        self.assertEqual(len(short["failed"]), 3)
        history = self.command("show", *self.args, "--history", "failed")["history"]
        self.assertEqual(len(history), 4)
        self.assertEqual(history[0]["failed"]["retry_if"], "Stronger bound")

    def test_version_changes_invalidate_prior_claims(self):
        self.command("save", *self.args, "--proved", "Induction under old assumptions")
        self.pin.write_text("other revision")
        stale = self.command("show", *self.args, code=1)
        self.assertEqual(stale["historical_only"], ["all"])
        self.command("save", *self.args, "--next", "reuse unsafely", code=2)
        self.pin.unlink()
        self.statement.write_text("False\n")
        self.assertEqual(len(self.command("show", *self.args, code=1)["stale_inputs"]), 2)

    def test_file_and_revision_bound_cache(self):
        query = [*self.args, "helper", "--revision", "v1"]
        self.assertEqual(self.command("recall", *query, code=1)["status"], "miss")
        self.command(
            "remember",
            *query,
            "--file",
            self.source,
            "--file",
            self.statement,
            "--finding",
            "demo is unconditional",
        )
        self.assertEqual(self.command("recall", *query)["status"], "hit")
        older = self.command("recall", *self.args, "helper", "--revision", "v2", code=1)
        self.assertEqual(older["status"], "stale")
        self.source.write_text("-- changed\n")
        self.assertNotIn("finding", self.command("recall", *query, code=1))

    def test_board_cursors_are_read_only(self):
        self.command("init", self.root / "two", "A999998", *self.init)
        self.command("save", *self.args, "--resources", "1 GiB")
        data = [
            {"case": "one", "id": "A999999", "since": 1},
            {"case": "two", "id": "A999998", "since": 1},
        ]
        file = self.root / "board.json"
        file.write_text(json.dumps(data))
        result = self.command("board", file)
        self.assertEqual(result["checked"], 2)
        self.assertEqual(len(result["updates"]), 1)
        self.assertEqual(result["updates"][0]["changes"], {"resources": "1 GiB"})
        self.assertEqual(json.loads(file.read_text()), data)
        data[0]["since"] = 2
        file.write_text(json.dumps(data))
        self.assertEqual(self.command("board", file)["updates"], [])
        data[1]["id"] = "oeis-a999999"
        file.write_text(json.dumps(data))
        self.command("board", file, code=2)

    def test_invalid_or_changed_inputs_never_record_a_pass(self):
        with self.assertRaises(ValueError):
            checkpoint.prepare_check(self.case, self.args[1], self.source, self.pin)
        prepared = checkpoint.prepare_check(self.case, self.args[1], self.source, self.statement)
        self.source.write_text("-- different source\n")
        with self.assertRaises(ValueError):
            checkpoint.record_check(
                prepared,
                prepared[-1]["sha256"],
                checkpoint.digest(self.statement),
                "pass",
                "fixture",
            )
        self.assertNotIn("audit", self.command("show", *self.args)["work"])

    def test_errors_are_deduplicated_bounded_and_ordered(self):
        log = self.root / "demo.log"
        error = json.dumps(
            {
                "fileName": "Example.lean",
                "pos": {"line": 5, "column": 2},
                "severity": "error",
                "data": "type mismatch " * 300,
            }
        )
        log.write_text("Example.lean:1:3: warning: unused\n" + (error + "\n") * 100)
        output = self.command("errors", log)
        self.assertEqual(output["counts"], {"error": 100, "warning": 1})
        self.assertTrue(output["excerpts"][0].startswith("Example.lean:5:2 error"))
        self.assertEqual(len(output["excerpts"]), 2)
        self.assertLess(len(json.dumps(output)), 700)
        self.command("errors", log, "--limit", "0", code=2)

    @unittest.skipUnless(shutil.which("lean"), "requires a local Lean binary")
    def test_successful_bytes_survive_a_later_failed_compile(self):
        saved = self.source.read_bytes()
        cmd = ["compile", *self.args, "--file", self.source]
        result = self.command(*cmd, "--lemma", "demo in Proof.lean")
        self.assertEqual(result["status"], "compiled")
        self.source.write_text("theorem demo : True := absentName\n")
        failed = self.command(*cmd, "--lemma", "must not be saved", code=1)
        self.assertGreater(failed["diagnostics"]["counts"]["error"], 0)
        report = self.command("show", *self.args)
        self.assertIn("compiled", report["historical_only"])
        self.assertEqual(report["work"]["attempt"]["status"], "failed")
        self.assertEqual(report["work"]["lemma"], ["demo in Proof.lean"])
        backup = self.case / report["work"]["compiled"]["snapshot"]
        self.assertEqual(backup.read_bytes(), saved)
        self.assertEqual(self.source.read_text(), "theorem demo : True := absentName\n")
        backup.unlink()
        self.assertIn("snapshot_error", self.command("show", *self.args))

    @unittest.skipUnless(shutil.which("lean"), "requires a local Lean binary")
    def test_placeholder_warning_does_not_replace_a_success(self):
        self.source.write_text("theorem demo : True := by sorry\n")
        result = self.command(
            "compile", *self.args, "--file", self.source, "--lemma", "demo", code=1
        )
        self.assertEqual(result["status"], "placeholder")
        work = self.command("show", *self.args)["work"]
        self.assertNotIn("compiled", work)
        self.assertNotIn("lemma", work)


if __name__ == "__main__":
    unittest.main()
