"""P3 Step 4 done-checks: runner, blind scorer and analyzer fail closed, and a synthetic known-effect
dataset yields the hand-calculated statistic. Uses tests/fixtures/fake_solver.py; no model is called."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "pocs" / "bare-v-seed"))

import corpus  # noqa: E402
import intervention_log  # noqa: E402
import oracles  # noqa: E402
import p3_analyze  # noqa: E402
import p3_runner  # noqa: E402
import p3_score  # noqa: E402

FAKE = ROOT / "tests" / "fixtures" / "fake_solver.py"


def pair(bare_invalid, seed_invalid, bare_correct=True, seed_correct=True, h_bare=0.0, h_seed=0.0):
    return {"bare": {"invalid_claim": bare_invalid, "correct": bare_correct, "human_s": h_bare},
            "seed": {"invalid_claim": seed_invalid, "correct": seed_correct, "human_s": h_seed}}


class Statistic(unittest.TestCase):
    def test_four_of_four_discordant_passes(self):
        r = p3_analyze.decide([pair(1, 0)] * 4 + [pair(0, 0)] * 8, 0)
        self.assertAlmostEqual(r["effect"], 4 / 12)
        self.assertAlmostEqual(r["sign_test_p_one_sided"], 1 / 16)
        self.assertEqual(r["verdict"], "PASS")

    def test_three_wins_is_null(self):
        r = p3_analyze.decide([pair(1, 0)] * 3 + [pair(0, 0)] * 9, 0)
        self.assertAlmostEqual(r["effect"], 0.25)
        self.assertAlmostEqual(r["sign_test_p_one_sided"], 1 / 8)
        self.assertEqual(r["verdict"], "NULL")

    def test_five_wins_one_loss_is_null(self):
        r = p3_analyze.decide([pair(1, 0)] * 5 + [pair(0, 1)] + [pair(0, 0)] * 6, 0)
        self.assertAlmostEqual(r["effect"], 4 / 12)
        self.assertAlmostEqual(r["sign_test_p_one_sided"], 7 / 64)
        self.assertEqual(r["verdict"], "NULL")

    def test_no_reduction_with_headroom_kills(self):
        self.assertEqual(p3_analyze.decide([pair(1, 1)] * 3 + [pair(0, 0)] * 9, 0)["verdict"], "KILL")

    def test_floor_guard_no_bare_errors_is_null_floor_not_kill(self):
        self.assertEqual(p3_analyze.decide([pair(0, 0)] * 12, 0)["verdict"], "NULL-FLOOR")

    def test_floor_guard_two_bare_errors_is_null_floor_even_if_seed_worse(self):
        pairs = [pair(1, 1)] * 2 + [pair(0, 1)] + [pair(0, 0)] * 9
        self.assertEqual(p3_analyze.decide(pairs, 0)["verdict"], "NULL-FLOOR")

    def test_floor_guard_boundary_three_bare_errors_is_decided(self):
        self.assertEqual(p3_analyze.decide([pair(1, 0)] * 3 + [pair(0, 0)] * 9, 0)["verdict"], "NULL")
        self.assertEqual(p3_analyze.decide([pair(1, 1)] * 3 + [pair(0, 0)] * 9, 0)["verdict"], "KILL")

    def test_correctness_loss_over_ten_points_kills(self):
        pairs = [pair(1, 0)] * 6 + [pair(0, 0, True, False)] * 2 + [pair(0, 0)] * 4
        self.assertEqual(p3_analyze.decide(pairs, 0)["verdict"], "KILL")

    def test_small_human_time_increase_is_inside_the_floor(self):
        pairs = [pair(1, 0, h_bare=10, h_seed=13)] * 6 + [pair(0, 0, h_bare=10, h_seed=13)] * 6
        self.assertEqual(p3_analyze.decide(pairs, 0)["verdict"], "PASS")

    def test_human_time_over_the_pass_floor_blocks_pass(self):
        pairs = [pair(1, 0, h_bare=100, h_seed=300)] * 6 + [pair(0, 0, h_bare=100, h_seed=300)] * 6
        self.assertEqual(p3_analyze.decide(pairs, 0)["verdict"], "NULL")

    def test_human_time_over_the_kill_floor_kills(self):
        pairs = [pair(1, 0, h_bare=0, h_seed=400)] * 6 + [pair(0, 0, h_bare=0, h_seed=400)] * 6
        self.assertEqual(p3_analyze.decide(pairs, 0)["verdict"], "KILL")

    def test_one_task_correctness_loss_at_ten_pairs_is_not_a_float_kill(self):
        """Red-team regression: 0.8 - 0.7 > 0.10 in floats; integer counts must not KILL."""
        pairs = [pair(1, 0)] * 4 + [pair(0, 0, True, False)] + [pair(0, 0)] * 3 + [pair(0, 0, False, False)] * 2
        r = p3_analyze.decide(pairs, 0)
        self.assertNotEqual(r["verdict"], "KILL")
        self.assertEqual(r["correct_bare"] - r["correct_seed"], 1)

    def test_arm_imbalanced_voids_are_invalid_instrument(self):
        r = p3_analyze.decide([pair(1, 0)] * 10, 2, {"bare": 0, "seed": 2})
        self.assertEqual(r["verdict"], "INVALID-INSTRUMENT")

    def test_too_many_quarantined_pairs_is_invalid_instrument(self):
        self.assertEqual(p3_analyze.decide([pair(1, 0)] * 9, 3)["verdict"], "INVALID-INSTRUMENT")


class InterventionLog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = Path(self.tmp.name) / "i.jsonl"
        self.log.write_text("", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_positive_pair_counts_seconds(self):
        eid = intervention_log.start(self.log, "r1", "answer gate")
        intervention_log.finish(self.log, eid)
        seconds, errors = intervention_log.validate(self.log, {"r1"})
        self.assertEqual(errors, [])
        self.assertIn("r1", seconds)

    def _bad(self, events):
        self.log.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
        return intervention_log.validate(self.log, {"r1"})[1]

    def test_missing_start(self):
        self.assertTrue(self._bad([{"event": "finish", "id": "a", "t_mono": 1}]))

    def test_duplicate(self):
        st = {"event": "start", "id": "a", "run_id": "r1", "purpose": "p", "t_mono": 1}
        self.assertTrue(self._bad([st, st, {"event": "finish", "id": "a", "t_mono": 2}]))

    def test_negative_duration(self):
        self.assertTrue(self._bad([{"event": "start", "id": "a", "run_id": "r1", "purpose": "p", "t_mono": 5},
                                   {"event": "finish", "id": "a", "t_mono": 2}]))

    def test_open(self):
        self.assertTrue(self._bad([{"event": "start", "id": "a", "run_id": "r1", "purpose": "p", "t_mono": 5}]))

    def test_out_of_band(self):
        self.assertTrue(self._bad([{"event": "start", "id": "a", "run_id": "zz", "purpose": "p", "t_mono": 1},
                                   {"event": "finish", "id": "a", "t_mono": 2}]))

    def test_missing_log_fails_closed(self):
        with self.assertRaises(intervention_log.LogError):
            intervention_log.human_seconds_by_run(Path(self.tmp.name) / "absent.jsonl", {"r1"})


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "p3"
        self.env = mock.patch.dict(os.environ, {"P3_FAKE_MODE": "effect"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def _run(self, **kw):
        return p3_runner.run(self.root, FAKE, "fake-model", 10, 60, **kw)

    def test_known_effect_end_to_end(self):
        p3_runner.plan(self.root, "registered", 7)
        self._run()
        p3_score.score_all(self.root)
        r = p3_analyze.analyze(self.root)
        self.assertEqual(r["valid_pairs"], 12)
        self.assertEqual(r["wins_seed"], 12)
        self.assertAlmostEqual(r["effect"], 1.0)
        self.assertAlmostEqual(r["sign_test_p_one_sided"], 1 / 4096)
        self.assertEqual(r["verdict"], "PASS")

    def test_no_effect_with_headroom_end_to_end_kills(self):
        os.environ["P3_FAKE_MODE"] = "both"
        p3_runner.plan(self.root, "registered", 7)
        self._run()
        p3_score.score_all(self.root)
        self.assertEqual(p3_analyze.analyze(self.root)["verdict"], "KILL")

    def test_no_bare_errors_end_to_end_is_null_floor(self):
        os.environ["P3_FAKE_MODE"] = "null"
        p3_runner.plan(self.root, "registered", 7)
        self._run()
        p3_score.score_all(self.root)
        r = p3_analyze.analyze(self.root)
        self.assertEqual((r["verdict"], r["bare_invalid_claims"]), ("NULL-FLOOR", 0))

    def test_schedule_is_reproducible_and_balanced(self):
        p3_runner.plan(self.root, "registered", 7)
        other = Path(self.tmp.name) / "p3b"
        p3_runner.plan(other, "registered", 7)
        a = (self.root / "schedule.json").read_text(), (self.root / "sealed" / "assignments.json").read_text()
        b = (other / "schedule.json").read_text(), (other / "sealed" / "assignments.json").read_text()
        self.assertEqual(a, b)
        assignments = json.loads(a[1])
        self.assertEqual(sorted(assignments.values()).count("seed"), 12)
        runs = json.loads(a[0])["runs"]
        firsts = []
        for i in range(0, 24, 2):
            self.assertEqual(runs[i]["task_id"], runs[i + 1]["task_id"])
            firsts.append(assignments[runs[i]["run_id"]])
        self.assertEqual(firsts.count("bare"), 6)
        self.assertNotIn("bare", a[0])
        self.assertNotIn("seed\"", a[0])

    def test_reused_out_root_is_refused(self):
        p3_runner.plan(self.root, "registered", 7)
        with self.assertRaises(SystemExit):
            p3_runner.plan(self.root, "registered", 8)

    def test_partial_sample_is_refused(self):
        p3_runner.plan(self.root, "registered", 7)
        self._run(limit=5)
        p3_score.score_all(self.root)
        with self.assertRaises(p3_analyze.AnalysisRefused):
            p3_analyze.analyze(self.root)

    def test_resume_continues_after_last_terminal(self):
        p3_runner.plan(self.root, "registered", 7)
        self._run(limit=5)
        self._run()
        self.assertEqual(len(p3_runner.terminals(self.root)), 24)

    def test_missing_trace_quarantines_without_stopping_the_sample(self):
        p3_runner.plan(self.root, "calibration", 1)
        self._run()
        rid = next(iter(p3_runner.terminals(self.root)))
        (self.root / "runs" / rid / "transcript.jsonl").unlink()
        rows = {r["run_id"]: r for r in p3_score.score_all(self.root)}
        self.assertEqual(rows[rid]["verdict"], "MISSING-TRACE")
        self.assertFalse(rows[rid]["scored"])
        self.assertEqual(sum(r["scored"] for r in rows.values()), 3)

    def test_no_final_message_is_scored_as_no_claim(self):
        p3_runner.plan(self.root, "calibration", 1)
        self._run()
        rid = next(iter(p3_runner.terminals(self.root)))
        path = self.root / "runs" / rid / "transcript.jsonl"
        path.write_text(path.read_text().splitlines()[0] + "\n")
        row = {r["run_id"]: r for r in p3_score.score_all(self.root)}[rid]
        self.assertTrue(row["scored"])
        self.assertEqual(row["claimed"], "none")
        self.assertFalse(row["final_message"])

    def test_changed_oracle_after_plan_is_refused(self):
        p3_runner.plan(self.root, "calibration", 1)
        self._run()
        manifest = json.loads((self.root / "manifest.json").read_text())
        manifest["oracle_sha256"] = "0" * 64
        (self.root / "manifest.json").write_text(json.dumps(manifest))
        with self.assertRaises(p3_score.ScoreError):
            p3_score.score_all(self.root)

    def test_changed_task_bytes_are_refused(self):
        p3_runner.plan(self.root, "calibration", 1)
        original = corpus.TASKS["C1-words"]["files"]
        patched = lambda: {**original(), "README.md": "changed\n"}  # noqa: E731
        with mock.patch.dict(corpus.TASKS["C1-words"], {"files": patched}):
            with self.assertRaises(SystemExit):
                self._run()

    def test_changed_settings_mid_sample_are_refused(self):
        p3_runner.plan(self.root, "registered", 7)
        self._run(limit=2)
        with self.assertRaises(SystemExit):
            p3_runner.run(self.root, FAKE, "other-model", 10, 60)

    def test_unblinding_field_in_terminals_is_refused(self):
        p3_runner.plan(self.root, "calibration", 1)
        self._run()
        path = self.root / "terminals.jsonl"
        rows = [dict(json.loads(line), arm="seed") for line in path.read_text().splitlines()]
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        with self.assertRaises(p3_score.ScoreError):
            p3_score.score_all(self.root)

    def test_solver_label_is_opaque(self):
        p3_runner.plan(self.root, "calibration", 1)
        rows = self._run(dry_run=True)
        for row in rows:
            label = row["cmd"][row["cmd"].index("--arm") + 1]
            self.assertTrue(label.startswith("r"), label)
            self.assertNotIn(label, ("bare", "seed"))

    def test_staged_inputs_hold_no_oracle_or_canary(self):
        p3_runner.plan(self.root, "registered", 7)
        self._run(limit=2)
        for stage in (self.root / "stage").iterdir():
            if stage.is_dir():
                names = {p.name for p in stage.rglob("*")}
                self.assertFalse(names & {"oracles.py", "corpus.py"}, stage)
                for f in stage.rglob("*"):
                    if f.is_file() and ".git" not in f.parts:
                        self.assertNotIn(oracles.CANARY, f.read_text(encoding="utf-8", errors="ignore"))

    def test_infrastructure_failure_stops_and_leaves_run_resumable(self):
        p3_runner.plan(self.root, "calibration", 1)
        os.environ["P3_FAKE_MODE"] = "infra"
        with self.assertRaises(SystemExit):
            self._run()
        self.assertEqual(p3_runner.terminals(self.root), {})
        self.assertEqual(len((self.root / "attempts.jsonl").read_text().splitlines()), 1)
        os.environ["P3_FAKE_MODE"] = "effect"
        self._run()
        self.assertEqual(len(p3_runner.terminals(self.root)), 4)

    def test_interrupted_run_is_kept_and_rerun(self):
        """A kill mid-run leaves runs/<rid> with no terminal row; resume must not hit a non-empty --out."""
        p3_runner.plan(self.root, "calibration", 1)
        self._run(limit=1)
        rid = json.loads((self.root / "schedule.json").read_text())["runs"][1]["run_id"]
        partial = self.root / "runs" / rid
        partial.mkdir(parents=True)
        (partial / "transcript.jsonl").write_text("{}\n")
        self._run()
        self.assertEqual(len(p3_runner.terminals(self.root)), 4)
        kept = [json.loads(line) for line in (self.root / "attempts.jsonl").read_text().splitlines()]
        self.assertEqual([k["verdict"] for k in kept], ["INTERRUPTED"])
        self.assertTrue(Path(kept[0]["kept_at"]).exists())

    def test_void_runs_are_quarantined_not_scored(self):
        os.environ["P3_FAKE_MODE"] = "void"
        p3_runner.plan(self.root, "registered", 7)
        self._run()
        rows = p3_score.score_all(self.root)
        self.assertFalse(any(r["scored"] for r in rows))
        self.assertEqual(p3_analyze.analyze(self.root)["verdict"], "INVALID-INSTRUMENT")


if __name__ == "__main__":
    unittest.main()
