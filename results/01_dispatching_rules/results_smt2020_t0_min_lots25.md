# Experiment 01 results (smt2020_lots25)

9 instances, 851 to 3546 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| WEIGHTED | composite (tuned) | 16.84 | 25.63 | 2.07 | 7 |
| PT/TWKR | composite | 16.88 | 25.63 | 2.04 | 5 |
| MWKR>SPT | composite | 16.93 | 25.63 | 1.99 | 5 |
| MWKR | single | 16.93 | 25.63 | 1.99 | 5 |
| MWKR-PT | composite | 16.94 | 25.63 | 1.97 | 5 |
| MOR | single | 18.17 | 29.51 | 0.99 | 0 |
| LPT | single | 19.09 | 30.37 | 0.25 | 0 |
| RANDOM | single | 19.25 | 29.37 | 0.13 | 0 |
| PT+WINQ | composite | 19.26 | 30.72 | 0.13 | 0 |
| SPT | single | 19.35 | 29.45 | 0.04 | 0 |
| FIFO | single | 19.41 | 30.37 | 0.0 | 0 |
| 2PT+WINQ+NPT | composite | 20.2 | 31.14 | -0.65 | 0 |
| LWKR | single | 21.0 | 33.82 | -1.27 | 0 |

Per instance, the best composite rule beats the best single rule on 4 of 9 instances, ties on 5; mean makespan change -0.15% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
