# Experiment 01 results (smt2020_full_h14d)

3 instances, 333400 to 333558 operations each. Gap is measured against a simple lower bound, so it overstates the true optimality gap.

## Objective: lots on time first, then makespan

| rule | on_time_pct | hot_on_time_pct | mean_tardiness | mean_cycle_time | makespan | wins |
|---|---|---|---|---|---|---|
| FIFO | 100.0 | 100.0 | 0.0 | 33401.1 | 63066.9 | 1 |
| RANDOM | 100.0 | 100.0 | 0.0 | 33063.8 | 63185.2 | 0 |
| SPT | 100.0 | 100.0 | 0.0 | 33944.7 | 63569.9 | 0 |
| PT+WINQ | 100.0 | 100.0 | 0.0 | 33454.6 | 63734.3 | 0 |
| 2PT+WINQ+NPT | 100.0 | 100.0 | 0.0 | 33992.9 | 64106.9 | 0 |
| CR | 100.0 | 100.0 | 0.0 | 34932.0 | 64240.9 | 1 |
| SLACK | 100.0 | 100.0 | 0.0 | 32834.2 | 64353.2 | 0 |
| EDD | 100.0 | 100.0 | 0.0 | 33169.9 | 65716.0 | 0 |
| EDD>MWKR | 100.0 | 100.0 | 0.0 | 33169.9 | 65716.0 | 0 |
| LWKR | 100.0 | 100.0 | 0.0 | 33003.5 | 65729.6 | 0 |
| LPT | 100.0 | 100.0 | 0.0 | 34643.3 | 65740.3 | 0 |
| PT/TWKR | 99.9 | 100.0 | 2.2 | 35590.9 | 62829.6 | 0 |
| WEIGHTED | 99.9 | 100.0 | 1.8 | 35435.2 | 63298.5 | 1 |
| MWKR-PT | 97.2 | 100.0 | 132.1 | 36861.3 | 63657.9 | 0 |
| MWKR | 96.7 | 100.0 | 118.8 | 36594.4 | 63525.4 | 0 |
| MWKR>SPT | 96.4 | 100.0 | 112.9 | 36694.2 | 63692.0 | 0 |
| MOR | 95.0 | 100.0 | 178.2 | 37554.3 | 64592.6 | 0 |

wins: instances where the rule is best on (lots on time, then makespan), ties counted for every rule tied; RANDOM excluded. Times in minutes. hot = lots with a priority above regular.

## Makespan

| rule | type | mean_gap_pct | max_gap_pct | mean_vs_fifo_pct | best_on_instances |
|---|---|---|---|---|---|
| PT/TWKR | composite | 14.74 | 15.64 | 0.37 | 0 |
| FIFO | single | 15.17 | 16.03 | 0.0 | 1 |
| RANDOM | single | 15.38 | 15.83 | -0.19 | 0 |
| WEIGHTED | composite (tuned) | 15.59 | 17.18 | -0.38 | 0 |
| MWKR | single | 16.01 | 19.56 | -0.75 | 1 |
| SPT | single | 16.09 | 16.1 | -0.81 | 0 |
| MWKR-PT | composite | 16.25 | 19.09 | -0.96 | 1 |
| MWKR>SPT | composite | 16.31 | 19.56 | -1.02 | 0 |
| PT+WINQ | composite | 16.38 | 17.2 | -1.06 | 0 |
| 2PT+WINQ+NPT | composite | 17.07 | 18.22 | -1.65 | 0 |
| CR | composite | 17.31 | 19.07 | -1.87 | 0 |
| SLACK | composite | 17.52 | 19.06 | -2.06 | 0 |
| MOR | single | 17.96 | 20.55 | -2.44 | 0 |
| EDD | single | 20.0 | 21.45 | -4.22 | 0 |
| EDD>MWKR | composite | 20.0 | 21.45 | -4.22 | 0 |
| LWKR | single | 20.03 | 21.57 | -4.24 | 0 |
| LPT | single | 20.05 | 21.68 | -4.24 | 0 |

Per instance, the best composite rule beats the best single rule on 1 of 3 instances, ties on 0; mean makespan change +0.37% (negative = composite shorter).

mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.
