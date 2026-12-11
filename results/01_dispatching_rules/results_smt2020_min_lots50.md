# Experiment 01 results (smt2020_min_lots50)

9 instances, 1711 to 7088 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| MWKR-PT | composite | 1.75 | 2.49 | 0.79 | 5 |
| MWKR | single | 1.79 | 2.77 | 0.75 | 5 |
| MWKR>SPT | composite | 1.79 | 2.77 | 0.75 | 5 |
| WEIGHTED | composite (tuned) | 1.83 | 2.47 | 0.71 | 5 |
| PT/TWKR | composite | 2.03 | 2.84 | 0.51 | 0 |
| MOR | single | 2.33 | 3.53 | 0.22 | 1 |
| FIFO | single | 2.56 | 4.26 | 0.0 | 0 |
| PT+WINQ | composite | 2.57 | 4.48 | -0.01 | 2 |
| RANDOM | single | 2.65 | 4.53 | -0.09 | 0 |
| SPT | single | 2.7 | 4.26 | -0.14 | 0 |
| LPT | single | 2.79 | 5.43 | -0.22 | 0 |
| 2PT+WINQ+NPT | composite | 2.87 | 6.0 | -0.3 | 0 |
| LWKR | single | 3.22 | 6.66 | -0.64 | 0 |

Per instance, the best composite rule beats the best single rule on 3 of 9 instances, ties on 5; mean makespan change -0.06% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
