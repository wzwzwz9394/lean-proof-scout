"""Keep delivery feasibility, progress and conflicts independent."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from delivery import trace  # noqa: E402
from feasibility import assess_route  # noqa: E402
from lookup import lookup  # noqa: E402
from screen import screen, timestamp  # noqa: E402

EXAMPLE = ROOT / "examples/routes.json"
NOW = "2026-01-01T12:05:00Z"


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        self.port = self.data["candidates"][0]["feasibility"]

    def rows(self, mode="platform"):
        return screen(self.data, timestamp(NOW), 15, mode)

    def test_cli_changes_order_without_promoting_evidence(self):
        cmd = [sys.executable, "-B", str(ROOT / "scripts/scout.py"),
               "screen", str(EXAMPLE), "--at", NOW, "--json"]
        for mode, first in (("math", "demo-port"), ("platform", "demo-bridge")):
            report = json.loads(subprocess.check_output(cmd + ["--mode", mode]))
            self.assertEqual(report["results"][0]["id"], first)
            self.assertTrue(all(x["feasibility"]["official_check_required"]
                                for x in report["results"]))

    def test_hold_and_conflict_survive_reordering(self):
        self.port["tested_locked"] = False
        self.assertEqual(self.rows()[-1]["status"], "hold")
        self.assertEqual(self.rows("math")[0]["status"], "shortlist")
        self.data["coverage"]["pulls"] = False
        self.assertEqual(self.rows("math")[0]["status"], "hold")
        self.data["main"] = ["proofs/demo-port.lean"]
        for mode in ("math", "platform"):
            self.assertEqual(self.rows(mode)[-1]["status"], "skip")

    def test_budget_boundary_and_unknown_channels(self):
        self.port.update(lean="locked_full", imports_allowed=True, artifact_bytes=16000)
        channels = assess_route(self.port, "platform")["channels"]
        self.assertEqual(channels["direct"]["status"], "preflight_only")
        self.assertEqual(channels["pr"]["blockers"], ["oversize"])
        self.port["limits"] = {"pr": "none"}
        channels = assess_route(self.port, "platform")["channels"]
        self.assertEqual(channels["pr"]["status"], "preflight_only")
        self.assertEqual(channels["direct"]["status"], "unknown")
        self.port["imports_allowed"] = False
        self.assertEqual(assess_route(self.port, "platform")["priority"], 0)

    def test_incoherent_or_missing_input(self):
        for changes in ({"evidence": ""}, {"math": "conditional"}, {"artifact_bytes": True},
                        {"limits": {"pr": -1}}, {"probe": {"mismatch": "lean"}},
                        {"lean": "locked_full", "tested_locked": False}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                assess_route(dict(self.port, **changes), "platform")

    def test_unknown_route_cannot_gain_a_bonus(self):
        plain = self.data["candidates"][0]
        plain.pop("feasibility")
        other = deepcopy(plain)
        other.update(id="demo-bare", feasibility={})
        self.data["candidates"] = [plain, other]
        self.assertEqual(self.rows()[0]["id"], "demo-bare")
        self.assertNotIn("feasibility", self.rows()[1])

    def test_lookup_hash_binds_original_bytes(self):
        with TemporaryDirectory() as work:
            path = Path(work) / "Demo.lean"
            raw = b"theorem helper : True := True.intro\r\n-- more text\r\n"
            path.write_bytes(raw)
            result = lookup([path], ["helper"])["sources"][0]
            self.assertEqual(result["matches"][0]["sha256"], hashlib.sha256(raw).hexdigest())

    def test_fault_requires_matching_completed_run_and_diagnostic_line(self):
        source = ROOT / "examples/Postage.lean"
        run = {"head_sha": "1" * 40, "status": "completed", "conclusion": "failure"}
        message = "fault - checker produced no verdict: GitHub's list of tree abc123 is not complete."
        with TemporaryDirectory() as work:
            log = Path(work) / "job.log"

            def examine(head):
                return trace(source, "proofs/example.lean", head=head, run=run, job_log=log)["run"]

            log.write_text("echo " + message, encoding="utf-8")
            self.assertNotIn("checker_fault", examine("1" * 40))
            log.write_text("2026-01-01T00:00:00Z ##[error]" + message, encoding="utf-8")
            self.assertNotIn("checker_fault", examine("2" * 40))
            self.assertEqual(examine("1" * 40)["checker_fault"], "incomplete_tree_no_verdict")
            run.update(status="in_progress", conclusion=None)
            self.assertNotIn("checker_fault", examine("1" * 40))
            with self.assertRaises(ValueError):
                trace(source, "proofs/example.lean", job_log=log)


if __name__ == "__main__":
    unittest.main()
