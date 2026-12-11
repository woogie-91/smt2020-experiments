# Experiment 01 results (smt2020_lots50)

9 instances, 1711 to 7088 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| MOR | single | 46.14 | 68.72 | 2.43 | 6 |
| RANDOM | single | 48.28 | 72.91 | 1.06 | 0 |
| LPT | single | 49.67 | 74.54 | 0.18 | 0 |
| PT/TWKR | composite | 49.75 | 66.3 | -0.28 | 3 |
| FIFO | single | 49.97 | 77.07 | 0.0 | 0 |
| WEIGHTED | composite (tuned) | 50.23 | 66.3 | -0.61 | 3 |
| SPT | single | 50.41 | 79.45 | -0.28 | 0 |
| PT+WINQ | composite | 50.56 | 76.67 | -0.37 | 0 |
| 2PT+WINQ+NPT | composite | 51.27 | 79.33 | -0.82 | 0 |
| MWKR>SPT | composite | 51.33 | 66.3 | -1.4 | 3 |
| MWKR | single | 51.33 | 66.3 | -1.4 | 3 |
| MWKR-PT | composite | 51.34 | 66.3 | -1.41 | 3 |
| LWKR | single | 54.04 | 83.67 | -2.49 | 0 |

Per instance, the best composite rule beats the best single rule on 0 of 9 instances, ties on 3; mean makespan change +1.42% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
