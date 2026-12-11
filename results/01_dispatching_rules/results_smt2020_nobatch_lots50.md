# Experiment 01 results (smt2020)

3 instances, 2000 to 8000 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| RANDOM | single | 61.69 | 96.2 | 18.38 | 0 |
| MWKR-PT | composite | 64.12 | 98.68 | 17.12 | 3 |
| MWKR | single | 64.12 | 98.68 | 17.12 | 3 |
| MWKR>SPT | composite | 64.12 | 98.68 | 17.12 | 3 |
| PT/TWKR | composite | 64.12 | 98.68 | 17.12 | 3 |
| WEIGHTED | composite (tuned) | 64.12 | 98.68 | 17.12 | 3 |
| PT+WINQ | composite | 97.14 | 131.65 | 0.09 | 0 |
| 2PT+WINQ+NPT | composite | 97.32 | 131.83 | 0.0 | 0 |
| SPT | single | 97.32 | 131.83 | 0.0 | 0 |
| FIFO | single | 97.32 | 131.83 | 0.0 | 0 |
| MOR | single | 97.32 | 131.83 | 0.0 | 0 |
| LWKR | single | 97.77 | 132.28 | -0.23 | 0 |
| LPT | single | 97.77 | 132.28 | -0.23 | 0 |

Per instance, the best composite rule beats the best single rule on 0 of 3 instances, ties on 3; mean makespan change -0.00% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
