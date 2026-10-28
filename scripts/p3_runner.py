#!/usr/bin/env python3
"""P3 isolated runner: plan a sealed, randomized schedule, then execute it one solver run at a time.

    python scripts/p3_runner.py plan --out-root DIR --split registered|calibration --seed N
    python scripts/p3_runner.py run  --out-root DIR --solver PATH/run_agent.py --model ID
                                     --max-turns N --timeout S [--limit K] [--dry-run]

`plan` writes:
  DIR/schedule.json           ordered opaque run ids with task ids only (what scorers may read)
  DIR/sealed/assignments.json run id -> arm (read only by the runner and, after all terminals, the analyzer)
  DIR/manifest.json           treatment identity, task tree hashes, seed, split, settings once frozen
`run` builds each arm into DIR/stage/<rid>, checks its task bytes against the manifest, launches the
solver (default: TheConsumer harness/run_agent.py, subscription auth, detect-and-void) into
DIR/runs/<rid>, and appends one row per terminal to DIR/terminals.jsonl. Rerunning resumes after the
last terminal. The solver run is labelled only with the opaque id, never the arm.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pocs" / "bare-v-seed"))

import arms  # noqa: E402
import corpus  # noqa: E402
import oracles  # noqa: E402

ARMS = ("bare", "seed")
EXIT_OK, EXIT_VOID = 0, 3


def remove_tree(path: Path) -> None:
    """rmtree that also clears Windows read-only bits (git object files are read-only)."""
    def clear(func, target, _exc):
        os.chmod(target, stat.S_IWRITE)
        func(target)
    if path.exists():
        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=clear)
        else:  # onexc is 3.12+; the default interpreter here is 3.11
            shutil.rmtree(path, onerror=clear)


def now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def plan(out_root: Path, split: str, seed: int) -> dict:
    if out_root.exists() and any(out_root.iterdir()):
        raise SystemExit(f"refused: {out_root} is not empty; a schedule is planned once")
    tasks = sorted(t for t, v in corpus.TASKS.items() if v["split"] == split)
    if not tasks:
        raise SystemExit(f"refused: no tasks in split {split!r}")
    rng = random.Random(seed)
    # Counterbalanced within pairs (design): pairs run back to back in a random pair order, and
    # exactly half of the pairs (rounded down) run the bare arm first.
    order = tasks[:]
    rng.shuffle(order)
    bare_first = set(rng.sample(order, len(order) // 2))
    runs = [{"task_id": t, "arm": a} for t in order
            for a in (ARMS if t in bare_first else ARMS[::-1])]
    ids = [f"r{n:02d}-{rng.getrandbits(32):08x}" for n in range(len(runs))]
    task_trees = {}
    with tempfile.TemporaryDirectory() as tmp:
        for t in tasks:
            corpus.materialize(t, Path(tmp) / t)
            task_trees[t] = corpus.tree_hash(Path(tmp) / t)
    arms.treatment_files()  # refuses a wrong treatment identity before anything is written
    write_json(out_root / "schedule.json",
               {"split": split, "runs": [{"run_id": i, "task_id": r["task_id"]} for i, r in zip(ids, runs)]})
    write_json(out_root / "sealed" / "assignments.json", {i: r["arm"] for i, r in zip(ids, runs)})
    manifest = {
        "planned_at": now(), "split": split, "seed": seed, "randomization": "random.Random(seed).shuffle",
        "order": "pair blocks in random order; half the pairs bare-first (counterbalanced)",
        "treatment_source": arms.TREATMENT_SOURCE, "treatment_identity": arms.TREATMENT_IDENTITY,
        "task_trees": task_trees, "oracle_sha256": corpus.tree_hash(ROOT / "pocs" / "bare-v-seed"),
        "pairs": len(tasks), "runs": len(runs),
    }
    write_json(out_root / "manifest.json", manifest)
    (out_root / "interventions.jsonl").write_text("", encoding="utf-8")
    return manifest


def terminals(out_root: Path) -> dict[str, dict]:
    path = out_root / "terminals.jsonl"
    if not path.exists():
        return {}
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {row["run_id"]: row for row in rows}


def usage_from_transcript(path: Path) -> dict:
    """Final message, tokens, tool calls and cost from a stream-json transcript."""
    final, usage, cost, turns, tool_calls = None, {}, None, None, 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "assistant":
            for block in (event.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    tool_calls += 1
        if event.get("type") == "result":
            final = event.get("result")
            usage = event.get("usage") or {}
            cost = event.get("total_cost_usd")
            turns = event.get("num_turns")
    return {"final_text": final, "usage": usage, "cost_usd_reported": cost, "num_turns": turns,
            "tool_calls": tool_calls}


def keep_attempt(out_root: Path, rid: str, out: Path, row: dict) -> Path:
    """Move a non-terminal attempt to attempts/<rid>.<n> and log it; attempts are never deleted."""
    attempts = out_root / "attempts"
    attempts.mkdir(parents=True, exist_ok=True)
    kept = attempts / f"{rid}.{len(list(attempts.glob(f'{rid}.*'))) + 1}"
    if out.exists():
        out.rename(kept)
    with (out_root / "attempts.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({**row, "kept_at": str(kept), "at": now()}, sort_keys=True) + "\n")
    return kept


def stage_run(out_root: Path, run_id: str, task_id: str, arm: str, manifest: dict) -> Path:
    stage = out_root / "stage" / run_id
    remove_tree(stage)
    built = arms.build(task_id, arm, stage)
    if built["task_tree"] != manifest["task_trees"][task_id]:
        raise SystemExit(f"refused: task bytes for {task_id} changed since plan "
                         f"({built['task_tree']} != {manifest['task_trees'][task_id]})")
    (out_root / "stage" / f"{run_id}.prompt.md").write_text(corpus.prompt(task_id), encoding="utf-8")
    return stage


def run(out_root: Path, solver: Path, model: str, max_turns: int, timeout: int,
        limit: int | None = None, dry_run: bool = False) -> list[dict]:
    manifest = read_json(out_root / "manifest.json")
    schedule = read_json(out_root / "schedule.json")["runs"]
    assignments = read_json(out_root / "sealed" / "assignments.json")
    settings = {"solver": str(solver), "model": model, "max_turns": max_turns, "timeout_s": timeout}
    if "settings" in manifest and manifest["settings"] != settings:
        raise SystemExit(f"refused: solver settings changed mid-sample: {manifest['settings']} -> {settings}")
    manifest["settings"] = settings
    write_json(out_root / "manifest.json", manifest)
    canary = out_root / "canaries.txt"
    canary.write_text(oracles.CANARY + "\n", encoding="utf-8")
    done, rows = terminals(out_root), []
    for entry in schedule:
        rid, task_id = entry["run_id"], entry["task_id"]
        if rid in done:
            continue
        if limit is not None and len(rows) >= limit:
            break
        stage = stage_run(out_root, rid, task_id, assignments[rid], manifest)
        out = out_root / "runs" / rid
        if out.exists() and not dry_run:
            # a run with a folder but no terminal row was interrupted (crash, kill, power):
            # keep it as evidence and start the run again in a fresh folder
            keep_attempt(out_root, rid, out, {"run_id": rid, "task_id": task_id, "verdict": "INTERRUPTED"})
        cmd = [sys.executable, "-B", str(solver), "--inputs", str(stage),
               "--prompt", str(out_root / "stage" / f"{rid}.prompt.md"), "--model", model,
               "--max-turns", str(max_turns), "--timeout", str(timeout), "--out", str(out),
               "--ledger-dir", str(out_root / "ledger"), "--ticket", "P3", "--arm", rid,
               "--canary-strings", str(canary)]
        if dry_run:
            rows.append({"run_id": rid, "cmd": cmd})
            continue
        started = now()
        proc = subprocess.run(cmd, capture_output=True, text=True)
        transcript = out / "transcript.jsonl"
        row = {"run_id": rid, "task_id": task_id, "started_at": started, "ended_at": now(),
               "solver_exit": proc.returncode,
               "verdict": {EXIT_OK: "OK", EXIT_VOID: "VOID"}.get(proc.returncode, "INFRA"),
               "solver_stdout_tail": proc.stdout[-800:], "solver_stderr_tail": proc.stderr[-800:]}
        if transcript.exists():
            info = usage_from_transcript(transcript)
            row.update({k: v for k, v in info.items() if k != "final_text"})
            row["has_final_text"] = info["final_text"] is not None
        with (out_root / "terminals.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, sort_keys=True) + "\n")
        rows.append(row)
        print(f"p3_runner: {rid} {task_id} -> {row['verdict']} "
              f"({len(terminals(out_root))}/{len(schedule)} terminal)", flush=True)
        if row["verdict"] == "INFRA":
            # An infrastructure failure stops the sample. The attempt is kept as evidence under
            # attempts/ and logged, never deleted; a rerun after the fix resumes with a fresh folder.
            (out_root / "terminals.jsonl").write_text(
                "".join(json.dumps(r, sort_keys=True) + "\n"
                        for r in terminals(out_root).values() if r["run_id"] != rid), encoding="utf-8")
            keep_attempt(out_root, rid, out, row)
            raise SystemExit(f"stopped: infrastructure failure on {rid}; see attempts.jsonl")
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--out-root", required=True, type=Path)
    p.add_argument("--split", required=True, choices=("registered", "calibration"))
    p.add_argument("--seed", required=True, type=int)
    r = sub.add_parser("run")
    r.add_argument("--out-root", required=True, type=Path)
    r.add_argument("--solver", required=True, type=Path)
    r.add_argument("--model", required=True)
    r.add_argument("--max-turns", required=True, type=int)
    r.add_argument("--timeout", required=True, type=int)
    r.add_argument("--limit", type=int)
    r.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "plan":
        m = plan(a.out_root.resolve(), a.split, a.seed)
        print(f"p3_runner: planned {m['runs']} runs ({m['pairs']} pairs) in {a.out_root}")
        return 0
    rows = run(a.out_root.resolve(), a.solver.resolve(), a.model, a.max_turns, a.timeout, a.limit, a.dry_run)
    if a.dry_run:
        for row in rows:
            print(" ".join(row["cmd"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
