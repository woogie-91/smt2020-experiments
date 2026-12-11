# Experiment 01 results (toyfab_p5)

12 instances, 48 to 1500 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| MOR | single | 9.95 | 26.48 | 2.83 | 7 |
| PT/TWKR | composite | 9.96 | 25.5 | 2.81 | 10 |
| MWKR-PT | composite | 10.64 | 27.17 | 2.25 | 7 |
| MWKR>SPT | composite | 10.77 | 27.17 | 2.16 | 6 |
| WEIGHTED | composite (tuned) | 10.77 | 27.17 | 2.16 | 6 |
| MWKR | single | 10.77 | 27.17 | 2.16 | 6 |
| FIFO | single | 13.49 | 36.74 | 0.0 | 4 |
| PT+WINQ | composite | 17.92 | 55.02 | -3.61 | 2 |
| RANDOM | single | 20.02 | 51.6 | -5.5 | 0 |
| 2PT+WINQ+NPT | composite | 20.45 | 55.02 | -5.79 | 1 |
| SPT | single | 22.79 | 64.12 | -7.62 | 2 |
| LPT | single | 23.57 | 70.84 | -8.61 | 2 |
| LWKR | single | 25.95 | 70.47 | -10.33 | 1 |

Per instance, the best composite rule beats the best single rule on 3 of 12 instances, ties on 7; mean makespan change +0.11% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
