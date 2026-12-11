# Experiment 01 results (smt2020_lots100)

3 instances, 4000 to 16000 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| SPT | single | 49.71 | 84.66 | -0.04 | 1 |
| FIFO | single | 50.25 | 87.49 | 0.0 | 0 |
| PT/TWKR | composite | 50.72 | 83.87 | -0.48 | 2 |
| MOR | single | 53.68 | 92.76 | -2.06 | 1 |
| LWKR | single | 53.7 | 88.14 | -2.85 | 0 |
| RANDOM | single | 53.77 | 87.46 | -2.95 | 0 |
| WEIGHTED | composite (tuned) | 55.04 | 83.87 | -3.41 | 2 |
| PT+WINQ | composite | 55.76 | 90.04 | -4.27 | 0 |
| LPT | single | 56.21 | 90.65 | -4.58 | 0 |
| 2PT+WINQ+NPT | composite | 56.62 | 90.54 | -4.91 | 0 |
| MWKR | single | 63.01 | 107.77 | -7.66 | 1 |
| MWKR-PT | composite | 63.01 | 107.77 | -7.66 | 1 |
| MWKR>SPT | composite | 63.01 | 107.77 | -7.66 | 1 |

Per instance, the best composite rule beats the best single rule on 1 of 3 instances, ties on 1; mean makespan change +1.38% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
