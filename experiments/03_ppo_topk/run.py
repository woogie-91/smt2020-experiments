"""Experiment 03: machine choice by imitation learning + PPO, then Top-K MILP.

1. Pick the lot rule: the best step-by-step rule on the training set.
2. Imitation: roll the training instances with the teacher's machines
   (teacher forcing), then once more with the policy (DAgger), and fit the
   machine policy to the teacher's choices.
3. PPO: fine-tune the imitation policy on makespan (group baseline).
   For comparison, PPO from a random start with the same budget.
4. Test (seeds 0-2): greedy schedule of each policy, how often the best
   known machine is in the policy's top K, and the reduced MILP where each
   operation may only use its top-K machines, solved by HiGHS with the same
   30 s limit as the full MILP in the reference run.

    python experiments/03_ppo_topk/run.py
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import pandas as pd
import torch

sys.path.insert(0, str(Path(__file__).parent))
from topk import N_FEATURES, rollout  # noqa: E402

from fabsched.bench import BENCH, ROOT, best_rule, load_schedule, make, test_set, train_set  # noqa: E402
from fabsched.learn.nets import SetScorer  # noqa: E402
from fabsched.learn.ppo import imitate, ppo  # noqa: E402
from fabsched.milp import build_model, solve_highs  # noqa: E402
from fabsched.report import to_markdown  # noqa: E402
from fabsched.sim import LOT_RULES, run_rule  # noqa: E402
from fabsched.toyfab import BENCHMARK_SIZES  # noqa: E402

OUT = ROOT / "results" / "03_ppo_topk"
VAL_SEEDS = range(200, 208)


def teacher_map(inst):
    s = load_schedule(inst, BENCH / "train")
    return {(a.job, a.op_index): a.machine for a in s.assignments}


def topk_solve(args):
    inst, warm, cands, k, limit = args
    md = build_model(inst, warm, candidates=cands)
    res = solve_highs(inst, md, limit, 1)
    res.schedule.validate(inst)
    return inst.name, k, res.makespan, res.status, res.n_vars, res.seconds


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--il-epochs", type=int, default=60)
    ap.add_argument("--ppo-iters", type=int, default=100)
    ap.add_argument("--group", type=int, default=16)
    ap.add_argument("--time-limit", type=float, default=30.0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--skip-train", action="store_true", help="load the saved policies and only run the test")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(1)
    log_lines: list[str] = []

    def log(msg: str) -> None:
        print(msg, flush=True)
        log_lines.append(msg)

    train = train_set()
    teachers = {i.name: teacher_map(i) for i in train}
    teacher_ms = {i.name: load_schedule(i, BENCH / "train").makespan for i in train}

    # 1. lot rule
    rule_score = {
        r: statistics.mean(run_rule(i, r).makespan / teacher_ms[i.name] for i in train) for r in LOT_RULES
    }
    lot_rule = min(rule_score, key=rule_score.get)
    log(f"lot rule: {lot_rule} (mean makespan / teacher {rule_score[lot_rule]:.4f} on training set)")

    val = [make(lots, steps, s) for lots, steps in BENCHMARK_SIZES[:2] for s in VAL_SEEDS]
    val_ref = {i.name: best_rule(i)[1].makespan for i in val}

    def evaluate(policy) -> float:
        with torch.no_grad():
            return statistics.mean(
                rollout(i, policy, "greedy", lot_rule)[1].makespan / val_ref[i.name] for i in val
            )

    def ppo_rollout(inst, policy, mode):
        steps, s = rollout(inst, policy, mode, lot_rule)
        return steps, s.makespan

    if args.skip_train:
        nets = {}
        for name in ("il", "il_ppo", "ppo_scratch"):
            nets[name] = SetScorer(N_FEATURES)
            nets[name].load_state_dict(torch.load(OUT / f"policy_{name}.pt"))
        il, il_ppo, scratch = nets["il"], nets["il_ppo"], nets["ppo_scratch"]
        info = json.load(open(OUT / "train_info.json"))
        il_secs, ft_secs = info["il_secs"], info["ft_secs"]
        log_lines[:] = (OUT / "train_log.txt").read_text().splitlines()
    else:
        # 2. imitation (teacher forcing + one DAgger round)
        t0 = time.perf_counter()
        torch.manual_seed(args.seed)
        il = SetScorer(N_FEATURES)
        data = []
        for i in train:
            data += rollout(i, None, "teacher", lot_rule, teachers[i.name])[0]
        log(f"imitation: {len(data)} machine decisions from {len(train)} teacher schedules")
        imitate(il, data, epochs=args.il_epochs // 2, seed=args.seed, log=log)
        with torch.no_grad():
            for i in train:
                data += rollout(i, il, "dagger", lot_rule, teachers[i.name])[0]
        log(f"DAgger: {len(data)} decisions after one round with the policy")
        imitate(il, data, epochs=args.il_epochs - args.il_epochs // 2, seed=args.seed + 1, log=log)
        il_secs = time.perf_counter() - t0
        log(f"imitation done in {il_secs:.0f}s, validation {evaluate(il):.4f} (greedy / best rule)")

        # 3. PPO fine-tuning from imitation, and PPO from scratch
        t0 = time.perf_counter()
        il_ppo = SetScorer(N_FEATURES)
        il_ppo.load_state_dict(il.state_dict())
        hist_ft = ppo(il_ppo, ppo_rollout, train, iters=args.ppo_iters, group=args.group, seed=args.seed, log=log,
                      evaluate=lambda: evaluate(il_ppo))
        ft_secs = time.perf_counter() - t0
        t0 = time.perf_counter()
        torch.manual_seed(args.seed)
        scratch = SetScorer(N_FEATURES)
        hist_sc = ppo(scratch, ppo_rollout, train, iters=args.ppo_iters, group=args.group, seed=args.seed, log=log,
                      evaluate=lambda: evaluate(scratch))
        sc_secs = time.perf_counter() - t0
        log(f"PPO: fine-tune {ft_secs:.0f}s, from scratch {sc_secs:.0f}s")
        for name, net in (("il", il), ("il_ppo", il_ppo), ("ppo_scratch", scratch)):
            torch.save(net.state_dict(), OUT / f"policy_{name}.pt")
        json.dump({"il_ppo": hist_ft, "ppo_scratch": hist_sc}, open(OUT / "ppo_history.json", "w"), indent=1)

        json.dump({"il_secs": il_secs, "ft_secs": ft_secs, "sc_secs": sc_secs}, open(OUT / "train_info.json", "w"))

    # 4. test
    ref = pd.read_csv(BENCH / "test_reference.csv").set_index("name")
    same = all(torch.equal(il.state_dict()[k], il_ppo.state_dict()[k]) for k in il.state_dict())
    policies = {"IL": il, "PPO only": scratch} if same else {"IL": il, "IL+PPO": il_ppo, "PPO only": scratch}
    if same:
        log("IL+PPO kept the imitation weights (no PPO checkpoint beat it on validation), so it is not listed")
    rows, jobs = [], []
    for inst in test_set():
        best = load_schedule(inst, BENCH / "test")
        best_m = {(a.job, a.op_index): a.machine for a in best.assignments}
        r = ref.loc[inst.name]
        _, rule_s = best_rule(inst)
        rule_m = {(a.job, a.op_index): a.machine for a in rule_s.assignments}
        base = {"name": inst.name, "operations": inst.n_ops, "best_known": r.best_known}
        eft = rollout(inst, None, "eft", lot_rule)[1]
        eft.validate(inst)
        rows.append({**base, "method": f"rule {lot_rule} + earliest finish", "makespan": eft.makespan})
        rows.append({**base, "method": "best of all 20 rules", "makespan": r.best_rule_makespan})
        rows.append({**base, "method": "HiGHS full MILP (start: best rule)", "makespan": r.highs_makespan,
                     "vars": r.highs_vars})
        rows.append({**base, "method": "CP-SAT full", "makespan": r.cpsat_makespan})
        for pname, net in policies.items():
            with torch.no_grad():
                steps, sched, cands = rollout(inst, net, "greedy", lot_rule, topk=3)
            sched.validate(inst)
            decided = list(cands)
            rec = {k: sum(best_m[key] in cands[key][:k] for key in decided) / max(len(decided), 1) for k in (1, 2, 3)}
            rows.append({**base, "method": f"{pname} greedy", "makespan": sched.makespan,
                         "top1_hit": rec[1], "top2_hit": rec[2], "top3_hit": rec[3]})
            for k in (1, 2):
                # (a) the method as stated: top-K machines only, start from the policy's own schedule
                ck = {key: v[:k] for key, v in cands.items()}
                jobs.append((inst, sched, ck, k, args.time_limit))
                rows.append({**base, "method": f"{pname} Top-{k} + HiGHS (start: policy)", "_job": len(jobs) - 1})
                # (b) same start as the full MILP: add the best rule's machine to every list
                cr = {key: list(dict.fromkeys(v[:k] + [rule_m[key]])) for key, v in cands.items()}
                start = rule_s if rule_s.makespan <= sched.makespan else sched
                if start is sched:
                    cr = ck
                jobs.append((inst, start, cr, k, args.time_limit))
                rows.append({**base, "method": f"{pname} Top-{k} + rule machine + HiGHS (start: best)",
                             "_job": len(jobs) - 1})
    with Pool(args.workers) as pool:
        solved = pool.map(topk_solve, jobs, chunksize=1)
    for row in rows:
        if "_job" in row:
            name, k, ms, status, nvars, secs = solved[row.pop("_job")]
            assert name == row["name"]
            row.update({"makespan": ms, "status": status, "vars": nvars, "seconds": round(secs, 1)})
    df = pd.DataFrame(rows)
    df["gap_to_best_known_pct"] = 100 * (df.makespan / df.best_known - 1)
    df.to_csv(OUT / "results_test.csv", index=False)

    order = list(dict.fromkeys(df.method))
    table = (
        df.pivot_table(index="method", columns="operations", values="gap_to_best_known_pct", aggfunc="mean")
        .reindex(order)
        .round(2)
    )
    table.columns = [f"{c} ops" for c in table.columns]
    table["mean"] = df.groupby("method").gap_to_best_known_pct.mean().reindex(order).round(2)
    hits = df.dropna(subset=["top1_hit"]).groupby("method")[["top1_hit", "top2_hit", "top3_hit"]].mean().round(3)
    sizes = (
        df.dropna(subset=["vars"]).pivot_table(index="method", columns="operations", values="vars", aggfunc="mean")
        .round(0)
    )
    sizes.columns = [f"{c} ops" for c in sizes.columns]
    md = [
        "# Experiment 03 results (toy fab with machine speeds, test seeds 0-2)",
        "",
        f"Lot rule: {lot_rule}. Gap = makespan / best known - 1, in %. HiGHS runs get "
        f"{args.time_limit:.0f} s and 1 thread. Imitation {il_secs:.0f} s, PPO {ft_secs:.0f} s on 1 CPU thread. "
        + ("PPO fine-tuning did not beat the imitation policy on validation, so IL+PPO = IL." if same else ""),
        "",
        "## Gap to the best known schedule (%)",
        "",
        to_markdown(table),
        "",
        "## Share of decisions where the best known machine is in the policy's top K",
        "",
        to_markdown(hits),
        "",
        "## MILP size (variables)",
        "",
        to_markdown(sizes),
        "",
    ]
    (OUT / "results_test.md").write_text("\n".join(md))
    (OUT / "train_log.txt").write_text("\n".join(log_lines) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
