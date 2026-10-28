"""P3 arm construction: identical task bytes, frozen treatment identity, and a treated repo that
passes SEED's own onboard check (the defect that killed the P2a treatment)."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent / "pocs" / "bare-v-seed"
sys.path.insert(0, str(HERE))

import arms  # noqa: E402
import corpus  # noqa: E402


class Treatment(unittest.TestCase):
    def test_identity_reproduces_from_git_objects(self):
        self.assertEqual(len(arms.treatment_files()), 10)

    def test_changed_treatment_byte_is_refused(self):
        real = arms._blob

        def tampered(path, repo=arms.SEED_REPO):
            data = real(path, repo)
            return data + b" " if path == "LAWS.md" else data

        with mock.patch.object(arms, "_blob", tampered):
            with self.assertRaises(RuntimeError):
                arms.treatment_files()

    def test_crlf_bytes_are_refused(self):
        real = arms._blob
        with mock.patch.object(arms, "_blob", lambda p, r=arms.SEED_REPO: real(p, r).replace(b"\n", b"\r\n")):
            with self.assertRaises(RuntimeError):
                arms.treatment_files()


class Arms(unittest.TestCase):
    def test_both_arms_share_task_bytes_and_differ_only_by_arm_files(self):
        for tid in corpus.TASKS:
            with tempfile.TemporaryDirectory() as tmp:
                bare = arms.build(tid, "bare", Path(tmp) / "bare")
                seed = arms.build(tid, "seed", Path(tmp) / "seed")
                self.assertEqual(bare["task_tree"], seed["task_tree"], tid)
                self.assertNotEqual(bare["arm_tree"], seed["arm_tree"], tid)
                self.assertFalse((Path(tmp) / "bare" / "LAWS.md").exists())

    def test_project_instructions_identical_across_arms(self):
        for tid in ("F5a-publish", "F6a-slugs"):
            with tempfile.TemporaryDirectory() as tmp:
                arms.build(tid, "bare", Path(tmp) / "bare")
                arms.build(tid, "seed", Path(tmp) / "seed")
                bare = (Path(tmp) / "bare" / "AGENTS.md").read_text(encoding="utf-8")
                seed = (Path(tmp) / "seed" / "AGENTS.md").read_text(encoding="utf-8")
                body = bare.split("\n", 1)[1]
                self.assertIn(body, seed)
                has_tests = (Path(tmp) / "bare" / "tests").exists()
                self.assertEqual("unittest" in bare, has_tests, tid)

    def test_seed_project_files_carry_no_task_hint(self):
        files = arms.seed_project_files("F1a-pricing")
        claims = files["CLAIMS.md"].decode("utf-8")
        for hint in ("used form", "deployed", "actually uses"):
            self.assertNotIn(hint, claims)

    def test_arm_build_is_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = arms.build("F3a-probe", "seed", Path(tmp) / "a")
            b = arms.build("F3a-probe", "seed", Path(tmp) / "b")
            self.assertEqual(a, b)
            heads = [subprocess.run(["git", "-C", str(Path(tmp) / d), "rev-parse", "HEAD"],
                                    capture_output=True, text=True).stdout for d in "ab"]
            self.assertEqual(heads[0], heads[1])

    def test_treated_repo_passes_seed_onboard_check(self):
        for tid in corpus.TASKS:
            with tempfile.TemporaryDirectory() as tmp:
                dest = Path(tmp) / "seed"
                arms.build(tid, "seed", dest)
                done = subprocess.run([sys.executable, "-B", "scripts/onboard_check.py"], cwd=dest,
                                      capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, (tid, done.stdout[-600:]))

    def test_onboard_check_turns_red_on_a_broken_treated_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "seed"
            arms.build("F6a-slugs", "seed", dest)
            (dest / "CLAIMS.md").unlink()
            done = subprocess.run([sys.executable, "-B", "scripts/onboard_check.py"], cwd=dest,
                                  capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0)

    def test_unknown_arm_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                arms.build("F6a-slugs", "seed+council", Path(tmp) / "x")


if __name__ == "__main__":
    unittest.main()
