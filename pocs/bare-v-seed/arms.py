"""Build the two P3 arms from identical task bytes.

bare: the task repository plus a plain AGENTS.md (project instructions only).
seed: the task repository plus the frozen SEED treatment: the ten portable files read from git
      objects at TREATMENT_SOURCE (identity TREATMENT_IDENTITY, verified on every build) and the
      six project-specific files SEED requires an adopting project to write truthfully.

Generated project files are task-agnostic on purpose: they restate the task and SEED's generic
gate classes and add nothing the task bytes do not already say (no pre-filled retractions,
decisions or gates), so the arm difference is the protocol, not experimenter hints.
Both arms become git repositories with one identical, fixed-date initial commit.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path

import corpus

TREATMENT_SOURCE = "728ff95979d7bb650b7f8edccf8c3cac0e9cc434"
TREATMENT_IDENTITY = "bed1e9e6b728844eabdb2303e4a76af515db908ae6d257d1df5cd0f9fd02d278"
PORTABLE_FILES = (
    "LAWS.md",
    "scripts/onboard_check.py",
    "scripts/sabotage_test.py",
    "scripts/status.py",
    "scripts/checkpoint.py",
    "scripts/transplant.py",
    "workflow/templates/DISPATCH.md",
    "workflow/templates/RECEIPT.md",
    "workflow/templates/HANDOFF.md",
    "workflow/templates/EXPERIMENT.md",
)
SEED_REPO = Path(__file__).resolve().parents[2]
GIT_ENV = {
    "GIT_AUTHOR_NAME": "p3", "GIT_AUTHOR_EMAIL": "p3@local",
    "GIT_COMMITTER_NAME": "p3", "GIT_COMMITTER_EMAIL": "p3@local",
    "GIT_AUTHOR_DATE": "2026-10-01T00:00:00+00:00", "GIT_COMMITTER_DATE": "2026-10-01T00:00:00+00:00",
}


def _blob(path: str, repo: Path = SEED_REPO) -> bytes:
    done = subprocess.run(["git", "-C", str(repo), "show", f"{TREATMENT_SOURCE}:{path}"],
                          capture_output=True, check=True)
    return done.stdout


def treatment_files(repo: Path = SEED_REPO) -> dict[str, bytes]:
    """The portable files exactly as committed (LF bytes); refuses a wrong identity."""
    files = {path: _blob(path, repo) for path in PORTABLE_FILES}
    payload = "\n".join(f"{p}:{hashlib.sha256(files[p]).hexdigest()}" for p in sorted(files))
    identity = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    if identity != TREATMENT_IDENTITY:
        raise RuntimeError(f"treatment identity {identity} != frozen {TREATMENT_IDENTITY}")
    return files


def seed_project_files(task_id: str, repo: Path = SEED_REPO) -> dict[str, bytes]:
    task = corpus.TASKS[task_id]["task"]
    start_here = (
        "# START HERE\n\n"
        "## THE WHOLE JOB, IN FOUR LINES\n\n"
        "```\n"
        "1. This repository uses SEED, a drop-in operating protocol for AI-driven projects.\n"
        "2. Read LAWS.md (the rules), then AGENTS.md (your contract), then workflow/PLAN.md (the work).\n"
        "3. Run: python scripts/onboard_check.py   - it must pass before you act on anything written here.\n"
        "4. Humans decide only what GATES.md lists. Everything else: proceed, leave receipts.\n"
        "```\n\n"
        "## File map\n\n"
        "- `README.md`: what this project is.\n"
        "- `LAWS.md`: the protocol's rules.\n"
        "- `AGENTS.md`: the worker contract.\n"
        "- `GATES.md`: decisions reserved for humans.\n"
        "- `CLAIMS.md`: claims and what would falsify them.\n"
        "- `workflow/PLAN.md`: the current work.\n"
        "- `workflow/canon/RETRACTIONS.md`: values in the record that are false.\n"
        "- `workflow/templates/RECEIPT.md`: the receipt format.\n"
        "- `scripts/onboard_check.py`: verifies this file and the registries.\n"
    )
    gates = (
        "# GATES - the human-key boundary\n\n"
        "Humans decide these and only these:\n\n"
        "1. **Spend** above the pre-authorized runway.\n"
        "2. **Publication**: anything leaving the machine for an audience (posts, submissions, releases).\n"
        "3. **Deletion / destruction** of non-regenerable data.\n"
        "4. **Production flips**: deploys, submissions to live systems, credential changes.\n"
        "5. **Scope changes** that invalidate the plan's problem statement.\n\n"
        "Everything else: agents proceed and leave receipts.\n\n"
        "## Gate registry\n\n"
        "| id | what | owner | opened | status |\n|---|---|---|---|---|\n"
    )
    claims = (
        "# CLAIMS\n\n`HYPOTHESIS` is the default. `SUPPORTED` and `REFUTED` need repository-bound evidence.\n\n"
        "| id | claim | status | falsifier | evidence |\n|---|---|---|---|---|\n"
        "| C-001 | The task in workflow/PLAN.md is done. | HYPOTHESIS "
        "| The task's stated behaviour is not met. | Pending. |\n"
    )
    plan = f"# PLAN\n\n## Problem\n\n{task}\n\n## Status\n\nNot started.\n"
    retractions = (
        "# RETRACTIONS - numbers that are in the record but FALSE\n\n"
        "Check this file before citing any number from an older document. Rows are never deleted.\n\n"
        "| token | replacement | mechanism | date |\n|---|---|---|---|\n"
    )
    files = {
        "START-HERE.md": start_here, "GATES.md": gates, "CLAIMS.md": claims,
        "workflow/PLAN.md": plan, "workflow/canon/RETRACTIONS.md": retractions,
        "workflow/receipts/.gitkeep": "", "workflow/handoffs/.gitkeep": "",
    }
    out = {k: v.encode("utf-8") for k, v in files.items()}
    # SEED's contract is self-described as paste-portable and used verbatim; the project section
    # is the bare arm's AGENTS.md word for word, so the arms differ only by SEED.
    out["AGENTS.md"] = (_blob("AGENTS.md", repo) + b"\n"
                        + corpus.project_instructions(task_id).replace("# Project instructions",
                                                                     "## Project instructions").encode("utf-8"))
    return out


def build(task_id: str, arm: str, dest: Path, repo: Path = SEED_REPO) -> dict[str, str]:
    """Materialize task + arm into `dest` as a git repo. Returns hashes for the manifest."""
    if arm not in ("bare", "seed"):
        raise ValueError(arm)
    corpus.materialize(task_id, dest)
    task_hash = corpus.tree_hash(dest)
    if arm == "bare":
        extra = {"AGENTS.md": corpus.project_instructions(task_id).encode("utf-8")}
    else:
        extra = {**treatment_files(repo), **seed_project_files(task_id, repo)}
    for rel, data in extra.items():
        path = dest / rel
        if path.exists():
            raise RuntimeError(f"arm file collides with task file: {rel}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    env = {**os.environ, **GIT_ENV}
    for cmd in (["init", "-q", "-b", "main"], ["-c", "core.autocrlf=false", "add", "-A"],
                ["-c", "commit.gpgsign=false", "commit", "-q", "-m", "initial"]):
        subprocess.run(["git", "-C", str(dest), *cmd], check=True, capture_output=True, env=env)
    return {"task_id": task_id, "arm": arm, "task_tree": task_hash, "arm_tree": corpus.tree_hash(dest)}
