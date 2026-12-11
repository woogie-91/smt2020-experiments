# Experiment 06 results (toy fab with machine speeds, test seeds 0-2)

Gap = makespan / best known - 1, in %. Every LNS run: 30 steps, window = 25% of the horizon, CP-SAT work limit 0.5 per step, 1 thread. PPO 30 iterations on 120 operation instances, 669 s.

| method | 48 ops | 120 ops | 400 ops | mean | mean_seconds |
|---|---|---|---|---|---|
| start: best of all 20 rules | 2.35 | 3.81 | 1.15 | 2.44 | nan |
| LNS sweep | 0.0 | 0.12 | -0.29 | -0.06 | 16.3 |
| RL-guided LNS, greedy | 1.69 | 2.16 | 0.01 | 1.29 | 18.6 |
| LNS random (mean of 5 seeds) | 0.05 | 0.52 | -0.28 | 0.1 | 15.4 |
| RL-guided LNS, sampled (mean of 5 seeds) | 0.0 | 0.4 | -0.28 | 0.04 | 15.8 |
| CP-SAT full 30 s | 0.0 | 0.0 | 0.0 | 0.0 | 10.2 |
