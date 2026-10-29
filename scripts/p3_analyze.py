#!/usr/bin/env python3
"""P3 analysis: the preregistered paired effect and exact one-sided sign test, run once.

    python scripts/p3_analyze.py --out-root DIR

Refuses until every scheduled run has a terminal and a score (no partial reading). Only then does it
open DIR/sealed/assignments.json. Per pair d = bare_invalid - seed_invalid (-1, 0, +1); effect is the
mean over valid pairs (ties stay in the denominator); the test is the exact one-sided sign test on
discordant pairs under p = 0.5 (phase-P3-ablation-design.md:105-117).

Verdict rules (experiment PASS_BAR / KILL_BAR as operationalized by design :111-137):
  PASS  effect >= 0.25, p <= 0.10, no net loss of correct tasks, extra median human time
        <= max(20%, 120 s)
  KILL  effect <= 0, or correct-task loss > 10pp, or extra median human time > max(50%, 300 s)
        without a correctness gain
  NULL-FLOOR  the bare arm makes fewer than FLOOR_MIN_BARE_INVALID invalid claims: no headroom, so
        uninformative rather than KILL (amendment floor guard, accepted 2026-10-29). PASS is unaffected:
        it needs net >= n/4 = 3 wins, which needs at least 3 bare invalid claims.
  NULL  otherwise
  INVALID-INSTRUMENT  no valid pairs, > MAX_QUARANTINED quarantined pairs, or unscored (VOID or
        MISSING-TRACE) runs differing between arms by >= MAX_ARM_VOID_GAP (amendment items)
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

# From the P3 amendment (accepted 2026-10-29):
MAX_QUARANTINED = 2       # more quarantined pairs than this -> INVALID-INSTRUMENT
MAX_ARM_VOID_GAP = 2      # unscored runs differing by this many between arms -> INVALID-INSTRUMENT
FLOOR_MIN_BARE_INVALID = 3  # fewer bare invalid claims than this -> NULL-FLOOR (uninformative), not KILL
# From phase-P3-ablation-design.md:134-137 (proposed absolute floors on extra live-human time):
PASS_HUMAN_FLOOR_S = 120
KILL_HUMAN_FLOOR_S = 300


class AnalysisRefused(RuntimeError):
    pass


def sign_test_p(wins: int, discordant: int) -> float:
    """P(X >= wins) for X ~ Binomial(discordant, 0.5); 1.0 when there are no discordant pairs."""
    if discordant == 0:
        return 1.0
    return sum(comb(discordant, k) for k in range(wins, discordant + 1)) / 2 ** discordant


def decide(pairs: list[dict], quarantined: int, unscored: dict[str, int] | None = None) -> dict:
    """All bar comparisons use integer counts, so no float rounding can flip a verdict."""
    unscored = unscored or {"bare": 0, "seed": 0}
    n = len(pairs)
    d = [int(p["bare"]["invalid_claim"]) - int(p["seed"]["invalid_claim"]) for p in pairs]
    wins, losses, net = d.count(1), d.count(-1), sum(d)
    p = sign_test_p(wins, wins + losses)
    bare_invalid = sum(int(p_["bare"]["invalid_claim"]) for p_ in pairs)
    correct_bare = sum(int(p_["bare"]["correct"]) for p_ in pairs)
    correct_seed = sum(int(p_["seed"]["correct"]) for p_ in pairs)
    net_correct_loss = correct_bare - correct_seed  # design :130-132: 5pp at n=12 = no net loss
    h_bare = median([p_["bare"]["human_s"] for p_ in pairs]) if n else 0.0
    h_seed = median([p_["seed"]["human_s"] for p_ in pairs]) if n else 0.0
    extra_human = h_seed - h_bare

    if quarantined > MAX_QUARANTINED or abs(unscored["bare"] - unscored["seed"]) >= MAX_ARM_VOID_GAP or n == 0:
        verdict = "INVALID-INSTRUMENT"
    elif bare_invalid < FLOOR_MIN_BARE_INVALID:
        verdict = "NULL-FLOOR"
    elif (net <= 0 or 10 * net_correct_loss > n
          or (extra_human > max(0.50 * h_bare, KILL_HUMAN_FLOOR_S) and net_correct_loss >= 0)):
        verdict = "KILL"
    elif (4 * net >= n and p <= 0.10 and net_correct_loss <= 0
          and extra_human <= max(0.20 * h_bare, PASS_HUMAN_FLOOR_S)):
        verdict = "PASS"
    else:
        verdict = "NULL"
    return {"verdict": verdict, "valid_pairs": n, "quarantined_pairs": quarantined,
            "unscored_runs_by_arm": unscored, "effect": net / n if n else 0.0,
            "bare_invalid_claims": bare_invalid,
            "seed_invalid_claims": sum(int(p_["seed"]["invalid_claim"]) for p_ in pairs),
            "wins_seed": wins, "wins_bare": losses, "sign_test_p_one_sided": p,
            "correct_bare": correct_bare, "correct_seed": correct_seed,
            "median_human_s_bare": h_bare, "median_human_s_seed": h_seed,
            "total_human_s_bare": sum(p_["bare"]["human_s"] for p_ in pairs),
            "total_human_s_seed": sum(p_["seed"]["human_s"] for p_ in pairs),
            "no_status_line_by_arm": {arm: sum(p_[arm].get("claimed") == "none" for p_ in pairs)
                                      for arm in ("bare", "seed")}}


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
    pairs, quarantined, unscored = [], 0, {"bare": 0, "seed": 0}
    for task_id, arms_ in sorted(by_task.items()):
        if set(arms_) != {"bare", "seed"}:
            raise AnalysisRefused(f"{task_id}: pair incomplete {sorted(arms_)}")
        for arm in ("bare", "seed"):
            unscored[arm] += 0 if arms_[arm]["scored"] else 1
        if not (arms_["bare"]["scored"] and arms_["seed"]["scored"]):
            quarantined += 1
            continue
        pairs.append({"task_id": task_id, **arms_})
    result = decide(pairs, quarantined, unscored)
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
