"""Search is offline, per source, and deliberately independent of elaboration."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from lookup import lookup  # noqa: E402


class LookupTests(unittest.TestCase):
    def test_limits_each_source_and_prefers_declarations(self):
        with TemporaryDirectory() as name:
            root = Path(name)
            a, b = root / "A", root / "B"
            for folder in (a, b):
                folder.mkdir()
                (folder / "Source.lean").write_text(
                    "-- Upper.Bound ≤\nprivate lemma Upper.Bound : 3 ≤ 4 := by sorry\n"
                    "theorem UpperXBound : 1 ≤ 2 := by decide\n", encoding="utf-8")
            (b / "notes.md").write_text("Upper.Bound ≤", encoding="utf-8")
            (b / ".lake").mkdir()
            (b / ".lake" / "Cache.lean").write_text("Upper.Bound ≤", encoding="utf-8")
            rows = lookup([a, b], ["upper.bound", "≤"], limit=1)["sources"]
            self.assertEqual([r["files"] for r in rows], [1, 1])
            for row in rows:
                self.assertEqual(row["hits"], 2)
                self.assertEqual(len(row["matches"]), 1)
                self.assertEqual(row["matches"][0]["line"], 2)
                self.assertIn("sorry", row["matches"][0]["text"])

    def test_empty_tree_and_bad_arguments(self):
        with TemporaryDirectory() as name:
            root = Path(name)
            row = lookup([root], ["foo"])["sources"][0]
            self.assertEqual((row["files"], row["hits"]), (0, 0))
            for args in (([root], [" "], 1), ([root], ["foo"], 0),
                         ([root / "missing"], ["foo"], 1)):
                with self.assertRaises(ValueError):
                    lookup(*args)

    def test_single_file_cli(self):
        cmd = [sys.executable, "-B", str(ROOT / "scripts/scout.py"), "search",
               str(ROOT / "examples/Postage.lean"), "--term", "THEOREM",
               "--term", "cover", "--json"]
        output = json.loads(subprocess.check_output(cmd))
        self.assertEqual(output["sources"][0]["hits"], 1)
        self.assertIn("theorem cover", output["sources"][0]["matches"][0]["text"])
