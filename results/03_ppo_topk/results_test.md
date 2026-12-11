# Experiment 03 results (toy fab with machine speeds, test seeds 0-2)

Lot rule: MWKR-PT. Gap = makespan / best known - 1, in %. HiGHS runs get 30 s and 1 thread. Imitation 8 s, PPO 126 s on 1 CPU thread. PPO fine-tuning did not beat the imitation policy on validation, so IL+PPO = IL.

## Gap to the best known schedule (%)

| method | 48 ops | 120 ops | 400 ops | mean |
|---|---|---|---|---|
| rule MWKR-PT + earliest finish | 4.93 | 6.58 | 6.51 | 6.01 |
| best of all 20 rules | 2.35 | 3.81 | 1.15 | 2.44 |
| HiGHS full MILP (start: best rule) | 0.0 | 3.81 | 1.15 | 1.65 |
| CP-SAT full | 0.0 | 0.0 | 0.0 | 0.0 |
| IL greedy | 4.93 | 8.08 | 6.32 | 6.44 |
| IL Top-1 + HiGHS (start: policy) | 4.93 | 4.94 | 6.32 | 5.4 |
| IL Top-1 + rule machine + HiGHS (start: best) | 1.7 | 3.44 | 1.15 | 2.09 |
| IL Top-2 + HiGHS (start: policy) | 0.0 | 5.38 | 6.32 | 3.9 |
| IL Top-2 + rule machine + HiGHS (start: best) | 0.0 | 3.81 | 1.15 | 1.65 |
| PPO only greedy | 4.93 | 6.58 | 6.51 | 6.01 |
| PPO only Top-1 + HiGHS (start: policy) | 4.93 | 5.3 | 6.51 | 5.58 |
| PPO only Top-1 + rule machine + HiGHS (start: best) | 1.7 | 3.44 | 1.15 | 2.09 |
| PPO only Top-2 + HiGHS (start: policy) | 0.0 | 3.36 | 6.51 | 3.29 |
| PPO only Top-2 + rule machine + HiGHS (start: best) | 0.0 | 3.42 | 1.15 | 1.52 |

## Share of decisions where the best known machine is in the policy's top K

| method | top1_hit | top2_hit | top3_hit |
|---|---|---|---|
| IL greedy | 0.538 | 0.861 | 0.968 |
| PPO only greedy | 0.548 | 0.861 | 0.968 |

## MILP size (variables)

| method | 48 ops | 120 ops | 400 ops |
|---|---|---|---|
| HiGHS full MILP (start: best rule) | 461.0 | 2311.0 | 19692.0 |
| IL Top-1 + HiGHS (start: policy) | 247.0 | 1154.0 | 10519.0 |
| IL Top-1 + rule machine + HiGHS (start: best) | 320.0 | 1508.0 | 16077.0 |
| IL Top-2 + HiGHS (start: policy) | 396.0 | 2145.0 | 19133.0 |
| IL Top-2 + rule machine + HiGHS (start: best) | 413.0 | 2148.0 | 19300.0 |
| PPO only Top-1 + HiGHS (start: policy) | 241.0 | 1143.0 | 10589.0 |
| PPO only Top-1 + rule machine + HiGHS (start: best) | 318.0 | 1491.0 | 15608.0 |
| PPO only Top-2 + HiGHS (start: policy) | 404.0 | 2169.0 | 19124.0 |
| PPO only Top-2 + rule machine + HiGHS (start: best) | 412.0 | 2172.0 | 19292.0 |
