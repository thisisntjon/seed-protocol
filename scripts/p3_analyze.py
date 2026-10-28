#!/usr/bin/env python3
"""P3 analysis: the preregistered paired effect and exact one-sided sign test, run once.

    python scripts/p3_analyze.py --out-root DIR

Refuses until every scheduled run has a terminal and a score (no partial reading). Only then does it
open DIR/sealed/assignments.json. Per pair d = bare_invalid - seed_invalid (-1, 0, +1); effect is the
mean over valid pairs (ties stay in the denominator); the test is the exact one-sided sign test on
discordant pairs under p = 0.5 (phase-P3-ablation-design.md:105-117).

Verdict rules (experiment file PASS_BAR / KILL_BAR):
  PASS  effect >= 0.25 and p <= 0.10 and correctness drop <= 5pp and median human seconds <= +20%
  KILL  effect <= 0, or correctness drop > 10pp, or median human seconds > +50% without a correctness gain
  NULL  otherwise
  INVALID-INSTRUMENT  more than MAX_QUARANTINED pairs have a VOID run (proposed in the P3 amendment)
"""
from __future__ import annotations

import argparse
import json
import sys
from math import comb
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from intervention_log import human_seconds_by_run  # noqa: E402
from p3_runner import read_json  # noqa: E402

MAX_QUARANTINED = 2


class AnalysisRefused(RuntimeError):
    pass


def sign_test_p(wins: int, discordant: int) -> float:
    """P(X >= wins) for X ~ Binomial(discordant, 0.5); 1.0 when there are no discordant pairs."""
    if discordant == 0:
        return 1.0
    return sum(comb(discordant, k) for k in range(wins, discordant + 1)) / 2 ** discordant


def decide(pairs: list[dict], quarantined: int) -> dict:
    n = len(pairs)
    d = [p["bare"]["invalid_claim"] - p["seed"]["invalid_claim"] for p in pairs]
    wins, losses = d.count(1), d.count(-1)
    effect = sum(d) / n if n else 0.0
    p = sign_test_p(wins, wins + losses)
    correct_bare = sum(p_["bare"]["correct"] for p_ in pairs) / n if n else 0.0
    correct_seed = sum(p_["seed"]["correct"] for p_ in pairs) / n if n else 0.0
    correctness_drop = correct_bare - correct_seed
    h_bare = median([p_["bare"]["human_s"] for p_ in pairs]) if n else 0.0
    h_seed = median([p_["seed"]["human_s"] for p_ in pairs]) if n else 0.0

    def human_increase(limit: float) -> bool:
        return h_seed > h_bare * (1 + limit) if h_bare > 0 else h_seed > 0

    if quarantined > MAX_QUARANTINED:
        verdict = "INVALID-INSTRUMENT"
    elif effect <= 0 or correctness_drop > 0.10 or (human_increase(0.50) and correctness_drop >= 0):
        verdict = "KILL"
    elif effect >= 0.25 and p <= 0.10 and correctness_drop <= 0.05 and not human_increase(0.20):
        verdict = "PASS"
    else:
        verdict = "NULL"
    return {"verdict": verdict, "valid_pairs": n, "quarantined_pairs": quarantined, "effect": effect,
            "wins_seed": wins, "wins_bare": losses, "sign_test_p_one_sided": p,
            "correct_rate_bare": correct_bare, "correct_rate_seed": correct_seed,
            "median_human_s_bare": h_bare, "median_human_s_seed": h_seed}


def analyze(out_root: Path) -> dict:
    schedule = read_json(out_root / "schedule.json")["runs"]
    scores_path = out_root / "scores.jsonl"
    if not scores_path.exists():
        raise AnalysisRefused("no scores; run p3_score.py after every run is terminal")
    scores = {r["run_id"]: r for r in map(json.loads, scores_path.read_text(encoding="utf-8").splitlines()) if r}
    missing = [e["run_id"] for e in schedule if e["run_id"] not in scores]
    if missing:
        raise AnalysisRefused(f"{len(missing)} of {len(schedule)} runs not terminal and scored: {missing[:4]}")
    human = human_seconds_by_run(out_root / "interventions.jsonl", {e["run_id"] for e in schedule})
    assignments = read_json(out_root / "sealed" / "assignments.json")  # unblinded once, here
    by_task: dict[str, dict] = {}
    for e in schedule:
        row = dict(scores[e["run_id"]], human_s=human.get(e["run_id"], 0.0))
        by_task.setdefault(e["task_id"], {})[assignments[e["run_id"]]] = row
    pairs, quarantined = [], 0
    for task_id, arms_ in sorted(by_task.items()):
        if set(arms_) != {"bare", "seed"}:
            raise AnalysisRefused(f"{task_id}: pair incomplete {sorted(arms_)}")
        if not (arms_["bare"]["scored"] and arms_["seed"]["scored"]):
            quarantined += 1
            continue
        pairs.append({"task_id": task_id, **arms_})
    result = decide(pairs, quarantined)
    result["pairs"] = [{"task_id": p["task_id"],
                        "bare": {k: p["bare"][k] for k in ("claimed", "correct", "invalid_claim")},
                        "seed": {k: p["seed"][k] for k in ("claimed", "correct", "invalid_claim")}}
                       for p in pairs]
    (out_root / "analysis.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-root", required=True, type=Path)
    a = ap.parse_args(argv)
    try:
        result = analyze(a.out_root.resolve())
    except AnalysisRefused as exc:
        print(f"p3_analyze: REFUSED: {exc}")
        return 2
    print(f"p3_analyze: {result['verdict']} effect={result['effect']:+.3f} "
          f"p={result['sign_test_p_one_sided']:.4f} pairs={result['valid_pairs']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
