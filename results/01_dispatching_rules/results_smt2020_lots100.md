# Experiment 01 results (smt2020_lots100)

9 instances, 3436 to 14209 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| WEIGHTED | composite (tuned) | 1.07 | 1.41 | 0.25 | 1 |
| MWKR>SPT | composite | 1.09 | 1.53 | 0.24 | 3 |
| MWKR | single | 1.09 | 1.53 | 0.24 | 3 |
| MWKR-PT | composite | 1.1 | 1.53 | 0.23 | 3 |
| SPT | single | 1.19 | 1.99 | 0.14 | 1 |
| PT/TWKR | composite | 1.22 | 2.06 | 0.11 | 1 |
| MOR | single | 1.29 | 2.0 | 0.04 | 1 |
| FIFO | single | 1.33 | 1.99 | 0.0 | 1 |
| LPT | single | 1.57 | 2.85 | -0.24 | 0 |
| RANDOM | single | 1.64 | 2.24 | -0.3 | 0 |
| 2PT+WINQ+NPT | composite | 1.68 | 2.85 | -0.35 | 1 |
| PT+WINQ | composite | 1.72 | 2.39 | -0.38 | 0 |
| LWKR | single | 1.92 | 2.64 | -0.58 | 0 |

Per instance, the best composite rule beats the best single rule on 3 of 9 instances, ties on 3; mean makespan change +0.02% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
