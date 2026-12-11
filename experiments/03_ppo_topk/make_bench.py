"""Build the benchmark for experiments 03-06 (toy fab with machine speeds).

train: seeds 100-139, 48 and 120 operations. CP-SAT (warm-started from the
       best rule) gives the teacher schedule for imitation learning.
test:  seeds 0-2, 48 / 120 / 400 operations. Reference values with the same
       settings as experiment 02 (HiGHS full MILP and CP-SAT, 30 s, 1 thread),
       then a longer CP-SAT run for the best known schedule.

    python experiments/03_ppo_topk/make_bench.py --workers 4
"""

from __future__ import annotations

import argparse
from multiprocessing import Pool

import pandas as pd

from fabsched import makespan_lower_bound
from fabsched.bench import BENCH, best_rule, save_solution, test_set, train_set
from fabsched.cpsat import solve_cpsat
from fabsched.milp import build_model, solve_highs


def teacher(args):
    inst, limit = args
    rule, warm = best_rule(inst)
    res = solve_cpsat(inst, warm, limit, 1)
    res.schedule.validate(inst)
    save_solution(inst, res.schedule, BENCH / "train")
    return {"name": inst.name, "operations": inst.n_ops, "best_rule": rule, "rule_makespan": warm.makespan,
            "teacher_makespan": res.makespan, "teacher_status": res.status, "bound": res.bound}


def reference(args):
    inst, limit, long_limit = args
    rule, warm = best_rule(inst)
    row = {**inst.summary(), "lower_bound": makespan_lower_bound(inst), "best_rule": rule,
           "best_rule_makespan": warm.makespan}
    md = build_model(inst, warm)
    h = solve_highs(inst, md, limit, 1)
    c = solve_cpsat(inst, warm, limit, 1)
    start = min((h.schedule, c.schedule, warm), key=lambda s: s.makespan)
    long = solve_cpsat(inst, start, long_limit, 1)
    for tag, r in (("highs", h), ("cpsat", c), ("cpsat_long", long)):
        r.schedule.validate(inst)
        row.update({f"{tag}_makespan": r.makespan, f"{tag}_bound": r.bound, f"{tag}_status": r.status,
                    f"{tag}_seconds": round(r.seconds, 2)})
    best = min((h, c, long), key=lambda r: r.makespan)
    row["best_known"] = best.makespan
    row["best_bound"] = max(h.bound, c.bound, long.bound)
    row["highs_vars"], row["highs_rows"] = h.n_vars, h.n_rows
    save_solution(inst, best.schedule, BENCH / "test")
    return row


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--teacher-limit", type=float, default=15.0)
    ap.add_argument("--time-limit", type=float, default=30.0)
    ap.add_argument("--long-limit", type=float, default=120.0)
    ap.add_argument("--only", choices=["train", "test", "both"], default="both")
    args = ap.parse_args()
    BENCH.mkdir(parents=True, exist_ok=True)
    with Pool(args.workers) as pool:
        if args.only in ("train", "both"):
            rows = pool.map(teacher, [(i, args.teacher_limit) for i in train_set()], chunksize=1)
            df = pd.DataFrame(rows)
            df.to_csv(BENCH / "train_teachers.csv", index=False)
            gain = 100 * (1 - df.teacher_makespan / df.rule_makespan)
            print(f"train: {len(df)} teachers, mean gain over best rule {gain.mean():.2f}%, "
                  f"{(df.teacher_status == 'optimal').sum()} proven optimal", flush=True)
        if args.only in ("test", "both"):
            rows = pool.map(reference, [(i, args.time_limit, args.long_limit) for i in test_set()], chunksize=1)
            df = pd.DataFrame(rows)
            df.to_csv(BENCH / "test_reference.csv", index=False)
            print(df[["name", "operations", "best_rule", "best_rule_makespan", "highs_makespan", "cpsat_makespan",
                      "best_known", "best_bound"]].to_string(), flush=True)


if __name__ == "__main__":
    main()
