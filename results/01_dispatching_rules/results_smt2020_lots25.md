# Experiment 01 results (smt2020_lots25)

9 instances, 851 to 3546 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| MOR | single | 1.85 | 2.49 | 0.62 | 3 |
| MWKR>SPT | composite | 1.89 | 3.66 | 0.6 | 4 |
| MWKR | single | 1.89 | 3.66 | 0.6 | 4 |
| MWKR-PT | composite | 1.89 | 3.66 | 0.6 | 4 |
| WEIGHTED | composite (tuned) | 1.89 | 3.67 | 0.6 | 4 |
| 2PT+WINQ+NPT | composite | 2.2 | 3.46 | 0.3 | 0 |
| PT+WINQ | composite | 2.24 | 3.07 | 0.25 | 0 |
| RANDOM | single | 2.3 | 3.05 | 0.19 | 0 |
| PT/TWKR | composite | 2.34 | 3.67 | 0.16 | 0 |
| LPT | single | 2.48 | 3.87 | 0.02 | 0 |
| FIFO | single | 2.5 | 3.87 | 0.0 | 2 |
| SPT | single | 2.54 | 3.87 | -0.04 | 2 |
| LWKR | single | 2.93 | 4.64 | -0.42 | 0 |

Per instance, the best composite rule beats the best single rule on 0 of 9 instances, ties on 4; mean makespan change +0.30% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
