# Held-out check of the learned dispatching policies (experiments 03-05)

70 instances (seeds 300-329 at 48 and 120 operations, 300-309 at 400). Gap = makespan / best of all 20 rules on the same instance - 1, in %. share_at_least_best_fixed = share of instances where the method is no worse than the best of the 10 fixed rules in the same step-by-step builder.

| method | 48 ops | 120 ops | 400 ops | mean | share_at_least_best_fixed |
|---|---|---|---|---|---|
| 04 RL rule selection | 1.48 | 1.26 | 4.21 | 1.78 | 0.6 |
| 05 GNN, imitation + PPO | 2.33 | 2.24 | 7.15 | 2.98 | 0.46 |
| 05 GNN, imitation | 1.97 | 3.57 | 6.85 | 3.35 | 0.46 |
| 03 machine policy, PPO only | 2.29 | 2.99 | 9.37 | 3.6 | 0.47 |
| fixed MWKR | 2.29 | 2.99 | 9.37 | 3.6 | 0.47 |
| fixed MWKR-PT | 2.29 | 2.99 | 9.47 | 3.62 | 0.47 |
| fixed PT/TWKR | 2.55 | 3.12 | 8.98 | 3.71 | 0.46 |
| 03 machine policy, imitation | 2.3 | 3.34 | 9.33 | 3.75 | 0.43 |
| fixed MOR | 2.98 | 3.11 | 10.26 | 4.08 | 0.44 |
| fixed FIFO | 2.7 | 4.95 | 5.69 | 4.09 | 0.37 |
| fixed PT+WINQ | 4.51 | 5.54 | 8.7 | 5.55 | 0.36 |
| fixed 2PT+WINQ+NPT | 4.65 | 6.82 | 7.62 | 6.0 | 0.31 |
| fixed LPT | 4.14 | 7.3 | 8.91 | 6.18 | 0.44 |
| fixed SPT | 5.02 | 8.12 | 8.62 | 6.86 | 0.29 |
| fixed LWKR | 7.0 | 11.2 | 13.17 | 9.68 | 0.19 |
