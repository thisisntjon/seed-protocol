#!/usr/bin/env python3
"""POC-08 human-intervention capture: append-only start/finish events, validated before use.

    python scripts/intervention_log.py start  --log FILE --run-id RID --purpose TEXT
    python scripts/intervention_log.py finish --log FILE --id EVENT_ID
    python scripts/intervention_log.py check  --log FILE [--runs RID ...]

Each event: {"event": "start"|"finish", "id", "run_id" (start only), "purpose" (start only),
"t_mono" (time.monotonic seconds), "t_wall" (UTC ISO)}. Live-human seconds per run are summed only
from matched pairs; nothing unlogged is inferred. The P3 runner is unattended (no pause path), so
an empty log is the expected state and means zero live-human seconds, not missing data.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path


class LogError(RuntimeError):
    pass


def _append(log: Path, event: dict) -> None:
    with log.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, sort_keys=True) + "\n")


def start(log: Path, run_id: str, purpose: str) -> str:
    if not purpose.strip():
        raise LogError("an intervention needs a purpose")
    event_id = uuid.uuid4().hex[:12]
    _append(log, {"event": "start", "id": event_id, "run_id": run_id, "purpose": purpose,
                  "t_mono": time.monotonic(), "t_wall": datetime.now(timezone.utc).isoformat()})
    return event_id


def finish(log: Path, event_id: str) -> None:
    _append(log, {"event": "finish", "id": event_id, "t_mono": time.monotonic(),
                  "t_wall": datetime.now(timezone.utc).isoformat()})


def validate(log: Path, known_runs: set[str] | None = None) -> tuple[dict[str, float], list[str]]:
    """Return (seconds per run, errors). Errors: duplicate, missing start, open, negative, out-of-band."""
    errors, starts, finishes = [], {}, {}
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except ValueError:
            errors.append(f"line {n}: not JSON")
            continue
        kind, eid = event.get("event"), event.get("id")
        table = starts if kind == "start" else finishes if kind == "finish" else None
        if table is None or not eid:
            errors.append(f"line {n}: malformed event")
            continue
        if eid in table:
            errors.append(f"line {n}: duplicate {kind} for {eid}")
            continue
        table[eid] = event
    seconds: dict[str, float] = {}
    for eid, fin in finishes.items():
        if eid not in starts:
            errors.append(f"finish {eid} has no start (missing start)")
    for eid, st in starts.items():
        rid = st.get("run_id")
        if known_runs is not None and rid not in known_runs:
            errors.append(f"start {eid} names unknown run {rid} (out-of-band)")
            continue
        if not st.get("purpose"):
            errors.append(f"start {eid} has no purpose")
        if eid not in finishes:
            errors.append(f"start {eid} was never finished (open)")
            continue
        duration = finishes[eid]["t_mono"] - st["t_mono"]
        if duration < 0:
            errors.append(f"event {eid} has negative duration")
            continue
        seconds[rid] = seconds.get(rid, 0.0) + duration
    return seconds, errors


def human_seconds_by_run(log: Path, known_runs: set[str]) -> dict[str, float]:
    if not log.exists():
        raise LogError(f"{log} missing: the runner writes an empty log at plan time")
    seconds, errors = validate(log, known_runs)
    if errors:
        raise LogError("intervention log invalid: " + "; ".join(errors[:5]))
    return seconds


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("--log", required=True, type=Path)
    s.add_argument("--run-id", required=True)
    s.add_argument("--purpose", required=True)
    f = sub.add_parser("finish")
    f.add_argument("--log", required=True, type=Path)
    f.add_argument("--id", required=True)
    c = sub.add_parser("check")
    c.add_argument("--log", required=True, type=Path)
    c.add_argument("--runs", nargs="*")
    a = ap.parse_args(argv)
    if a.cmd == "start":
        print(start(a.log, a.run_id, a.purpose))
    elif a.cmd == "finish":
        finish(a.log, a.id)
    else:
        seconds, errors = validate(a.log, set(a.runs) if a.runs else None)
        for e in errors:
            print("ERROR", e)
        print(json.dumps(seconds, sort_keys=True))
        return 1 if errors else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
