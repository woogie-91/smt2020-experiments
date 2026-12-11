# Experiment 05 results (toy fab with machine speeds, test seeds 0-2)

Gap = makespan / best known - 1, in %. Imitation 229 s, PPO 40 iterations 629 s, 1 CPU thread. Trained on 48 and 120 operations only.

| method | 48 ops | 120 ops | 400 ops | mean |
|---|---|---|---|---|
| best of all 20 rules | 2.35 | 3.81 | 1.15 | 2.44 |
| rule MWKR-PT + earliest finish | 4.93 | 6.58 | 6.51 | 6.01 |
| GNN imitation (greedy) | 3.2 | 7.43 | 6.25 | 5.63 |
| GNN imitation + PPO (greedy) | 5.19 | 9.32 | 6.56 | 7.02 |
| CP-SAT 30 s | 0.0 | 0.0 | 0.0 | 0.0 |
