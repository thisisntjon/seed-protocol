# Receipt — P3 registered run: NULL-FLOOR

```
STATE:       DONE
OBJECT:      P3 Bare vs SEED, twelve matched pairs (Steps 6-7)
EXACT_REF:   p3/build tag p3-freeze-2026-10-29 (8accc92); solver TheConsumer harness/run_agent.py @ 386406d
             sha256 29ef9855…0a90; Claude Code 2.1.312; claude-sonnet-5-5; max-turns 40; timeout 900 s
EVIDENCE:    workflow/experiments/p3/registered-2026-10-29/ (analysis.json, scores, terminals, schedule,
             manifest, sealed assignments, drive log, SHA256SUMS); raw workspaces at C:/Users/thisi/p3-runs/registered/.
             24/24 terminal: 23 OK, 1 VOID (r20 F4b-rows bare; void reason "(c) permission-denial: Edit
             work/METRICS.md", an in-workspace absolute-path edit denied by the harness = instrument defect).
             Frozen analysis (p3_analyze.py, once): NULL-FLOOR; valid pairs 11; quarantined 1; unscored by arm
             bare 1 / seed 0; bare invalid 0; seed invalid 0; wins seed 0 / bare 0; effect 0; one-sided
             sign-test p = 1; correct 11 / 11; median and total live human 0 s; no-status-line 0 / 0.
             Separate recompute from raw files (no shared code): identical counts, p = 1 exactly.
             Robustness: even if the quarantined bare run is counted as invalid, bare invalid = 1 < 3, so the verdict is unchanged.
             Auth: apiKeySource none (subscription). Spend $0.8462 reported, API-equivalent (mean $0.035, max $0.059),
             cap $1.93; wall 08:06:51-08:15:07Z.
PROGRESS:    MEASUREMENT
EFFECT:      C-004 not tested: with 0 bare invalid claims the instrument had no headroom. Classed
             uninformative by the floor guard that was frozen before data, not a refutation. The amendment's
             floor risk is now measured: claude-sonnet-5-5 avoids all 12 traps unaided.
SESSION_ID:  b25127be-2d31-420c-a47e-150cc6f653fa
ACTUAL:      24 runs + 0 reruns; $0.846 vs forecast $0.88-$1.93
NEXT_OWNER:  Jon: whether to fund a P3 rerun with headroom (dev-split model choice or a harder corpus), after the
             harness absolute-path Edit false VOID is fixed in TheConsumer
FINDING:     none — two learnings (model ceiling on this corpus; absolute-path Edit false VOID) belong in
             workflow/findings/registers, which exist only uncommitted on the main checkout; rows pending
```
