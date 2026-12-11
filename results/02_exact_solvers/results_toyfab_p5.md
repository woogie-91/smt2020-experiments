# Experiment 02 results (toyfab_p5)

Time limit 30 s per solver per instance, 1 thread(s). Warm start and big-M come from the best dispatching rule. 8 of 9 instances were solved to proven optimality by at least one solver.

## Solvers

gap_pct = (makespan - proven bound) / makespan. improvement = how much shorter than the best rule.

| operations | solver | instances | proven_optimal | mean_gap_pct | mean_improvement_vs_best_rule_pct | mean_seconds |
|---|---|---|---|---|---|---|
| 48 | HiGHS | 3 | 3 | 0.0 | 0.15 | 0.38 |
| 48 | OR-Tools CP-SAT | 3 | 3 | 0.0 | 0.15 | 0.01 |
| 48 | OR-Tools SCIP | 3 | 3 | 0.0 | 0.15 | 0.16 |
| 120 | HiGHS | 3 | 0 | 14.84 | 1.36 | 30.01 |
| 120 | OR-Tools CP-SAT | 3 | 3 | 0.0 | 2.23 | 0.87 |
| 120 | OR-Tools SCIP | 3 | 0 | 16.05 | 0.0 | 30.0 |
| 400 | HiGHS | 3 | 0 | 8.87 | 0.0 | 30.04 |
| 400 | OR-Tools CP-SAT | 3 | 2 | 1.61 | 0.0 | 18.53 |
| 400 | OR-Tools SCIP | 3 | 0 | 8.87 | 0.0 | 30.05 |

## Dispatching rules vs the best known schedule

| rule | mean_gap_to_best_known_pct | max_gap_to_best_known_pct |
|---|---|---|
| MOR | 0.99 | 4.29 |
| PT/TWKR | 1.07 | 4.26 |
| MWKR-PT | 1.88 | 7.26 |
| MWKR>SPT | 2.02 | 7.26 |
| MWKR | 2.02 | 7.26 |
| FIFO | 4.66 | 11.46 |
| PT+WINQ | 9.47 | 26.05 |
| 2PT+WINQ+NPT | 11.9 | 26.05 |
| SPT | 14.22 | 34.25 |
| LPT | 14.94 | 39.75 |
| LWKR | 16.96 | 39.45 |
