# Experiment 01 results (smt2020_lots25)

3 instances, 1000 to 4000 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| MWKR-PT | composite | 23.86 | 32.49 | 4.13 | 3 |
| MWKR>SPT | composite | 23.86 | 32.49 | 4.13 | 3 |
| MWKR | single | 23.86 | 32.49 | 4.13 | 3 |
| WEIGHTED | composite (tuned) | 24.37 | 32.49 | 3.7 | 2 |
| PT/TWKR | composite | 26.08 | 37.55 | 2.51 | 0 |
| RANDOM | single | 26.91 | 40.85 | 2.01 | 0 |
| LWKR | single | 29.52 | 43.76 | 0.0 | 0 |
| 2PT+WINQ+NPT | composite | 29.52 | 43.76 | 0.0 | 0 |
| MOR | single | 29.52 | 43.76 | 0.0 | 0 |
| FIFO | single | 29.52 | 43.76 | 0.0 | 0 |
| LPT | single | 29.52 | 43.76 | 0.0 | 0 |
| PT+WINQ | composite | 29.52 | 43.76 | 0.0 | 0 |
| SPT | single | 29.52 | 43.76 | 0.0 | 0 |

Per instance, the best composite rule beats the best single rule on 0 of 3 instances, ties on 3; mean makespan change -0.00% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
