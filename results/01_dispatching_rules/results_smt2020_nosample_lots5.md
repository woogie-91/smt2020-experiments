# Experiment 01 results (smt2020_lots5)

3 instances, 200 to 800 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| MWKR-PT | composite | 3.46 | 5.1 | 1.56 | 3 |
| MWKR>SPT | composite | 3.46 | 5.1 | 1.56 | 3 |
| MWKR | single | 3.46 | 5.1 | 1.56 | 3 |
| WEIGHTED | composite (tuned) | 3.46 | 5.1 | 1.56 | 3 |
| PT/TWKR | composite | 4.3 | 6.69 | 0.77 | 1 |
| LPT | single | 5.11 | 7.67 | 0.0 | 0 |
| LWKR | single | 5.11 | 7.67 | 0.0 | 0 |
| 2PT+WINQ+NPT | composite | 5.11 | 7.67 | 0.0 | 0 |
| MOR | single | 5.11 | 7.67 | 0.0 | 0 |
| FIFO | single | 5.11 | 7.67 | 0.0 | 0 |
| SPT | single | 5.11 | 7.67 | 0.0 | 0 |
| RANDOM | single | 5.48 | 8.26 | -0.35 | 0 |
| PT+WINQ | composite | 5.73 | 8.64 | -0.58 | 0 |

Per instance, the best composite rule beats the best single rule on 0 of 3 instances, ties on 3; mean makespan change -0.00% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
