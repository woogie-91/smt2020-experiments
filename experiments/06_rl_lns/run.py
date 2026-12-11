"""Experiment 06: CP-SAT large neighbourhood search where a learned policy
picks which time window to re-solve (PPO, trained from scratch).

Every method starts from the best of all 20 rules and gets the same number
of LNS steps with the same CP-SAT work limit per step, so only the choice of
window differs: windows in turn (sweep), a random window, or the policy.
CP-SAT on the whole problem for 30 s is the reference.

    python experiments/06_rl_lns/run.py
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import pandas as pd
import torch

sys.path.insert(0, str(Path(__file__).parent))
from lns import N_FEATURES, lns  # noqa: E402

from fabsched.bench import BENCH, ROOT, best_rule, make, test_set, train_set  # noqa: E402
from fabsched.learn.nets import SetScorer  # noqa: E402
from fabsched.learn.ppo import ppo  # noqa: E402
from fabsched.report import to_markdown  # noqa: E402
from fabsched.toyfab import BENCHMARK_SIZES  # noqa: E402

OUT = ROOT / "results" / "06_rl_lns"
VAL_SEEDS = range(200, 208)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ppo-iters", type=int, default=30)
    ap.add_argument("--batch", type=int, default=4)
    ap.add_argument("--group", type=int, default=8)
    ap.add_argument("--train-steps", type=int, default=15)
    ap.add_argument("--test-steps", type=int, default=30)
    ap.add_argument("--work", type=float, default=0.5, help="CP-SAT deterministic work limit per LNS step")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--skip-train", action="store_true", help="load the saved policy and only run the test")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(1)
    log_lines: list[str] = []

    def log(msg: str) -> None:
        print(msg, flush=True)
        log_lines.append(msg)

    train = train_set(sizes=BENCHMARK_SIZES[1:2])  # 120 operations: 48-op ones are mostly solved by rules
    starts = {i.name: best_rule(i)[1] for i in train}
    val = [make(*BENCHMARK_SIZES[1], s) for s in VAL_SEEDS]
    val_start = {i.name: best_rule(i)[1] for i in val}

    def evaluate(policy) -> float:
        return statistics.mean(
            lns(i, val_start[i.name], policy, "greedy", args.train_steps, work=args.work)[1].makespan
            / val_start[i.name].makespan
            for i in val
        )

    if args.skip_train:
        net = SetScorer(N_FEATURES)
        net.load_state_dict(torch.load(OUT / "policy.pt"))
        secs = json.load(open(OUT / "train_info.json"))["secs"]
        log_lines[:] = (OUT / "train_log.txt").read_text().splitlines()
    else:
        for mode in ("sweep", "random"):
            score = statistics.mean(
                lns(i, val_start[i.name], None, mode, args.train_steps, work=args.work)[1].makespan
                / val_start[i.name].makespan for i in val
            )
            log(f"validation {mode}: {score:.4f} (final makespan / start)")

        torch.manual_seed(args.seed)
        net = SetScorer(N_FEATURES)
        t0 = time.perf_counter()
        counter = {"n": 0}

        def rollout(inst, policy, mode):
            counter["n"] += 1
            steps, s, _ = lns(inst, starts[inst.name], policy, mode, args.train_steps, work=args.work)
            return steps, s.makespan

        hist = ppo(net, rollout, train, iters=args.ppo_iters, batch_instances=args.batch, group=args.group,
                   seed=args.seed, log=log, evaluate=lambda: evaluate(net), eval_every=5)
        secs = time.perf_counter() - t0
        log(f"PPO done in {secs:.0f}s ({counter['n']} training episodes)")
        torch.save(net.state_dict(), OUT / "policy.pt")
        json.dump(hist, open(OUT / "ppo_history.json", "w"), indent=1)

        json.dump({"secs": secs}, open(OUT / "train_info.json", "w"))

    ref = pd.read_csv(BENCH / "test_reference.csv").set_index("name")
    rows, traces = [], {}
    for inst in test_set():
        r = ref.loc[inst.name]
        start = best_rule(inst)[1]
        base = {"name": inst.name, "operations": inst.n_ops, "best_known": r.best_known}
        rows.append({**base, "method": "start: best of all 20 rules", "makespan": start.makespan})
        runs = {"LNS sweep": ("sweep", 0), "RL-guided LNS, greedy": ("greedy", 0)}
        runs.update({f"LNS random (seed {k})": ("random", k) for k in range(5)})
        runs.update({f"RL-guided LNS, sampled (seed {k})": ("sample", k) for k in range(5)})
        for name, (mode, seed) in runs.items():
            torch.manual_seed(seed)
            t1 = time.perf_counter()
            _, s, tr = lns(inst, start, net, mode, args.test_steps, work=args.work, seed=seed)
            s.validate(inst)
            traces[f"{inst.name}|{name}"] = tr
            rows.append({**base, "method": name, "makespan": s.makespan, "seconds": time.perf_counter() - t1})
        rows.append({**base, "method": "CP-SAT full 30 s", "makespan": r.cpsat_makespan, "seconds": r.cpsat_seconds})
    df = pd.DataFrame(rows)
    df["gap_to_best_known_pct"] = 100 * (df.makespan / df.best_known - 1)
    df.to_csv(OUT / "results_test.csv", index=False)
    json.dump(traces, open(OUT / "traces_test.json", "w"))
    df["method_key"] = df.method.str.replace(r" \(seed \d\)", " (mean of 5 seeds)", regex=True)
    order = list(dict.fromkeys(df.method_key))
    table = (
        df.pivot_table(index="method_key", columns="operations", values="gap_to_best_known_pct", aggfunc="mean")
        .reindex(order).round(2)
    )
    table.columns = [f"{c} ops" for c in table.columns]
    table["mean"] = df.groupby("method_key").gap_to_best_known_pct.mean().reindex(order).round(2)
    table["mean_seconds"] = df.groupby("method_key").seconds.mean().reindex(order).round(1)
    table.index.name = "method"
    md = [
        "# Experiment 06 results (toy fab with machine speeds, test seeds 0-2)",
        "",
        f"Gap = makespan / best known - 1, in %. Every LNS run: {args.test_steps} steps, window = 25% of the "
        f"horizon, CP-SAT work limit {args.work} per step, 1 thread. PPO {args.ppo_iters} iterations on 120 "
        f"operation instances, {secs:.0f} s.",
        "",
        to_markdown(table),
        "",
    ]
    (OUT / "results_test.md").write_text("\n".join(md))
    (OUT / "train_log.txt").write_text("\n".join(log_lines) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
