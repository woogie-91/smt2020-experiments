"""Experiment 05: GNN policy that picks the (lot, machine) pair directly.

Same recipe as experiment 03 (imitation of the teacher schedules with one
DAgger round, then PPO fine-tuning on makespan), but the policy now decides
the lot as well as the machine, from a graph of all operations, so no
dispatching rule is involved. Trained on 48 and 120 operation instances; the
400 operation test instances check whether it carries over to larger fabs.

    python experiments/05_gnn_dispatching/run.py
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
from gnn import GNNPolicy, Graph, gnn_logp, rollout  # noqa: E402

from fabsched.bench import BENCH, ROOT, best_rule, load_schedule, make, test_set, train_set  # noqa: E402
from fabsched.learn.ppo import imitate, ppo  # noqa: E402
from fabsched.report import to_markdown  # noqa: E402
from fabsched.sim import run_rule  # noqa: E402
from fabsched.toyfab import BENCHMARK_SIZES  # noqa: E402

OUT = ROOT / "results" / "05_gnn_dispatching"
VAL_SEEDS = range(200, 208)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--il-epochs", type=int, default=30)
    ap.add_argument("--ppo-iters", type=int, default=40)
    ap.add_argument("--batch", type=int, default=6)
    ap.add_argument("--group", type=int, default=8)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(1)
    log_lines: list[str] = []

    def log(msg: str) -> None:
        print(msg, flush=True)
        log_lines.append(msg)

    train = train_set()
    graphs = {i.name: Graph(i) for i in train}
    teachers = {}
    for i in train:
        s = load_schedule(i, BENCH / "train")
        teachers[i.name] = {(a.job, a.op_index): (a.machine, a.start) for a in s.assignments}
    val = [make(lots, steps, s) for lots, steps in BENCHMARK_SIZES[:2] for s in VAL_SEEDS]
    val_ref = {i.name: best_rule(i)[1].makespan for i in val}
    val_graphs = {i.name: Graph(i) for i in val}

    def evaluate(policy) -> float:
        return statistics.mean(
            rollout(i, policy, "greedy", graph=val_graphs[i.name])[1].makespan / val_ref[i.name] for i in val
        )

    torch.manual_seed(args.seed)
    net = GNNPolicy()
    t0 = time.perf_counter()
    data = []
    for i in train:
        data += rollout(i, None, "teacher", teachers[i.name], graphs[i.name])[0]
    log(f"imitation: {len(data)} decisions from {len(train)} teacher schedules")
    imitate(net, data, epochs=args.il_epochs // 2, seed=args.seed, log=log, logp_fn=gnn_logp)
    for i in train:
        data += rollout(i, net, "dagger", teachers[i.name], graphs[i.name])[0]
    log(f"DAgger: {len(data)} decisions after one round with the policy")
    imitate(net, data, epochs=args.il_epochs - args.il_epochs // 2, seed=args.seed + 1, log=log, logp_fn=gnn_logp)
    il_secs = time.perf_counter() - t0
    log(f"imitation done in {il_secs:.0f}s, validation {evaluate(net):.4f} (greedy / best rule)")
    torch.save(net.state_dict(), OUT / "policy_il.pt")
    il_state = {k: v.clone() for k, v in net.state_dict().items()}

    t0 = time.perf_counter()
    hist = ppo(net, lambda i, p, m: (lambda r: (r[0], r[1].makespan))(rollout(i, p, m, graph=graphs[i.name])),
               train, iters=args.ppo_iters, batch_instances=args.batch, group=args.group, seed=args.seed,
               log=log, evaluate=lambda: evaluate(net), logp_fn=gnn_logp)
    ppo_secs = time.perf_counter() - t0
    log(f"PPO done in {ppo_secs:.0f}s")
    torch.save(net.state_dict(), OUT / "policy_il_ppo.pt")
    json.dump(hist, open(OUT / "ppo_history.json", "w"), indent=1)
    il_net = GNNPolicy()
    il_net.load_state_dict(il_state)

    ref = pd.read_csv(BENCH / "test_reference.csv").set_index("name")
    rows = []
    for inst in test_set():
        r = ref.loc[inst.name]
        g = Graph(inst)
        base = {"name": inst.name, "operations": inst.n_ops, "best_known": r.best_known}
        rows.append({**base, "method": f"best of all 20 rules ({r.best_rule})", "makespan": r.best_rule_makespan})
        s = run_rule(inst, "MWKR-PT")
        rows.append({**base, "method": "rule MWKR-PT + earliest finish", "makespan": s.makespan})
        for name, pol in (("GNN imitation", il_net), ("GNN imitation + PPO", net)):
            t1 = time.perf_counter()
            s = rollout(inst, pol, "greedy", graph=g)[1]
            s.validate(inst)
            rows.append({**base, "method": f"{name} (greedy)", "makespan": s.makespan,
                         "seconds": round(time.perf_counter() - t1, 2)})
        rows.append({**base, "method": "CP-SAT 30 s", "makespan": r.cpsat_makespan})
    df = pd.DataFrame(rows)
    df["gap_to_best_known_pct"] = 100 * (df.makespan / df.best_known - 1)
    df.to_csv(OUT / "results_test.csv", index=False)
    df["method_key"] = df.method.str.replace(r"best of all 20 rules \(.*\)", "best of all 20 rules", regex=True)
    order = list(dict.fromkeys(df.method_key))
    table = (
        df.pivot_table(index="method_key", columns="operations", values="gap_to_best_known_pct", aggfunc="mean")
        .reindex(order).round(2)
    )
    table.columns = [f"{c} ops" for c in table.columns]
    table["mean"] = df.groupby("method_key").gap_to_best_known_pct.mean().reindex(order).round(2)
    table.index.name = "method"
    md = [
        "# Experiment 05 results (toy fab with machine speeds, test seeds 0-2)",
        "",
        f"Gap = makespan / best known - 1, in %. Imitation {il_secs:.0f} s, PPO {args.ppo_iters} iterations "
        f"{ppo_secs:.0f} s, 1 CPU thread. Trained on 48 and 120 operations only.",
        "",
        to_markdown(table),
        "",
    ]
    (OUT / "results_test.md").write_text("\n".join(md))
    (OUT / "train_log.txt").write_text("\n".join(log_lines) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
