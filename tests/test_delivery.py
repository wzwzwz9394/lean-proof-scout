"""Check saved evidence by file, path and commit without contacting a service."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from delivery import fingerprint, trace  # noqa: E402

SOURCE = ROOT / "examples/Postage.lean"
PATH = "proofs/demo-cover.lean"
RECEIPT = SOURCE.with_suffix(".receipt.json")
FILES = SOURCE.with_suffix(".files.json")


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))
        self.files = json.loads(FILES.read_text(encoding="utf-8"))

    def test_same_bytes_still_queued(self):
        report = trace(SOURCE, PATH, receipt=self.receipt, pr_files=self.files, main=SOURCE)
        self.assertEqual(report["status"], "consistent")
        self.assertEqual(report["receipt"]["state"], "queued")
        self.assertEqual(report["main"], report["local"])
        self.assertEqual(report["pr_blob"], self.receipt["gitBlob"])

    def test_public_receipt_line_and_contradiction(self):
        r = self.receipt
        line = (f"r1 42 2026-01-01T00:00:00Z demo {PATH} {r['gitBlob']} "
                f"{r['sha256']} {'1'*24} {'2'*64} {'3'*64}")
        saved = {"seq": 42, "path": PATH, "line": line, "state": "queued"}
        self.assertEqual(trace(SOURCE, PATH, receipt=saved)["receipt"], r)
        parsed = trace(SOURCE, PATH, receipt={"line": line})["receipt"]
        self.assertEqual(parsed, dict(r, state=None))
        for key, value in (("line", "r1 bad"), ("seq", 43), ("path", "elsewhere"),
                           ("gitBlob", "e"*40), ("sha256", "9"*64)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                trace(SOURCE, PATH, receipt={**saved, key: value})

    def test_different_pr_but_matching_receipt(self):
        self.files[0]["sha"] = "0"*40
        report = trace(SOURCE, PATH, pr_files=self.files, receipt=self.receipt)
        self.assertEqual(report["issues"], ["PR file differs"])

    def test_exact_path_and_removed_files(self):
        step = "proofs/demo-cover.R1.H2.lean"
        self.receipt["path"] = step
        self.assertIn("receipt path differs", trace(SOURCE, PATH, receipt=self.receipt)["issues"])
        item = self.files[0]
        for files in ([], [dict(item, filename=step)], [dict(item, status="removed")]):
            self.assertEqual(trace(SOURCE, PATH, pr_files=files)["status"], "review")
        with self.assertRaises(ValueError):
            trace(SOURCE, PATH, pr_files=[item, item])

    def test_stale_success_and_current_failure(self):
        run = {"head_sha": "1"*40, "status": "completed", "conclusion": "success"}
        stale = trace(SOURCE, PATH, head="2"*40, run=run)
        self.assertFalse(stale["run"]["current"])
        self.assertEqual(stale["status"], "review")
        run["conclusion"] = "failure"
        current = trace(SOURCE, PATH, head="1"*40, run=run)
        self.assertTrue(current["run"]["current"])
        self.assertEqual(current["run"]["conclusion"], "failure")
        self.assertEqual(current["status"], "review")
        self.assertNotIn("accepted", current)

    def test_pending_run_and_rejected_receipt_require_review(self):
        run = {"head_sha": "a"*40, "status": "in_progress", "conclusion": None}
        self.assertEqual(trace(SOURCE, PATH, head="a"*40, run=run)["status"], "review")
        run.update(status="completed", conclusion="success")
        self.receipt["state"] = "rejected"
        report = trace(SOURCE, PATH, head="a"*40, run=run, receipt=self.receipt)
        self.assertEqual(report["issues"], ["receipt reports rejection"])

    def test_hashes_and_size_use_raw_bytes(self):
        self.assertEqual(fingerprint(b"")["gitBlob"], "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391")
        with TemporaryDirectory() as name:
            path = Path(name) / "a.lean"
            path.write_bytes(b"a"*1024)
            report = trace(path, PATH, limit_kib=1)
            self.assertEqual((report["status"], report["remaining_bytes"]), ("local", 0))
            path.write_bytes(b"a"*1024 + b"\n")
            report = trace(path, PATH, limit_kib=1, main=SOURCE)
            self.assertEqual(report["remaining_bytes"], -1)
            self.assertEqual(report["issues"], ["over size limit", "main file differs"])

    def test_invalid_evidence(self):
        for kwargs in ({"head": "a"*40}, {"run": {}}, {"limit_kib": 0},
                       {"receipt": {}}, {"pr_files": {}}, {"pr_files": [{"filename": PATH}]},
                       {"receipt": dict(self.receipt, seq=True)}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                trace(SOURCE, PATH, **kwargs)

    def test_cli_status_codes(self):
        cmd = [sys.executable, "-B", str(ROOT / "scripts/scout.py"), "trace", str(SOURCE),
               "--path", PATH, "--receipt", str(RECEIPT), "--pr-files", str(FILES), "--json"]
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "run.json"
            file.write_text('{"head_sha": "x", "head_sha": "y"}', encoding="utf-8")
            for extra, code in (([], 0), (["--main", str(RECEIPT)], 1),
                                (["--head", "a"*40, "--run", str(file)], 2)):
                p = subprocess.run(cmd + extra, cwd=tmp, capture_output=True)
                self.assertEqual(p.returncode, code, p.stdout + p.stderr)
                self.assertIn("status", json.loads(p.stdout))
            self.assertEqual(list(Path(tmp).iterdir()), [file])
