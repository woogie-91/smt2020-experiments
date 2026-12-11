# Experiment 01 results (smt2020_t0_lots100)

9 instances, 3436 to 14209 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| MOR | single | 58.2 | 70.85 | 3.32 | 1 |
| FIFO | single | 63.3 | 68.56 | 0.0 | 1 |
| LPT | single | 63.67 | 69.22 | -0.26 | 1 |
| SPT | single | 63.8 | 69.51 | -0.32 | 1 |
| RANDOM | single | 63.83 | 74.56 | -0.24 | 0 |
| LWKR | single | 64.32 | 70.81 | -0.64 | 2 |
| 2PT+WINQ+NPT | composite | 64.54 | 69.78 | -0.8 | 0 |
| PT+WINQ | composite | 64.69 | 72.35 | -0.89 | 1 |
| PT/TWKR | composite | 67.51 | 91.06 | -2.19 | 3 |
| WEIGHTED | composite (tuned) | 71.78 | 93.55 | -4.89 | 0 |
| MWKR-PT | composite | 73.75 | 95.04 | -6.07 | 0 |
| MWKR | single | 73.78 | 95.04 | -6.09 | 0 |
| MWKR>SPT | composite | 73.78 | 95.04 | -6.09 | 0 |

Per instance, the best composite rule beats the best single rule on 3 of 9 instances, ties on 1; mean makespan change -0.33% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
