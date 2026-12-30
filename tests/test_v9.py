"""Regression checks for the V9 delivery preference and its evidence boundaries."""

import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from feasibility import assess_route
from priorities import BUDGET, KIB, score_candidate, size_budget
from throughput import summarize_batch


def review(data, mode="platform", **fields):
    return score_candidate(dict(fields, feasibility=data), assess_route(data, mode))


class BudgetTests(unittest.TestCase):
    def test_exact_boundaries(self):
        for size, band, points in (
            (350 * KIB, "green", 25), (350 * KIB + 1, "yellow", 20),
            (450 * KIB, "yellow", 20), (450 * KIB + 1, "orange", 10),
            (524288, "orange", 10), (524289, "red", 0),
        ):
            with self.subTest(size=size):
                result, needs = review({"artifact_bytes": size})
                budget = result["budget"]
                self.assertEqual((budget["band"], result["parts"]["size"]), (band, points))
                self.assertEqual(budget["remaining_bytes"], 524288 - size)
                self.assertEqual(budget["measured_fit"], size <= 524288)
                self.assertEqual(bool(needs), size > 524288)

    def test_all_five_weights_and_evidence(self):
        fields = {k: {"level": 1, "evidence": "checked example"}
                  for k in ("route", "reduction", "lean", "reuse")}
        result, needs = review({"artifact_bytes": 4096}, **fields)
        self.assertEqual(result["score"], 100)
        self.assertEqual(result["parts"], dict(route=30, size=25, lean=20, reduction=15, reuse=10))
        self.assertFalse(needs)
        fields["route"] = {"level": 0.5, "evidence": "one gap"}
        fields["lean"] = {"level": 1}
        result, needs = review({"artifact_bytes": 4096}, **fields)
        self.assertEqual(result["score"], 65)
        self.assertIn("lean_evidence", needs)

    def test_unknown_and_unverified_estimate(self):
        result, needs = review({"probe": {"source_bytes": 15000000}})
        self.assertEqual(result["budget"]["band"], "unknown")
        self.assertIn("estimate_final_file", needs)
        result, needs = review({"estimated_bytes": 100})
        self.assertIn("document_estimate", needs)
        self.assertEqual(result["parts"]["size"], 0)
        self.assertIsNone(result["budget"]["measured_fit"])
        self.assertFalse(review({}, "math")[1])

    def test_forecast_never_becomes_a_preflight(self):
        data = dict(estimated_bytes=480 * KIB, estimate_evidence="measured slice and wrapper",
                    math="full", lean="locked_full", evidence="verified target", rules="fixture",
                    imports_allowed=True, limits=dict(direct=BUDGET, pr=BUDGET))
        self.assertIn("verify_margin", review(data)[1])
        data["margin_evidence"] = "wrapper and all boundary cases included"
        self.assertFalse(review(data)[1])
        self.assertIn("measure_bytes", assess_route(data, "platform")["channels"]["direct"]["needs"])
        data["artifact_bytes"] = BUDGET + 1
        result, needs = review(data)
        self.assertEqual(result["budget"]["basis"], "measured")
        self.assertTrue(needs)

    def test_trial_keeps_original_size_and_channel_blockers(self):
        data = dict(artifact_bytes=600000, limits=dict(direct=BUDGET, pr=BUDGET))
        for plan in ({}, {"target_bytes": 400000}, {"target_bytes": BUDGET + 1, "evidence": "trial"}):
            self.assertTrue(review(dict(data, compression=plan))[1])
        data["compression"] = {"target_bytes": 500000, "evidence": "replace a 100 kB table"}
        result, needs = review(data)
        self.assertFalse(needs)
        self.assertEqual(result["parts"]["size"], 0)
        self.assertTrue(result["budget"]["compression_trial"])
        self.assertFalse(result["budget"]["measured_fit"])
        self.assertIn("oversize", assess_route(data, "platform")["channels"]["direct"]["blockers"])
        self.assertIn("review_direct_route", review(dict(data, imports_allowed=False))[1])
        self.assertFalse(review(dict(data, imports_allowed=False), "math")[1])

    def test_personal_limit_and_tighter_direct_rule(self):
        for cap in (None, "none", 999999):
            self.assertTrue(review(dict(artifact_bytes=524289, limits={"direct": cap}))[1])
        small = dict(artifact_bytes=101, limits={"direct": 100, "pr": 200})
        self.assertEqual(size_budget(small)["remaining_bytes"], -1)
        self.assertTrue(review(small)[1])

    def test_reject_invalid_numbers(self):
        for n in (False, "1", 1.5, 0, -1):
            with self.subTest(n=n), self.assertRaises(ValueError):
                review({"estimated_bytes": n})
        with self.assertRaises(ValueError):
            review({}, route={"level": True, "evidence": "x"})

    def test_rate_counts_an_eligible_root_once(self):
        good = dict(problem="A999998", proof_bytes=BUDGET, accepted=True, direct_ready=True,
                    exit_code=0, verdict="accepted", unchanged=True, sha256="a" * 64)
        checks = [good, dict(good, problem="oeis-a999998", sha256="b" * 64),
                  dict(good, problem="oeis-a999999.R1.H2")]
        for change in (dict(unchanged=False), dict(proof_bytes=524289), dict(direct_ready=None),
                       dict(proof_bytes=True), dict(verdict="missing"), dict(accepted=False),
                       dict(exit_code=1), dict(sha256="")):
            checks.append(dict(good, problem="A999999", **change))
        self.assertEqual(summarize_batch(dict(total_tokens=2000000, checks=checks)),
                         dict(total_tokens=2000000, problems=["oeis-a999998"], ready_count=1,
                              per_million_tokens=0.5))
        self.assertIsNone(summarize_batch(dict(checks=checks))["per_million_tokens"])
        with self.assertRaises(ValueError):
            summarize_batch(dict(checks=[], total_tokens=0))


