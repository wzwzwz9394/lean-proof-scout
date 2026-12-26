"""Exercise the screening policy, including uncertain and contradictory evidence."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from screen import draft, screen, timestamp  # noqa: E402

EXAMPLE = ROOT / "examples" / "batch.json"
NOW = timestamp("2026-01-01T12:05:00Z")


class ScreeningTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        self.candidate = self.data["candidates"][0]

    def results(self, now=NOW):
        return {r["id"]: r for r in screen(self.data, now, 15)}

    def test_examples(self):
        found = self.results()
        self.assertEqual(found["demo-cover"]["status"], "shortlist")
        self.assertEqual(found["demo-unknown"]["status"], "hold")
        self.assertEqual(found["demo-queue"]["conflicts"], ["receipt #31"])
        self.assertEqual(found["demo-pr"]["conflicts"], ["PR #6"])
        self.assertIn("on main", found["demo-merged"]["conflicts"])

    def test_proof_receipt_overrides_no_activity_and_closed_status(self):
        self.data["receipts"][1].update(path="proofs/demo-cover.lean", state="closed")
        self.assertEqual(self.results()["demo-cover"]["status"], "skip")

    def test_pr_files_over_title(self):
        self.data["pulls"].append({"number": 7, "title": "other", "files": [
            "statements/demo-unknown.lean", "proofs/demo-cover.lean"]})
        self.assertEqual(self.results()["demo-cover"]["conflicts"], ["PR #7"])

    def test_receipt_gap_does_not_hide_known_submission(self):
        del self.data["receipts"][1]
        self.data["receipts"].append(self.data["receipts"][0])
        found = self.results()
        self.assertEqual(found["demo-cover"]["status"], "hold")
        self.assertEqual(found["demo-queue"]["status"], "skip")

    def test_inconsistent_receipt(self):
        self.data["receipts"].append({"id": 32, "path": "proofs/another.lean"})
        with self.assertRaises(ValueError):
            self.results()

    def test_outside_span(self):
        self.data["coverage"]["receipts"] = [32, 33]
        with self.assertRaises(ValueError):
            self.results()

    def test_missing_coverage(self):
        for key in ("main", "pulls", "receipts"):
            with self.subTest(key=key):
                saved = self.data["coverage"].pop(key)
                self.assertEqual(self.results()["demo-cover"]["status"], "hold")
                self.data["coverage"][key] = saved

    def test_missing_files(self):
        del self.data["pulls"][0]["files"]
        self.assertEqual(self.results()["demo-cover"]["status"], "hold")

    def test_null_and_explicit_block(self):
        self.candidate["active"] = None
        self.assertEqual(self.results()["demo-cover"]["status"], "hold")
        self.candidate["active"] = True
        self.assertEqual(self.results()["demo-cover"]["status"], "skip")

    def test_clock(self):
        for t in ("11:59:59", "12:15:01"):
            self.assertEqual(self.results(timestamp(f"2026-01-01T{t}Z"))["demo-cover"]["status"],
                             "hold")
        on_limit = timestamp("2026-01-01T20:15:00+08:00")
        self.assertEqual(self.results(on_limit)["demo-cover"]["status"], "shortlist")
        with self.assertRaises(ValueError):
            timestamp("2026-01-01T12:00:00")

    def test_alias_collision(self):
        self.candidate["id"] = "A999991"
        self.data["candidates"].append({"id": "oeis-a999991"})
        with self.assertRaises(ValueError):
            self.results()

    def test_ranking(self):
        self.data["candidates"].extend([
            dict(self.candidate, id="demo-easier", difficulty=20),
            dict(self.candidate, id="demo-unprobed", lean={}, lean_probe="", difficulty=1),
        ])
        self.assertEqual(list(self.results())[:3], ["demo-cover", "demo-easier", "demo-unprobed"])

    def test_invalid_values(self):
        for key, value in (("active", "false"), ("id", "../bad"), ("difficulty", True)):
            with self.subTest(key=key):
                bad = dict(self.data, candidates=[dict(self.candidate, **{key: value})])
                with self.assertRaises(ValueError):
                    screen(bad, NOW, 15)

    def test_draft_does_not_promote_unreviewed_files(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "statements").mkdir()
            (root / "proofs").mkdir()
            for name in ("demo-left", "demo-solved", "demo-left.R1"):
                (root / "statements" / (name + ".lean")).touch()
            (root / "proofs" / "demo-solved.lean").touch()
            rows = screen(draft(root), NOW, 15)
            self.assertEqual([(r["id"], r["status"]) for r in rows], [("demo-left", "hold")])

    def test_cli_rejects_duplicate_json_fields(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/scout.py"), "screen", "-", "--json"],
            input='{"candidates": [], "candidates": []}', text=True, capture_output=True,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("duplicate", json.loads(result.stdout)["error"])


if __name__ == "__main__":
    unittest.main()
