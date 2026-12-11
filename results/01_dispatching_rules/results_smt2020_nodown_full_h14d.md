# Experiment 01 results (smt2020_nodown_full_h14d)

3 instances, 333400 to 333558 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

## Objective: lots on time first, then makespan

| rule | on_time_pct | hot_on_time_pct | mean_tardiness | mean_cycle_time | makespan | wins |
|---|---|---|---|---|---|---|
| MWKR | 100.0 | 100.0 | 0.0 | 29066.7 | 56148.0 | 1 |
| MWKR>SPT | 100.0 | 100.0 | 0.0 | 29066.7 | 56148.0 | 1 |
| MOR | 100.0 | 100.0 | 0.0 | 29047.9 | 56168.6 | 0 |
| CR | 100.0 | 100.0 | 0.0 | 29038.6 | 56214.3 | 1 |
| WEIGHTED | 100.0 | 100.0 | 0.0 | 29048.1 | 56245.3 | 1 |
| MWKR-PT | 100.0 | 100.0 | 0.0 | 29059.9 | 56249.8 | 0 |
| RANDOM | 100.0 | 100.0 | 0.0 | 28998.2 | 56314.0 | 0 |
| 2PT+WINQ+NPT | 100.0 | 100.0 | 0.0 | 29020.2 | 56314.9 | 0 |
| LPT | 100.0 | 100.0 | 0.0 | 29061.6 | 56320.3 | 0 |
| PT/TWKR | 100.0 | 100.0 | 0.0 | 29058.2 | 56325.7 | 0 |
| FIFO | 100.0 | 100.0 | 0.0 | 28975.7 | 56337.1 | 0 |
| PT+WINQ | 100.0 | 100.0 | 0.0 | 28995.9 | 56351.9 | 0 |
| LWKR | 100.0 | 100.0 | 0.0 | 28994.9 | 56441.7 | 0 |
| EDD | 100.0 | 100.0 | 0.0 | 29029.2 | 56465.9 | 0 |
| EDD>MWKR | 100.0 | 100.0 | 0.0 | 29029.2 | 56465.9 | 0 |
| SPT | 100.0 | 100.0 | 0.0 | 28994.9 | 56501.1 | 0 |
| SLACK | 100.0 | 100.0 | 0.0 | 28983.9 | 56551.3 | 0 |

wins: instances where the rule is best on (lots on time, then makespan), ties counted for every rule tied; RANDOM excluded. Times in minutes. hot = lots with a priority above regular.

## Makespan

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| MWKR>SPT | composite | 2.54 | 2.72 | 0.34 | 1 |
| MWKR | single | 2.54 | 2.72 | 0.34 | 1 |
| MOR | single | 2.57 | 2.83 | 0.3 | 0 |
| CR | composite | 2.65 | 2.8 | 0.22 | 1 |
| WEIGHTED | composite (tuned) | 2.71 | 2.95 | 0.16 | 1 |
| MWKR-PT | composite | 2.72 | 2.9 | 0.16 | 0 |
| 2PT+WINQ+NPT | composite | 2.84 | 2.86 | 0.04 | 0 |
| RANDOM | single | 2.84 | 2.91 | 0.04 | 0 |
| LPT | single | 2.85 | 2.9 | 0.03 | 0 |
| PT/TWKR | composite | 2.86 | 2.93 | 0.02 | 0 |
| FIFO | single | 2.88 | 3.01 | 0.0 | 0 |
| PT+WINQ | composite | 2.9 | 3.11 | -0.03 | 0 |
| LWKR | single | 3.07 | 3.26 | -0.19 | 0 |
| EDD | single | 3.12 | 3.35 | -0.23 | 0 |
| EDD>MWKR | composite | 3.12 | 3.35 | -0.23 | 0 |
| SPT | single | 3.18 | 3.56 | -0.29 | 0 |
| SLACK | composite | 3.27 | 3.53 | -0.38 | 0 |

Per instance, the best composite rule beats the best single rule on 2 of 3 instances, ties on 1; mean makespan change -0.07% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
