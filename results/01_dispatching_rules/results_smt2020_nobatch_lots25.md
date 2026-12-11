# Experiment 01 results (smt2020)

3 instances, 1000 to 4000 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| MWKR-PT | composite | 64.82 | 81.68 | 15.08 | 3 |
| MWKR>SPT | composite | 64.82 | 81.68 | 15.08 | 3 |
| MWKR | single | 64.82 | 81.68 | 15.08 | 3 |
| PT/TWKR | composite | 64.82 | 81.68 | 15.08 | 3 |
| WEIGHTED | composite (tuned) | 64.82 | 81.68 | 15.08 | 3 |
| RANDOM | single | 65.81 | 82.75 | 14.58 | 0 |
| LPT | single | 94.0 | 113.23 | 0.29 | 0 |
| LWKR | single | 94.0 | 113.23 | 0.29 | 0 |
| PT+WINQ | composite | 94.06 | 113.3 | 0.26 | 0 |
| SPT | single | 94.57 | 113.85 | 0.0 | 0 |
| FIFO | single | 94.57 | 113.85 | 0.0 | 0 |
| MOR | single | 94.57 | 113.85 | 0.0 | 0 |
| 2PT+WINQ+NPT | composite | 95.77 | 115.14 | -0.6 | 0 |

Per instance, the best composite rule beats the best single rule on 0 of 3 instances, ties on 3; mean makespan change -0.00% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
