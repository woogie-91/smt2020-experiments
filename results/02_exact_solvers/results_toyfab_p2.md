# Experiment 02 results (toyfab_p2)

Time limit 30 s per solver per instance, 1 thread(s). Warm start and big-M come from the best dispatching rule. 5 of 9 instances were solved to proven optimality by at least one solver.

## Solvers

gap_pct = (makespan - proven bound) / makespan. improvement = how much shorter than the best rule.

| operations | solver | instances | proven_optimal | mean_gap_pct | mean_improvement_vs_best_rule_pct | mean_seconds |
|---|---|---|---|---|---|---|
| 48 | HiGHS | 3 | 3 | 0.0 | 0.49 | 0.82 |
| 48 | OR-Tools CP-SAT | 3 | 3 | 0.0 | 0.49 | 0.01 |
| 48 | OR-Tools SCIP | 3 | 3 | 0.0 | 0.49 | 0.27 |
| 120 | HiGHS | 3 | 0 | 19.57 | 0.04 | 30.01 |
| 120 | OR-Tools CP-SAT | 3 | 2 | 0.12 | 1.95 | 22.28 |
| 120 | OR-Tools SCIP | 3 | 0 | 21.57 | 0.0 | 30.01 |
| 400 | HiGHS | 3 | 0 | 13.55 | 0.0 | 30.03 |
| 400 | OR-Tools CP-SAT | 3 | 0 | 13.55 | 0.0 | 30.01 |
| 400 | OR-Tools SCIP | 3 | 0 | 13.55 | 0.0 | 30.41 |

## Dispatching rules vs the best known schedule

| rule | mean_gap_to_best_known_pct | max_gap_to_best_known_pct |
|---|---|---|
| MWKR-PT | 3.45 | 8.04 |
| MWKR>SPT | 3.45 | 8.04 |
| MWKR | 3.45 | 8.04 |
| FIFO | 3.54 | 9.83 |
| PT/TWKR | 3.61 | 12.02 |
| 2PT+WINQ+NPT | 4.23 | 17.09 |
| MOR | 4.64 | 11.18 |
| PT+WINQ | 4.67 | 17.09 |
| LPT | 7.24 | 17.78 |
| SPT | 11.08 | 22.61 |
| LWKR | 11.2 | 19.17 |
