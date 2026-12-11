"""Experiment 04: reinforcement learning that picks a dispatching rule at
every decision (PPO, trained from scratch on makespan).

Compared on the test set with each fixed rule in the same builder, the best
fixed rule per instance (chosen after the fact), a random rule per decision,
the best of all 20 rules of experiments 01/03, CP-SAT (30 s) and the best
known schedule.

    python experiments/04_rule_selection_rl/run.py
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
from rulesel import N_FEATURES, RULE_NAMES, rollout  # noqa: E402

from fabsched.bench import BENCH, ROOT, best_rule, make, test_set, train_set  # noqa: E402
from fabsched.learn.nets import SetScorer  # noqa: E402
from fabsched.learn.ppo import ppo  # noqa: E402
from fabsched.report import to_markdown  # noqa: E402
from fabsched.toyfab import BENCHMARK_SIZES  # noqa: E402

OUT = ROOT / "results" / "04_rule_selection_rl"
VAL_SEEDS = range(200, 208)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ppo-iters", type=int, default=100)
    ap.add_argument("--group", type=int, default=16)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(1)
    log_lines: list[str] = []

    def log(msg: str) -> None:
        print(msg, flush=True)
        log_lines.append(msg)

    train = train_set()
    val = [make(lots, steps, s) for lots, steps in BENCHMARK_SIZES[:2] for s in VAL_SEEDS]
    val_ref = {i.name: best_rule(i)[1].makespan for i in val}

    def evaluate(policy) -> float:
        with torch.no_grad():
            return statistics.mean(rollout(i, policy, "greedy")[1].makespan / val_ref[i.name] for i in val)

    torch.manual_seed(args.seed)
    net = SetScorer(N_FEATURES)
    t0 = time.perf_counter()
    hist = ppo(net, lambda i, p, m: (lambda r: (r[0], r[1].makespan))(rollout(i, p, m)), train,
               iters=args.ppo_iters, group=args.group, seed=args.seed, log=log, evaluate=lambda: evaluate(net))
    secs = time.perf_counter() - t0
    log(f"PPO done in {secs:.0f}s")
    torch.save(net.state_dict(), OUT / "policy.pt")
    json.dump(hist, open(OUT / "ppo_history.json", "w"), indent=1)

    ref = pd.read_csv(BENCH / "test_reference.csv").set_index("name")
    rows, usage = [], {r: 0 for r in RULE_NAMES}
    for inst in test_set():
        r = ref.loc[inst.name]
        base = {"name": inst.name, "operations": inst.n_ops, "best_known": r.best_known}
        fixed = {}
        for rule in RULE_NAMES:
            s = rollout(inst, None, rule)[1]
            s.validate(inst)
            fixed[rule] = s.makespan
            rows.append({**base, "method": f"fixed {rule}", "makespan": s.makespan})
        rows.append({**base, "method": "best fixed rule (after the fact)", "makespan": min(fixed.values())})
        rnd = [rollout(inst, None, "random", seed=k)[1].makespan for k in range(10)]
        rows.append({**base, "method": "random rule each decision (mean of 10)", "makespan": statistics.mean(rnd)})
        with torch.no_grad():
            _, s, counts = rollout(inst, net, "greedy")
        s.validate(inst)
        for k, v in counts.items():
            usage[k] += v
        rows.append({**base, "method": "RL rule selection (greedy)", "makespan": s.makespan})
        rows.append({**base, "method": "best of all 20 rules (exp 01 + 03)", "makespan": r.best_rule_makespan})
        rows.append({**base, "method": "CP-SAT 30 s", "makespan": r.cpsat_makespan})
    df = pd.DataFrame(rows)
    df["gap_to_best_known_pct"] = 100 * (df.makespan / df.best_known - 1)
    df.to_csv(OUT / "results_test.csv", index=False)
    order = list(dict.fromkeys(df.method))
    table = (
        df.pivot_table(index="method", columns="operations", values="gap_to_best_known_pct", aggfunc="mean")
        .reindex(order).round(2)
    )
    table.columns = [f"{c} ops" for c in table.columns]
    table["mean"] = df.groupby("method").gap_to_best_known_pct.mean().reindex(order).round(2)
    table = table.sort_values("mean")
    total = sum(usage.values()) or 1
    use = pd.DataFrame({"share_of_decisions": {k: round(v / total, 3) for k, v in usage.items()}}).sort_values(
        "share_of_decisions", ascending=False)
    md = [
        "# Experiment 04 results (toy fab with machine speeds, test seeds 0-2)",
        "",
        f"Gap = makespan / best known - 1, in %. PPO {args.ppo_iters} iterations, {secs:.0f} s on 1 CPU thread.",
        "",
        "## Gap to the best known schedule (%)",
        "",
        to_markdown(table),
        "",
        "## Which rules the trained policy picks on the test set",
        "",
        to_markdown(use),
        "",
    ]
    (OUT / "results_test.md").write_text("\n".join(md))
    (OUT / "train_log.txt").write_text("\n".join(log_lines) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
