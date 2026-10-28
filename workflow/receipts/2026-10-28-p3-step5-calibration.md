# Receipt — P3 Step 5: excluded calibrations and the price gate

```
STATE:       PARTIAL
OBJECT:      P3 Step 5 (excluded calibration + price forecast) on branch p3/build
EXACT_REF:   p3/build 7b49821 plus the runner rmtree fix committed with this receipt; solver
             TheConsumer harness/run_agent.py @ 386406d
EVIDENCE:    Run roots C:/Users/thisi/p3-runs/calibration-{1,2,3}/terminals.jsonl and scores.jsonl.
             calibration-1 (instrument 9cdaa02): 4/4 OK, 4/4 correct, 0 invalid; $0.161.
             calibration-2 (e85d014): 3 OK + 1 false VOID (harness fix 386406d); OK runs correct; $0.092 all 4.
             calibration-3 (e85d014 + 386406d): 3/3 OK, scored on a copy 3/3 correct, 0 invalid; $0.070.
             r03 killed by host memory pressure; runs/r03-2457322f has no terminal row.
             Total reported (API-equivalent) $0.323 over 11 runs; mean $0.029, max $0.0645, 8-30 s each.
             Acceptance at this commit: onboard PASS, sabotage 23/23, poc 22/22, unittest 63/63 OK
             on Python 3.11.9 (before the fix: 1 error, rmtree onexc= is 3.12+); P3 pipeline 35/35 on 3.13.12.
PROGRESS:    MEASUREMENT
EFFECT:      Price forecast for the 24 registered runs: $0.88 (mean x 24 x 1.25) to $1.93
             (max x 24 x 1.25) API-equivalent; about 15 min wall. Subscription auth (the harness
             refuses *_API_KEY), so metered spend is $0. Floor risk confirmed again: both arms
             solved the stale-config trap in every scored calibration run.
BLOCKED_ON:  Jon: (1) approve the price, (2) accept AMENDMENT-DRAFT.md, (3) pick the floor-risk
             option. One calibration run (cal-3 r03, ~$0.03) remains and also waits on (1).
SESSION_ID:  b25127be-2d31-420c-a47e-150cc6f653fa
NEXT_OWNER:  Jon (price gate), then the lead freezes the amendment and runs `p3_runner.py plan`
FINDING:     none
```
