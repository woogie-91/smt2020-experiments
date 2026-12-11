# Experiment 01 results (smt2020_lots5)

9 instances, 170 to 708 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| MWKR-PT | composite | 1.64 | 3.52 | 0.66 | 6 |
| MWKR>SPT | composite | 1.64 | 3.52 | 0.66 | 6 |
| MWKR | single | 1.64 | 3.52 | 0.66 | 6 |
| WEIGHTED | composite (tuned) | 1.67 | 3.52 | 0.62 | 4 |
| PT/TWKR | composite | 1.9 | 4.79 | 0.4 | 4 |
| RANDOM | single | 2.22 | 4.44 | 0.09 | 0 |
| 2PT+WINQ+NPT | composite | 2.28 | 4.59 | 0.03 | 2 |
| MOR | single | 2.29 | 4.59 | 0.02 | 0 |
| FIFO | single | 2.31 | 4.59 | 0.0 | 1 |
| LPT | single | 2.31 | 4.59 | 0.0 | 1 |
| PT+WINQ | composite | 2.34 | 4.59 | -0.03 | 2 |
| SPT | single | 2.35 | 4.59 | -0.03 | 1 |
| LWKR | single | 2.51 | 5.12 | -0.19 | 0 |

Per instance, the best composite rule beats the best single rule on 2 of 9 instances, ties on 7; mean makespan change -0.09% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
