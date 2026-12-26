"""Integration with the public CLI is opt-in and checks the independent goal."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = [sys.executable, "-B", str(ROOT / "scripts/scout.py")]


class Integration(unittest.TestCase):
    @unittest.skipUnless(shutil.which("lean"), "Lean is missing from PATH")
    def test_independent_audit_stays_separate_from_publication(self):
        with TemporaryDirectory() as name:
            case = [name, "demo-cover"]

            def call(*args, code=0):
                p = subprocess.run(
                    [*CLI, *args], cwd=ROOT, text=True, capture_output=True, check=False
                )
                self.assertEqual(p.returncode, code, p.stdout + p.stderr)
                return json.loads(p.stdout)

            call(
                "context",
                "init",
                *case,
                "--statement",
                "examples/Postage.goal",
                "--target",
                "Every amount from 8",
                "--next",
                "Test induction",
            )
            audit = [
                "audit",
                "examples/Postage.lean",
                "Postage.cover",
                "--checkpoint",
                *case,
                "--json",
                "--expect",
            ]
            call(*audit, "examples/Seven.goal", code=2)
            result = call(*audit, "examples/Postage.goal")
            self.assertEqual(result["checkpoint"]["rev"], 2)
            delta = call("context", "show", *case, "--since", "1")
            self.assertEqual(delta["changes"], {"scope": "local theorem audit", "audit": "pass"})


if __name__ == "__main__":
    unittest.main()
