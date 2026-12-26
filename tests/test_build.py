"""Run isolated builds only when a suitable local Lean executable is present."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import schedule  # noqa: E402

LEAN = shutil.which("lean")


class ResourceTests(unittest.TestCase):
    def test_limit_includes_active_children_and_reserve(self):
        gib = schedule.GIB
        self.assertEqual(schedule.capacity(16 * gib, 4, 3, 10, 0), 3)
        self.assertEqual(schedule.capacity(10 * gib, 4, 3, 10, 1), 0)
        self.assertEqual(schedule.capacity(64 * gib, 4, 3, 2, 1), 1)
        self.assertEqual(schedule.capacity(gib, 1, 2, 1, 0), 0)

    def test_cache_key_includes_transitive_inputs(self):
        tree = {"Leaf": {"sha256": "a", "imports": []},
                "Root": {"sha256": "b", "imports": ["Leaf"]}}
        key = schedule.keys(tree, "lean", "v1", [])
        for compiler, revision in [("lean", "v2"), ("newlean", "v1")]:
            self.assertNotEqual(key["Root"], schedule.keys(tree, compiler, revision, [])["Root"])
        tree["Leaf"]["sha256"] = "c"
        self.assertNotEqual(key["Root"], schedule.keys(tree, "lean", "v1", [])["Root"])

    @unittest.skipUnless(sys.platform in ("darwin", "linux"), "POSIX build coordination")
    def test_priority_excludes_other_builders(self):
        with TemporaryDirectory() as name:
            lane = Path(name)
            with schedule.priority(lane):
                for file in ("builder.lock", "admission.lock"):
                    with self.assertRaises(BlockingIOError), schedule.lock(lane, file, False):
                        self.fail("unexpected admission")
            with schedule.lock(lane, "builder.lock", False):
                pass

    def test_linux_available_memory(self):
        with patch.object(schedule.sys, "platform", "linux"), \
             patch.object(Path, "read_text", return_value="MemAvailable: 4096 kB\n"), \
             patch.object(Path, "exists", return_value=False):
            self.assertEqual(schedule.available(), 4096 * 1024)


@unittest.skipUnless(LEAN and sys.platform in ("darwin", "linux"), "requires Lean and POSIX locks")
class LeanBuildTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root / "src"
        self.src.mkdir()
        self.cache = self.root / "cache"
        (self.src / "Base.lean").write_text(
            "theorem helper : True := True.intro\ntheorem unused : True := True.intro\n")
        self.main = self.src / "Entry.lean"
        self.main.write_text("import Base\ntheorem demo : True := helper\n")

    def invoke(self, *args, expected=0):
        cmd = [sys.executable, "-B", str(ROOT / "scripts/scout.py"),
               "build", "Entry", "--root", self.src, "--lean", LEAN, "--cache", self.cache,
               "--external-key", "only-init", "--jobs", "1", "--reserve-gib", "0.1",
               "--peak-gib", "0.3", "--json", *args]
        run = subprocess.run(cmd, text=True, capture_output=True, check=False, cwd=ROOT)
        self.assertEqual(run.returncode, expected, run.stdout + run.stderr)
        return json.loads(run.stdout)

    def inspect(self, view, decl):
        return subprocess.run([LEAN, "-j1", "--run", ROOT / "assets/Reachable.lean", "Entry", decl],
                              cwd=ROOT, env=dict(os.environ, LEAN_PATH=view),
                              text=True, capture_output=True, check=False)

    def test_plan_and_pause(self):
        self.assertEqual(self.invoke()["status"], "plan")
        self.assertFalse(self.cache.exists())
        paused = self.invoke("--run", "--peak-gib", "1000000000", expected=75)
        self.assertEqual(paused["status"], "paused_memory")
        self.assertEqual(paused["completed"], 0)

    def test_checkpoint_reuse_and_tampering(self):
        first = self.invoke("--run")
        self.assertEqual((first["status"], first["reused"]), ("built", 0))
        self.assertEqual(self.invoke("--run")["reused"], 2)
        self.main.write_text(self.main.read_text() + "-- new revision\n")
        last = self.invoke("--run")
        self.assertEqual(last["reused"], 1)
        self.assertNotEqual(last["view"], first["view"])
        checked = self.inspect(last["view"], "demo")
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertIn("helper\tBase", checked.stdout)
        self.assertNotIn("unused", checked.stdout)
        self.assertFalse(list(self.src.glob("*.olean*")))
        (Path(last["view"]) / "Entry.olean").write_bytes(b"test corruption")
        self.assertIn("checkpoint", self.invoke("--run", expected=2)["error"])

    def test_reachable_rejects_extra_axiom(self):
        self.main.write_text("import Base\naxiom fixture : True\ntheorem demo : True := fixture\n")
        view = self.invoke("--run")["view"]
        failed = self.inspect(view, "demo")
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("unexpected axiom fixture", failed.stderr + failed.stdout)
        self.assertNotIn("demo\tEntry", failed.stdout)

    def test_compilation_error_never_marks_a_failed_root_complete(self):
        before = self.main.read_text()
        self.main.write_text("import Base\ntheorem demo : True := unknownIdentifier\n")
        self.assertEqual(self.invoke("--run", expected=1)["status"], "error")
        self.main.write_text(before)
        self.assertEqual(self.invoke("--run")["reused"], 1)


if __name__ == "__main__":
    unittest.main()
