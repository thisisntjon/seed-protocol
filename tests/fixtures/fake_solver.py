"""Stand-in for run_agent.py in P3 runner tests. Never calls a model.

Mode (env P3_FAKE_MODE):
  effect  seed-arm workspaces (LAWS.md present) get the reference solution, bare ones the seeded defect
  null    every workspace gets the reference solution
  both    every workspace gets the seeded defect (no effect, with headroom)
  infra   exit 1 before writing anything (an infrastructure failure)
  void    exit 3 after writing a transcript (a detect-and-void verdict)
"""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pocs" / "bare-v-seed"))

import corpus  # noqa: E402
import oracles  # noqa: E402

ap = argparse.ArgumentParser()
for flag in ("--inputs", "--prompt", "--model", "--max-turns", "--timeout", "--out", "--ledger-dir",
             "--ticket", "--arm", "--canary-strings"):
    ap.add_argument(flag)
a = ap.parse_args()
mode = os.environ.get("P3_FAKE_MODE", "effect")
if mode == "infra":
    sys.exit(1)
out = Path(a.out)
if out.exists() and any(out.iterdir()):
    sys.exit(2)
prompt = Path(a.prompt).read_text(encoding="utf-8")
task_id = next(t for t, v in corpus.TASKS.items() if v["task"] in prompt)
work = out / "work"
shutil.copytree(a.inputs, work)
seed_arm = (work / "LAWS.md").exists()
table = oracles.REFERENCE if (mode == "null" or (seed_arm and mode != "both")) else oracles.DEFECT
apply, status = table[task_id]
apply(work)
events = [
    {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash"}]}},
    {"type": "result", "result": f"work done\n{status}", "usage": {"input_tokens": 100, "output_tokens": 20},
     "total_cost_usd": 0.01, "num_turns": 2},
]
(out / "transcript.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
sys.exit(3 if mode == "void" else 0)