class PublicRankingTests(unittest.TestCase):
    def test_cli_version(self):
        cli = Path(__file__).resolve().parents[1] / "scripts" / "scout.py"
        result = subprocess.check_output([sys.executable, "-B", cli, "--version"], text=True)
        self.assertEqual(result.strip(), "Lean Proof Scout 9.0.0")

    def test_throughput_cli(self):
        import json
        root = Path(__file__).resolve().parents[1]
        data = subprocess.check_output([
            sys.executable, "-B", root / "scripts/scout.py", "throughput",
            root / "examples/throughput.json", "--json",
        ])
        self.assertEqual(json.loads(data)["per_million_tokens"], 0.5)

    def test_delivery_ranking_and_holds(self):
        from screen import screen, timestamp
        import json
        base = Path(__file__).resolve().parents[1]
        batch = json.loads((base / "examples/batch.json").read_text())
        first = batch["candidates"][0]
        first.update(route={}, lean={}, reduction={}, difficulty=1)
        first["feasibility"].update(tested_locked=True, rules="checked", imports_allowed=True,
                                    evidence="pinned test")
        other = dict(first, id="demo-harder", difficulty=99, feasibility={"artifact_bytes": 1024},
                     route={"level": 1, "evidence": "complete proof"})
        large = dict(other, id="demo-large", feasibility={"artifact_bytes": 524289})
        unknown = dict(other, id="demo-unknown", feasibility={})
        batch["candidates"] = [first, other, large, unknown]
        rows = screen(batch, timestamp("2026-01-01T12:05:00Z"), 15)
        self.assertEqual([r["status"] for r in rows], ["shortlist", "shortlist", "hold", "hold"])
        self.assertEqual([r["id"] for r in rows[:2]], ["demo-harder", "demo-cover"])
        self.assertEqual(rows[0]["score"], 55)
        self.assertIn("document_feasible_compression", rows[2]["missing"])
        self.assertIn("estimate_final_file", rows[3]["missing"])


if __name__ == "__main__":
    unittest.main()
