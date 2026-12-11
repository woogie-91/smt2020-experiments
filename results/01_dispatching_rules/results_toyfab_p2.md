# Experiment 01 results (toyfab_p2)

12 instances, 48 to 1500 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| FIFO | single | 19.72 | 60.51 | 0.0 | 3 |
| PT+WINQ | composite | 20.75 | 56.8 | -0.76 | 2 |
| 2PT+WINQ+NPT | composite | 21.07 | 53.72 | -1.11 | 5 |
| PT/TWKR | composite | 21.28 | 62.56 | -1.41 | 5 |
| MWKR>SPT | composite | 21.57 | 62.56 | -1.68 | 5 |
| MWKR | single | 21.57 | 62.56 | -1.68 | 5 |
| MWKR-PT | composite | 21.57 | 62.56 | -1.68 | 5 |
| MOR | single | 21.73 | 60.38 | -1.71 | 3 |
| WEIGHTED | composite (tuned) | 22.45 | 55.69 | -2.32 | 4 |
| LPT | single | 23.03 | 56.8 | -2.95 | 3 |
| RANDOM | single | 23.95 | 60.32 | -3.66 | 0 |
| SPT | single | 27.14 | 67.37 | -6.34 | 1 |
| LWKR | single | 29.82 | 56.8 | -9.14 | 0 |

Per instance, the best composite rule beats the best single rule on 4 of 12 instances, ties on 5; mean makespan change -0.10% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
