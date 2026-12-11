# Experiment 01 results (smt2020_min_lots100)

9 instances, 3436 to 14209 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| MWKR>SPT | composite | 1.05 | 1.84 | 0.6 | 5 |
| MWKR | single | 1.05 | 1.84 | 0.6 | 5 |
| MWKR-PT | composite | 1.11 | 1.84 | 0.55 | 3 |
| WEIGHTED | composite (tuned) | 1.11 | 1.84 | 0.54 | 3 |
| PT/TWKR | composite | 1.27 | 2.39 | 0.39 | 2 |
| MOR | single | 1.45 | 2.03 | 0.22 | 0 |
| SPT | single | 1.54 | 2.07 | 0.12 | 0 |
| PT+WINQ | composite | 1.57 | 2.07 | 0.09 | 0 |
| FIFO | single | 1.66 | 2.07 | 0.0 | 1 |
| RANDOM | single | 1.71 | 2.37 | -0.04 | 0 |
| 2PT+WINQ+NPT | composite | 1.77 | 3.0 | -0.11 | 1 |
| LPT | single | 1.81 | 2.4 | -0.14 | 0 |
| LWKR | single | 1.87 | 2.35 | -0.2 | 0 |

Per instance, the best composite rule beats the best single rule on 3 of 9 instances, ties on 5; mean makespan change -0.04% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
