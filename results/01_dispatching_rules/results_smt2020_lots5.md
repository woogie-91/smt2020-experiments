# Experiment 01 results (smt2020_lots5)

9 instances, 170 to 708 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| WEIGHTED | composite (tuned) | 3.0 | 5.0 | 0.5 | 6 |
| MWKR-PT | composite | 3.11 | 5.0 | 0.39 | 5 |
| MWKR | single | 3.11 | 5.0 | 0.39 | 5 |
| MWKR>SPT | composite | 3.11 | 5.0 | 0.39 | 5 |
| PT/TWKR | composite | 3.26 | 6.94 | 0.25 | 4 |
| PT+WINQ | composite | 3.52 | 5.49 | 0.0 | 1 |
| LPT | single | 3.52 | 5.49 | 0.0 | 0 |
| FIFO | single | 3.52 | 5.49 | 0.0 | 0 |
| 2PT+WINQ+NPT | composite | 3.54 | 5.49 | -0.02 | 1 |
| SPT | single | 3.55 | 5.49 | -0.03 | 0 |
| MOR | single | 3.6 | 6.28 | -0.07 | 2 |
| RANDOM | single | 3.69 | 5.98 | -0.16 | 0 |
| LWKR | single | 3.89 | 6.68 | -0.35 | 0 |

Per instance, the best composite rule beats the best single rule on 3 of 9 instances, ties on 6; mean makespan change -0.22% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
