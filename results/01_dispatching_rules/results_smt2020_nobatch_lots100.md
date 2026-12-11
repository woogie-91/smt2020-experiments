# Experiment 01 results (smt2020)

3 instances, 4000 to 16000 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| RANDOM | single | 28.46 | 45.72 | 24.33 | 0 |
| MWKR-PT | composite | 39.34 | 56.6 | 17.87 | 3 |
| MWKR | single | 39.34 | 56.6 | 17.87 | 3 |
| MWKR>SPT | composite | 39.34 | 56.6 | 17.87 | 3 |
| PT/TWKR | composite | 39.34 | 56.6 | 17.87 | 3 |
| WEIGHTED | composite (tuned) | 39.34 | 56.6 | 17.87 | 3 |
| MOR | single | 69.22 | 86.48 | 0.13 | 0 |
| FIFO | single | 69.43 | 86.69 | 0.0 | 0 |
| LPT | single | 69.54 | 86.8 | -0.06 | 0 |
| 2PT+WINQ+NPT | composite | 69.54 | 86.8 | -0.07 | 0 |
| LWKR | single | 69.54 | 86.8 | -0.06 | 0 |
| PT+WINQ | composite | 69.54 | 86.8 | -0.07 | 0 |
| SPT | single | 69.54 | 86.8 | -0.07 | 0 |

Per instance, the best composite rule beats the best single rule on 0 of 3 instances, ties on 3; mean makespan change -0.00% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
