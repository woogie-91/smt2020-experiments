# Experiment 01 results (smt2020_full_h3d)

3 instances, 72706 to 72807 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

## Objective: lots on time first, then makespan

| rule | on_time_pct | hot_on_time_pct | mean_tardiness | mean_cycle_time | makespan | wins |
|---|---|---|---|---|---|---|
| CR | 100.0 | 100.0 | 0.0 | 28726.1 | 40140.1 | 2 |
| MWKR | 100.0 | 100.0 | 0.0 | 28764.4 | 40183.9 | 1 |
| MWKR>SPT | 100.0 | 100.0 | 0.0 | 28764.4 | 40183.9 | 1 |
| MWKR-PT | 100.0 | 100.0 | 0.0 | 28765.1 | 40215.3 | 0 |
| MOR | 100.0 | 100.0 | 0.0 | 28775.7 | 40218.1 | 0 |
| FIFO | 100.0 | 100.0 | 0.0 | 28726.2 | 40255.9 | 0 |
| LPT | 100.0 | 100.0 | 0.0 | 28744.2 | 40267.3 | 0 |
| RANDOM | 100.0 | 100.0 | 0.0 | 28750.5 | 40290.9 | 0 |
| PT+WINQ | 100.0 | 100.0 | 0.0 | 28747.2 | 40295.4 | 0 |
| PT/TWKR | 100.0 | 100.0 | 0.0 | 28775.8 | 40308.4 | 0 |
| SLACK | 100.0 | 100.0 | 0.0 | 28702.8 | 40309.1 | 0 |
| WEIGHTED | 100.0 | 100.0 | 0.0 | 28773.3 | 40339.1 | 0 |
| 2PT+WINQ+NPT | 100.0 | 100.0 | 0.0 | 28740.7 | 40347.1 | 0 |
| EDD | 100.0 | 100.0 | 0.0 | 28725.8 | 40351.6 | 0 |
| EDD>MWKR | 100.0 | 100.0 | 0.0 | 28725.8 | 40351.6 | 0 |
| SPT | 100.0 | 100.0 | 0.0 | 28729.0 | 40359.7 | 0 |
| LWKR | 100.0 | 100.0 | 0.0 | 28729.0 | 40537.1 | 0 |

wins: instances where the rule is best on (lots on time, then makespan), ties counted for every rule tied; RANDOM excluded. Times in minutes. hot = lots with a priority above regular.

## Makespan

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| CR | composite | 3.26 | 3.4 | 0.29 | 2 |
| MWKR | single | 3.37 | 3.53 | 0.18 | 1 |
| MWKR>SPT | composite | 3.37 | 3.53 | 0.18 | 1 |
| MWKR-PT | composite | 3.45 | 3.53 | 0.1 | 0 |
| MOR | single | 3.46 | 3.51 | 0.09 | 0 |
| FIFO | single | 3.56 | 3.66 | 0.0 | 0 |
| LPT | single | 3.59 | 3.67 | -0.03 | 0 |
| RANDOM | single | 3.65 | 3.71 | -0.09 | 0 |
| PT+WINQ | composite | 3.66 | 3.79 | -0.1 | 0 |
| PT/TWKR | composite | 3.69 | 3.96 | -0.13 | 0 |
| SLACK | composite | 3.69 | 3.82 | -0.13 | 0 |
| WEIGHTED | composite (tuned) | 3.77 | 3.97 | -0.21 | 0 |
| 2PT+WINQ+NPT | composite | 3.79 | 3.94 | -0.23 | 0 |
| EDD | single | 3.8 | 4.29 | -0.24 | 0 |
| EDD>MWKR | composite | 3.8 | 4.29 | -0.24 | 0 |
| SPT | single | 3.83 | 4.05 | -0.26 | 0 |
| LWKR | single | 4.28 | 4.88 | -0.7 | 0 |

Per instance, the best composite rule beats the best single rule on 2 of 3 instances, ties on 1; mean makespan change -0.06% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
