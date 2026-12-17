"""Batch audits compare independent goals with exactly one compiled source."""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import audit  # noqa: E402
from scout import load_goals  # noqa: E402

EXAMPLES = ROOT / "examples"


def marker(row):
    return json.dumps({"severity": "information", "data": "SCOUT_RESULT " + json.dumps(row)})


class InputTests(unittest.TestCase):
    def test_no_silent_omissions(self):
        first = marker({"theorem": "A", "axioms": []})
        for second in ("", first, marker({"theorem": "C", "axioms": []}),
                       marker({"theorem": "B", "axioms": [], "error": "conflict"}),
                       marker({"theorem": "B", "axioms": ["propext", 42]})):
            with self.subTest(second=second), self.assertRaises(audit.AuditError):
                audit.decode_reports(first + "\n" + second, ["A", "B"])

    def test_invalid_manifest(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.json"
            for data in ('{}', '[]', '{"A": "one", "A": "two"}', '{"X": 1}', '{"X": ""}'):
                path.write_text(data, encoding="utf-8")
                with self.subTest(data=data), self.assertRaises(ValueError):
                    load_goals(path)

    def test_validate_all_inputs_before_compiling(self):
        with TemporaryDirectory() as tmp, patch.object(audit, "invoke") as invoke:
            path = Path(tmp) / "empty.goal"
            path.touch()
            for goals in ({}, {"A": EXAMPLES / "Postage.goal", "B": path},
                          {"Bad name": path}, {"B": path.with_name("missing.goal")}):
                with self.subTest(goals=goals), self.assertRaises((ValueError, OSError)):
                    audit.audit_many(EXAMPLES / "Postage.lean", goals, "lean", 60)
            invoke.assert_not_called()

    def test_cli_rejects_duplicate_names(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "goals.json"
            path.write_text('{"A":"one.goal","A":"other.goal"}', encoding="utf-8")
            cmd = [sys.executable, str(ROOT / "scripts/scout.py"), "audit-batch", "unused.lean",
                   str(path), "--json"]
            run = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True)
            self.assertEqual(run.returncode, 2)
            self.assertIn("duplicate", json.loads(run.stdout)["error"])


@unittest.skipUnless(shutil.which("lean"), "Lean is missing from PATH")
class BatchTests(unittest.TestCase):
    def test_postage_compiles_once(self):
        source = EXAMPLES / "Postage.lean"
        goals = load_goals(EXAMPLES / "Postage.goals.json")
        with patch.object(audit, "invoke", wraps=audit.invoke) as calls:
            report = audit.audit_many(source, goals, "lean", 60)
        commands = [call.args[1] for call in calls.call_args_list]
        self.assertEqual(sum("-o" in cmd for cmd in commands), 1)
        self.assertEqual(sum("--stdin" in cmd for cmd in commands), 1)
        self.assertEqual(report["status"], "pass")
        self.assertEqual((report["passed"], report["failed"]), (2, 0))
        self.assertEqual(report["source_sha256"], hashlib.sha256(source.read_bytes()).hexdigest())
        self.assertEqual([r["theorem"] for r in report["results"]], list(goals))
        for row in report["results"]:
            digest = hashlib.sha256(goals[row["theorem"]].read_bytes()).hexdigest()
            self.assertEqual(row["goal_sha256"], digest)

    def test_mixed_results_from_outside_manifest_directory(self):
        with TemporaryDirectory(prefix="batch with spaces ") as tmp:
            folder = Path(tmp) / "trusted"
            folder.mkdir()
            source = folder / "Input.lean"
            source.write_text(
                "theorem wrong : True := trivial\n"
                "theorem placeholder : True := by sorry\n"
                "theorem malformed : True := trivial\n"
                "theorem unknownGoal : True := trivial\n"
                'theorem good : "a" = "a" := rfl\n', encoding="utf-8")
            goals = {"wrong": "False", "placeholder": "True", "absent": "True",
                     "malformed": "True)\n#eval 1", "unknownGoal": "NoSuchGoal",
                     "good": '-- quotes and a line break\n"a" = "a"'}
            files = {name: name + ".goal" for name in goals}
            for name, goal in goals.items():
                (folder / files[name]).write_text(goal, encoding="utf-8")
            manifest = folder / "goals.json"
            manifest.write_text(json.dumps(files), encoding="utf-8")
            cmd = [sys.executable, str(ROOT / "scripts/scout.py"), "audit-batch",
                   str(source), str(manifest), "--json"]
            run = subprocess.run(cmd, cwd=tmp, text=True, capture_output=True, timeout=60)
            self.assertEqual(run.returncode, 1, run.stderr)
            doc = json.loads(run.stdout)
            self.assertEqual(doc["status"], "fail", doc)
            self.assertEqual((doc["passed"], doc["failed"]), (1, 5))
            rows = doc["results"]
            self.assertEqual([r["theorem"] for r in rows], list(goals))
            self.assertIn("statement mismatch", rows[0]["error"])
            self.assertIn("sorryAx", rows[1]["rejected_axioms"])
            self.assertIn("no exported theorem", rows[2]["error"])
            self.assertIn("expected one Lean proposition", rows[3]["error"])
            self.assertIn("NoSuchGoal", rows[4]["error"])
            self.assertEqual(rows[5]["status"], "pass")
            self.assertEqual(list(folder.glob("*.olean*")), [])


if __name__ == "__main__":
    unittest.main()
