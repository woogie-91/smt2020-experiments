# Experiment 01 results (smt2020_lots100)

9 instances, 3436 to 14209 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| MOR | single | 57.87 | 70.0 | 3.51 | 1 |
| FIFO | single | 63.29 | 68.09 | 0.0 | 1 |
| PT+WINQ | composite | 63.42 | 68.42 | -0.1 | 2 |
| LPT | single | 63.44 | 68.56 | -0.12 | 2 |
| SPT | single | 63.69 | 68.26 | -0.27 | 0 |
| RANDOM | single | 64.04 | 75.27 | -0.37 | 0 |
| 2PT+WINQ+NPT | composite | 64.35 | 68.75 | -0.7 | 0 |
| LWKR | single | 64.8 | 70.19 | -0.97 | 1 |
| PT/TWKR | composite | 67.18 | 89.82 | -2.01 | 3 |
| WEIGHTED | composite (tuned) | 71.73 | 93.28 | -4.88 | 0 |
| MWKR | single | 73.72 | 95.11 | -6.06 | 0 |
| MWKR>SPT | composite | 73.72 | 95.11 | -6.06 | 0 |
| MWKR-PT | composite | 73.79 | 95.11 | -6.11 | 0 |

Per instance, the best composite rule beats the best single rule on 4 of 9 instances, ties on 1; mean makespan change -0.42% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
