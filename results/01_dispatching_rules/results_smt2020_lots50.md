# Experiment 01 results (smt2020_lots50)

9 instances, 1711 to 7088 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| WEIGHTED | composite (tuned) | 1.05 | 1.58 | 0.83 | 4 |
| MWKR-PT | composite | 1.08 | 1.47 | 0.8 | 4 |
| MWKR | single | 1.08 | 1.47 | 0.8 | 4 |
| MWKR>SPT | composite | 1.08 | 1.47 | 0.8 | 4 |
| PT/TWKR | composite | 1.12 | 1.7 | 0.76 | 3 |
| MOR | single | 1.3 | 2.41 | 0.58 | 3 |
| SPT | single | 1.64 | 2.83 | 0.25 | 0 |
| 2PT+WINQ+NPT | composite | 1.69 | 2.62 | 0.2 | 0 |
| RANDOM | single | 1.72 | 2.63 | 0.17 | 0 |
| FIFO | single | 1.89 | 2.83 | 0.0 | 0 |
| LPT | single | 1.9 | 2.56 | -0.01 | 1 |
| LWKR | single | 2.24 | 3.06 | -0.34 | 0 |
| PT+WINQ | composite | 2.35 | 4.33 | -0.45 | 0 |

Per instance, the best composite rule beats the best single rule on 1 of 9 instances, ties on 4; mean makespan change +0.08% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
