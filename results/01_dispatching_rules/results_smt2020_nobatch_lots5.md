# Experiment 01 results (smt2020_nobatch_lots5)

3 instances, 200 to 800 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| MWKR-PT | composite | 15.11 | 23.57 | 1.04 | 3 |
| MWKR>SPT | composite | 15.11 | 23.57 | 1.04 | 3 |
| MWKR | single | 15.11 | 23.57 | 1.04 | 3 |
| PT/TWKR | composite | 15.11 | 23.57 | 1.04 | 3 |
| RANDOM | single | 15.11 | 23.57 | 1.04 | 0 |
| WEIGHTED | composite (tuned) | 15.11 | 23.57 | 1.04 | 3 |
| PT+WINQ | composite | 15.73 | 24.54 | 0.52 | 0 |
| 2PT+WINQ+NPT | composite | 16.35 | 25.5 | 0.0 | 0 |
| MOR | single | 16.35 | 25.5 | 0.0 | 0 |
| FIFO | single | 16.35 | 25.5 | 0.0 | 0 |
| LPT | single | 16.35 | 25.5 | 0.0 | 0 |
| LWKR | single | 16.35 | 25.5 | 0.0 | 0 |
| SPT | single | 16.35 | 25.5 | 0.0 | 0 |

Per instance, the best composite rule beats the best single rule on 0 of 3 instances, ties on 3; mean makespan change -0.00% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
