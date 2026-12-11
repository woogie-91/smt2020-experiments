# Experiment 01 results (smt2020_lots50)

3 instances, 2000 to 8000 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| MOR | single | 46.93 | 67.76 | 0.46 | 1 |
| PT/TWKR | composite | 47.1 | 68.68 | 0.37 | 1 |
| FIFO | single | 47.42 | 65.84 | 0.0 | 2 |
| WEIGHTED | composite (tuned) | 50.22 | 77.48 | -1.54 | 0 |
| SPT | single | 50.39 | 67.12 | -2.14 | 0 |
| MWKR>SPT | composite | 53.2 | 77.48 | -3.65 | 0 |
| MWKR | single | 53.2 | 77.48 | -3.65 | 0 |
| MWKR-PT | composite | 53.2 | 77.48 | -3.65 | 0 |
| LPT | single | 53.48 | 71.4 | -4.2 | 0 |
| LWKR | single | 54.84 | 72.33 | -5.16 | 0 |
| 2PT+WINQ+NPT | composite | 54.84 | 72.33 | -5.16 | 0 |
| PT+WINQ | composite | 54.84 | 72.33 | -5.16 | 0 |
| RANDOM | single | 57.42 | 74.86 | -6.94 | 0 |

Per instance, the best composite rule beats the best single rule on 0 of 3 instances, ties on 1; mean makespan change +0.63% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
