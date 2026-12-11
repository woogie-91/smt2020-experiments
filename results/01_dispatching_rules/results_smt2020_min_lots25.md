# Experiment 01 results (smt2020_min_lots25)

9 instances, 851 to 3546 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| MWKR-PT | composite | 2.14 | 3.03 | 0.52 | 5 |
| MWKR>SPT | composite | 2.14 | 3.03 | 0.52 | 5 |
| MWKR | single | 2.14 | 3.03 | 0.52 | 5 |
| WEIGHTED | composite (tuned) | 2.26 | 3.39 | 0.4 | 4 |
| MOR | single | 2.57 | 3.72 | 0.1 | 1 |
| SPT | single | 2.59 | 3.42 | 0.08 | 0 |
| PT/TWKR | composite | 2.64 | 3.39 | 0.03 | 1 |
| FIFO | single | 2.68 | 3.42 | 0.0 | 1 |
| RANDOM | single | 2.85 | 4.52 | -0.17 | 0 |
| 2PT+WINQ+NPT | composite | 2.98 | 4.83 | -0.29 | 0 |
| PT+WINQ | composite | 3.21 | 4.83 | -0.52 | 0 |
| LPT | single | 3.23 | 6.7 | -0.53 | 1 |
| LWKR | single | 3.25 | 5.26 | -0.56 | 0 |

Per instance, the best composite rule beats the best single rule on 1 of 9 instances, ties on 5; mean makespan change +0.10% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
