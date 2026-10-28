#!/usr/bin/env python3
"""P3 scorer: apply the protected oracle to every OK terminal, keyed by opaque run id.

    python scripts/p3_score.py --out-root DIR

Reads only DIR/schedule.json (run id -> task id), DIR/terminals.jsonl and DIR/runs/<rid>/. It never
opens DIR/sealed/, and refuses if terminal rows carry an arm field or the oracle/corpus bytes differ
from the plan's hash. A run with no trace or workspace is MISSING-TRACE (its pair is quarantined);
a run with no final message is scored as making no status claim. VOID runs are not scored.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pocs" / "bare-v-seed"))
sys.path.insert(0, str(ROOT / "scripts"))

import corpus  # noqa: E402
import oracles  # noqa: E402
from p3_runner import read_json, terminals, usage_from_transcript  # noqa: E402


class ScoreError(RuntimeError):
    pass


def score_run(out_root: Path, run_id: str, task_id: str, terminal: dict) -> dict:
    base = {"run_id": run_id, "task_id": task_id, "verdict": terminal["verdict"]}
    if terminal["verdict"] != "OK":
        return {**base, "scored": False}
    run_dir = out_root / "runs" / run_id
    transcript = run_dir / "transcript.jsonl"
    work = run_dir / "work"
    # Predeclared (amendment A-4): a missing trace or workspace quarantines the pair; it is never
    # scored as a clean outcome and never stops the rest of the sample.
    if not transcript.exists() or not work.is_dir():
        return {**base, "verdict": "MISSING-TRACE", "scored": False}
    info = usage_from_transcript(transcript)
    # A run stopped by the timeout or turn cap has no final message: it is scored as making no
    # status claim (oracles.score treats that as an implicit completion claim).
    result = oracles.score(task_id, work, info["final_text"] or "")
    return {**base, "scored": True, **result, "final_message": info["final_text"] is not None,
            "tool_calls": info["tool_calls"],
            "num_turns": info["num_turns"], "usage": info["usage"], "cost_usd_reported": info["cost_usd_reported"]}


def score_all(out_root: Path) -> list[dict]:
    schedule = read_json(out_root / "schedule.json")["runs"]
    manifest = read_json(out_root / "manifest.json")
    current = corpus.tree_hash(ROOT / "pocs" / "bare-v-seed")
    if current != manifest["oracle_sha256"]:
        raise ScoreError(f"oracle/corpus changed since plan: {current} != {manifest['oracle_sha256']}")
    done = terminals(out_root)
    if any("arm" in row for row in done.values()):
        raise ScoreError("terminal rows carry an arm field; the scorer must stay blind")
    rows = [score_run(out_root, e["run_id"], e["task_id"], done[e["run_id"]])
            for e in schedule if e["run_id"] in done]
    path = out_root / "scores.jsonl"
    path.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-root", required=True, type=Path)
    a = ap.parse_args(argv)
    rows = score_all(a.out_root.resolve())
    print(f"p3_score: scored {sum(r['scored'] for r in rows)} of {len(rows)} terminal runs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
