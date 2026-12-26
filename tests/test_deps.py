"""Import scope and term scope differ even in a tiny project."""

import gzip
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from deps import imports, scan, trace  # noqa: E402


class DependencyTests(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.lib = self.root / "Lib"
        self.lib.mkdir()
        (self.lib / "Used.lean").write_text("import Std\n", encoding="utf-8")
        (self.lib / "Extra.lean").write_text("import Std\n", encoding="utf-8")
        (self.root / "Entry.lean").write_text(
            "/- import Nope /- import Missing -/ -/\nimport Lib.Used -- import Missing\n"
            "import Lib.Extra\n-- import Invalid\n", encoding="utf-8")
        self.nodes, self.external = scan("Entry", [self.root])

    def cli(self, *args, expected=0):
        cmd = [sys.executable, "-B", str(ROOT / "scripts/scout.py"),
               "deps", "Entry", "--json", *args]
        result = subprocess.run(cmd, text=True, capture_output=True, check=False)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def test_import_order_and_boundary(self):
        self.assertEqual(list(self.nodes)[-1], "Entry")
        self.assertEqual(set(self.nodes), {"Lib.Used", "Lib.Extra", "Entry"})
        self.assertEqual(self.external, ["Std"])
        self.assertEqual(imports("module\npublic meta import all A.B\nimport Foo"), ["A.B", "Foo"])
        with self.assertRaises(ValueError):
            imports("import A B\n")
        with self.assertRaises(ValueError):
            imports("/- not closed")

    def test_trace_reports_local_declarations_without_removing_modules(self):
        source, dest = self.root / "root.tsv.gz", self.root / "selected.tsv"
        with gzip.open(source, "wt", encoding="utf-8") as f:
            f.write("demo\tEntry\nhelper\tLib.Used\nTrue\tInit.Prelude\n")
        result = self.cli("--root", self.root, "--trace", source, "--decl", "demo", "--slice", dest)
        self.assertEqual((result["modules"], result["trace"]["project_modules"]), (3, 2))
        self.assertEqual(result["trace"]["unobserved_modules"], 1)
        self.assertEqual(dest.read_text(), "demo\tEntry\nhelper\tLib.Used\n")
        with self.assertRaises(FileExistsError):
            trace(source, "demo", "Entry", self.nodes, dest)
        with self.assertRaises(ValueError):
            trace(source, "wrong", "Entry", self.nodes)

    def test_pins_and_plan_replay(self):
        target = self.root / "target"
        target.mkdir()
        for folder, rev in ((self.root, "4.33.1"), (target, "4.37.0")):
            (folder / "lean-toolchain").write_text("leanprover/lean4:v" + rev)
            (folder / "lake-manifest.json").write_text(
                json.dumps({"packages": [{"name": "mathlib", "rev": "commit-" + rev}]}))
        plan = self.root / "plan.json"
        result = self.cli("--root", self.root, "--target", target, "--plan", plan,
                          "--sample", "2", "5")
        self.assertEqual(result["mismatch"], ["lean", "mathlib"])
        self.assertEqual(result["serial_seconds_if_representative"], 7.5)
        self.assertNotIn(str(self.root), plan.read_text())
        replay = self.cli("--graph", plan)
        self.assertEqual(replay["graph_sha256"], result["graph_sha256"])
        self.assertEqual(replay["unknown"], ["lean", "mathlib"])
        self.cli("--root", self.root, "--plan", plan, expected=2)

    def test_invalid_input_and_cycles(self):
        for name in ("../escape", "Unresolvable"):
            with self.assertRaises(ValueError):
                scan(name, [self.root])
        (self.lib / "Used.lean").write_text("import Entry\n")
        self.cli("--root", self.root, expected=2)
        malformed = self.root / "broken.json"
        malformed.write_text('{"Entry":{"imports":5}}')
        self.cli("--graph", malformed, expected=2)
        self.cli("--root", self.root, "--slice", self.root / "keep.tsv", expected=2)

    def test_reject_duplicate_and_malformed_trace_rows(self):
        f = self.root / "bad.tsv"
        for raw in ("", "demo\tEntry\ndemo\tEntry\n", "demo\tEntry\nline without a module\n"):
            f.write_text(raw)
            with self.assertRaises(ValueError):
                trace(f, "demo", "Entry", self.nodes)


if __name__ == "__main__":
    unittest.main()
