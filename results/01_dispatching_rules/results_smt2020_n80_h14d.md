# Experiment 01 results (smt2020_n80_h14d)

3 instances, 56807 to 56915 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

## Objective: lots on time first, then makespan

| rule | on_time_pct | hot_on_time_pct | mean_tardiness | mean_cycle_time | makespan | wins |
|---|---|---|---|---|---|---|
| MWKR-PT | 100.0 | 100.0 | 0.0 | 5558.1 | 25622.0 | 2 |
| MWKR | 100.0 | 100.0 | 0.0 | 5555.3 | 25643.4 | 1 |
| MWKR>SPT | 100.0 | 100.0 | 0.0 | 5555.3 | 25643.4 | 1 |
| PT/TWKR | 100.0 | 100.0 | 0.0 | 5559.9 | 25653.1 | 1 |
| WEIGHTED | 100.0 | 100.0 | 0.0 | 5566.5 | 25664.8 | 0 |
| MOR | 100.0 | 100.0 | 0.0 | 5552.5 | 25752.6 | 0 |
| FIFO | 100.0 | 100.0 | 0.0 | 5539.5 | 25776.4 | 0 |
| SPT | 100.0 | 100.0 | 0.0 | 5539.1 | 25780.0 | 0 |
| LPT | 100.0 | 100.0 | 0.0 | 5554.1 | 25783.2 | 0 |
| CR | 100.0 | 100.0 | 0.0 | 5534.0 | 25783.5 | 0 |
| SLACK | 100.0 | 100.0 | 0.0 | 5525.2 | 25786.6 | 0 |
| 2PT+WINQ+NPT | 100.0 | 100.0 | 0.0 | 5553.3 | 25788.5 | 0 |
| RANDOM | 100.0 | 100.0 | 0.0 | 5534.4 | 25790.1 | 0 |
| PT+WINQ | 100.0 | 100.0 | 0.0 | 5539.7 | 25812.2 | 0 |
| EDD | 100.0 | 100.0 | 0.0 | 5540.0 | 25813.6 | 0 |
| EDD>MWKR | 100.0 | 100.0 | 0.0 | 5540.0 | 25813.6 | 0 |
| LWKR | 100.0 | 100.0 | 0.0 | 5530.5 | 25849.5 | 0 |

wins: instances where the rule is best on (lots on time, then makespan), ties counted for every rule tied; RANDOM excluded. Times in minutes. hot = lots with a priority above regular.

## Makespan

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| MWKR-PT | composite | 1.5 | 2.36 | 0.6 | 2 |
| MWKR | single | 1.59 | 2.36 | 0.52 | 1 |
| MWKR>SPT | composite | 1.59 | 2.36 | 0.52 | 1 |
| PT/TWKR | composite | 1.62 | 2.68 | 0.48 | 1 |
| WEIGHTED | composite (tuned) | 1.67 | 2.72 | 0.43 | 0 |
| MOR | single | 2.01 | 2.77 | 0.09 | 0 |
| FIFO | single | 2.11 | 2.67 | 0.0 | 0 |
| SPT | single | 2.13 | 3.04 | -0.01 | 0 |
| LPT | single | 2.14 | 2.85 | -0.03 | 0 |
| CR | composite | 2.14 | 2.87 | -0.03 | 0 |
| SLACK | composite | 2.15 | 3.15 | -0.04 | 0 |
| 2PT+WINQ+NPT | composite | 2.16 | 2.83 | -0.05 | 0 |
| RANDOM | single | 2.17 | 3.04 | -0.05 | 0 |
| PT+WINQ | composite | 2.25 | 2.72 | -0.14 | 0 |
| EDD>MWKR | composite | 2.26 | 2.93 | -0.14 | 0 |
| EDD | single | 2.26 | 2.93 | -0.14 | 0 |
| LWKR | single | 2.4 | 3.28 | -0.28 | 0 |

Per instance, the best composite rule beats the best single rule on 2 of 3 instances, ties on 1; mean makespan change -0.15% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
