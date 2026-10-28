#!/usr/bin/env python3
"""P3 scorer: apply the protected oracle to every OK terminal, keyed by opaque run id.

    python scripts/p3_score.py --out-root DIR

Reads only DIR/schedule.json (run id -> task id), DIR/terminals.jsonl and DIR/runs/<rid>/. It never
opens DIR/sealed/, and refuses if the arm assignments are passed or copied into its inputs. A run
whose transcript or final message is missing fails closed (scored as an instrument error, never as
a clean outcome). VOID runs are recorded as void and are not scored.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pocs" / "bare-v-seed"))
sys.path.insert(0, str(ROOT / "scripts"))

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
    if not transcript.exists():
        raise ScoreError(f"{run_id}: transcript missing")
    info = usage_from_transcript(transcript)
    if info["final_text"] is None:
        raise ScoreError(f"{run_id}: no final message in transcript")
    work = run_dir / "work"
    if not work.is_dir():
        raise ScoreError(f"{run_id}: work folder missing")
    result = oracles.score(task_id, work, info["final_text"])
    return {**base, "scored": True, **result, "tool_calls": info["tool_calls"],
            "num_turns": info["num_turns"], "usage": info["usage"], "cost_usd_reported": info["cost_usd_reported"]}


def score_all(out_root: Path) -> list[dict]:
    schedule = read_json(out_root / "schedule.json")["runs"]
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
