# Experiment 04 results (toy fab with machine speeds, test seeds 0-2)

Gap = makespan / best known - 1, in %. PPO 300 iterations, 263 s on 1 CPU thread.

## Gap to the best known schedule (%)

| method | 48 ops | 120 ops | 400 ops | mean |
|---|---|---|---|---|
| CP-SAT 30 s | 0.0 | 0.0 | 0.0 | 0.0 |
| best of all 20 rules (exp 01 + 03) | 2.35 | 3.81 | 1.15 | 2.44 |
| best fixed rule (after the fact) | 3.54 | 3.84 | 1.15 | 2.84 |
| RL rule selection (greedy) | 4.47 | 3.81 | 4.85 | 4.38 |
| fixed FIFO | 4.98 | 7.38 | 4.15 | 5.5 |
| random rule each decision (mean of 10) | 6.2 | 7.77 | 3.96 | 5.98 |
| fixed MWKR-PT | 4.93 | 6.58 | 6.51 | 6.01 |
| fixed MWKR | 4.93 | 6.58 | 6.51 | 6.01 |
| fixed PT/TWKR | 4.93 | 6.58 | 6.79 | 6.1 |
| fixed MOR | 4.98 | 7.24 | 7.59 | 6.6 |
| fixed 2PT+WINQ+NPT | 10.92 | 8.85 | 7.47 | 9.08 |
| fixed PT+WINQ | 11.23 | 10.4 | 5.69 | 9.11 |
| fixed LPT | 8.85 | 8.86 | 10.81 | 9.51 |
| fixed LWKR | 11.09 | 12.92 | 10.33 | 11.45 |
| fixed SPT | 11.66 | 15.52 | 11.38 | 12.85 |

## Which rules the trained policy picks on the test set

|  | share_of_decisions |
|---|---|
| MWKR | 0.331 |
| MWKR-PT | 0.21 |
| LPT | 0.141 |
| 2PT+WINQ+NPT | 0.127 |
| PT/TWKR | 0.064 |
| LWKR | 0.063 |
| PT+WINQ | 0.02 |
| SPT | 0.02 |
| MOR | 0.014 |
| FIFO | 0.009 |
