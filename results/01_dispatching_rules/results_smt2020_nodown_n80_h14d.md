# Experiment 01 results (smt2020_n80_h14d)

3 instances, 56807 to 56915 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

## Objective: lots on time first, then makespan

| rule | on_time_pct | hot_on_time_pct | mean_tardiness | mean_cycle_time | makespan | wins |
|---|---|---|---|---|---|---|
| MWKR | 100.0 | 100.0 | 0.0 | 5244.3 | 25358.4 | 2 |
| MWKR>SPT | 100.0 | 100.0 | 0.0 | 5244.3 | 25358.4 | 2 |
| MWKR-PT | 100.0 | 100.0 | 0.0 | 5241.9 | 25360.8 | 0 |
| PT/TWKR | 100.0 | 100.0 | 0.0 | 5241.3 | 25371.0 | 0 |
| WEIGHTED | 100.0 | 100.0 | 0.0 | 5242.4 | 25371.0 | 0 |
| LPT | 100.0 | 100.0 | 0.0 | 5240.4 | 25373.7 | 0 |
| RANDOM | 100.0 | 100.0 | 0.0 | 5241.0 | 25375.8 | 0 |
| PT+WINQ | 100.0 | 100.0 | 0.0 | 5236.3 | 25378.5 | 1 |
| MOR | 100.0 | 100.0 | 0.0 | 5244.6 | 25380.7 | 0 |
| CR | 100.0 | 100.0 | 0.0 | 5238.6 | 25385.0 | 0 |
| 2PT+WINQ+NPT | 100.0 | 100.0 | 0.0 | 5241.8 | 25385.1 | 0 |
| EDD | 100.0 | 100.0 | 0.0 | 5248.7 | 25388.2 | 0 |
| EDD>MWKR | 100.0 | 100.0 | 0.0 | 5248.7 | 25388.2 | 0 |
| SLACK | 100.0 | 100.0 | 0.0 | 5235.9 | 25388.5 | 1 |
| FIFO | 100.0 | 100.0 | 0.0 | 5241.0 | 25396.4 | 0 |
| SPT | 100.0 | 100.0 | 0.0 | 5238.3 | 25402.4 | 0 |
| LWKR | 100.0 | 100.0 | 0.0 | 5245.6 | 25417.7 | 0 |

wins: instances where the rule is best on (lots on time, then makespan), ties counted for every rule tied; RANDOM excluded. Times in minutes. hot = lots with a priority above regular.

## Makespan

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| MWKR-PT | composite | 0.46 | 0.61 | 0.14 | 0 |
| MWKR>SPT | composite | 0.46 | 0.61 | 0.15 | 2 |
| MWKR | single | 0.46 | 0.61 | 0.15 | 2 |
| PT/TWKR | composite | 0.5 | 0.61 | 0.1 | 0 |
| WEIGHTED | composite (tuned) | 0.5 | 0.61 | 0.1 | 0 |
| LPT | single | 0.52 | 0.75 | 0.09 | 0 |
| RANDOM | single | 0.52 | 0.69 | 0.08 | 0 |
| PT+WINQ | composite | 0.53 | 0.73 | 0.07 | 1 |
| MOR | single | 0.55 | 0.79 | 0.06 | 0 |
| CR | composite | 0.56 | 0.76 | 0.04 | 0 |
| 2PT+WINQ+NPT | composite | 0.56 | 0.71 | 0.04 | 0 |
| EDD | single | 0.57 | 0.76 | 0.03 | 0 |
| EDD>MWKR | composite | 0.57 | 0.76 | 0.03 | 0 |
| SLACK | composite | 0.58 | 0.8 | 0.03 | 1 |
| FIFO | single | 0.6 | 0.82 | 0.0 | 0 |
| SPT | single | 0.63 | 0.86 | -0.02 | 0 |
| LWKR | single | 0.69 | 0.97 | -0.08 | 0 |

Per instance, the best composite rule beats the best single rule on 1 of 3 instances, ties on 2; mean makespan change -0.00% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
