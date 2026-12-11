# Experiment 01 results (smt2020_h1d)

9 instances, 2045 to 24628 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

## Objective: lots on time first, then makespan

| rule | on_time_pct | hot_on_time_pct | mean_tardiness | mean_cycle_time | makespan | wins |
|---|---|---|---|---|---|---|
| WEIGHTED | 100.0 | 100.0 | 0.0 | 12749.9 | 16582.8 | 3 |
| PT/TWKR | 100.0 | 100.0 | 0.0 | 12750.6 | 16594.3 | 3 |
| MWKR-PT | 100.0 | 100.0 | 0.0 | 12752.2 | 16595.0 | 3 |
| MWKR | 100.0 | 100.0 | 0.0 | 12752.4 | 16595.4 | 2 |
| MWKR>SPT | 100.0 | 100.0 | 0.0 | 12752.4 | 16595.4 | 2 |
| MOR | 100.0 | 100.0 | 0.0 | 12760.9 | 16607.6 | 2 |
| CR | 100.0 | 100.0 | 0.0 | 12769.6 | 16621.0 | 2 |
| 2PT+WINQ+NPT | 100.0 | 100.0 | 0.0 | 12738.8 | 16622.6 | 0 |
| PT+WINQ | 100.0 | 100.0 | 0.0 | 12753.7 | 16634.3 | 1 |
| RANDOM | 100.0 | 100.0 | 0.0 | 12747.3 | 16645.9 | 0 |
| SPT | 100.0 | 100.0 | 0.0 | 12763.7 | 16648.0 | 0 |
| FIFO | 100.0 | 100.0 | 0.0 | 12761.5 | 16648.5 | 0 |
| LPT | 100.0 | 100.0 | 0.0 | 12754.3 | 16652.5 | 0 |
| SLACK | 100.0 | 100.0 | 0.0 | 12764.9 | 16696.7 | 0 |
| EDD | 100.0 | 100.0 | 0.0 | 12757.1 | 16706.3 | 0 |
| EDD>MWKR | 100.0 | 100.0 | 0.0 | 12757.1 | 16706.3 | 0 |
| LWKR | 100.0 | 100.0 | 0.0 | 12754.9 | 16743.3 | 0 |

wins: instances where the rule is best on (lots on time, then makespan), ties counted for every rule tied; RANDOM excluded. Times in minutes. hot = lots with a priority above regular.

## Makespan

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| WEIGHTED | composite (tuned) | 2.23 | 4.08 | 0.4 | 3 |
| MWKR-PT | composite | 2.25 | 4.1 | 0.37 | 3 |
| MWKR>SPT | composite | 2.26 | 4.1 | 0.37 | 2 |
| MWKR | single | 2.26 | 4.1 | 0.37 | 2 |
| PT/TWKR | composite | 2.31 | 4.1 | 0.32 | 3 |
| CR | composite | 2.36 | 4.36 | 0.26 | 2 |
| MOR | single | 2.41 | 4.04 | 0.22 | 2 |
| FIFO | single | 2.63 | 4.31 | 0.0 | 0 |
| RANDOM | single | 2.63 | 4.33 | 0.01 | 0 |
| 2PT+WINQ+NPT | composite | 2.63 | 4.15 | 0.01 | 0 |
| SPT | single | 2.65 | 4.39 | -0.02 | 0 |
| LPT | single | 2.67 | 4.32 | -0.04 | 0 |
| PT+WINQ | composite | 2.69 | 4.5 | -0.05 | 1 |
| SLACK | composite | 2.79 | 4.74 | -0.15 | 0 |
| EDD>MWKR | composite | 2.91 | 4.9 | -0.27 | 0 |
| EDD | single | 2.91 | 4.9 | -0.27 | 0 |
| LWKR | single | 3.05 | 5.21 | -0.4 | 0 |

Per instance, the best composite rule beats the best single rule on 5 of 9 instances, ties on 2; mean makespan change -0.04% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
