# Experiment 01 results (smt2020_min_lots5)

9 instances, 170 to 708 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| MWKR-PT | composite | 2.64 | 5.53 | 0.61 | 6 |
| MWKR>SPT | composite | 2.64 | 5.53 | 0.61 | 6 |
| MWKR | single | 2.64 | 5.53 | 0.61 | 6 |
| WEIGHTED | composite (tuned) | 2.67 | 5.53 | 0.58 | 4 |
| PT/TWKR | composite | 2.89 | 6.7 | 0.38 | 4 |
| RANDOM | single | 3.19 | 5.5 | 0.09 | 0 |
| MOR | single | 3.25 | 5.81 | 0.02 | 0 |
| 2PT+WINQ+NPT | composite | 3.25 | 5.49 | 0.03 | 2 |
| FIFO | single | 3.28 | 5.49 | 0.0 | 1 |
| LPT | single | 3.28 | 5.49 | 0.0 | 1 |
| PT+WINQ | composite | 3.3 | 5.49 | -0.02 | 2 |
| SPT | single | 3.31 | 5.49 | -0.03 | 1 |
| LWKR | single | 3.46 | 5.83 | -0.18 | 0 |

Per instance, the best composite rule beats the best single rule on 2 of 9 instances, ties on 7; mean makespan change -0.08% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
