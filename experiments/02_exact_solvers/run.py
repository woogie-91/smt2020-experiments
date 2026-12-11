"""Experiment 02: exact solvers vs dispatching rules.

For each toy fab instance:
  1. run every dispatching rule from experiment 01 and keep the best as the
     warm start (and big-M) for the exact solvers,
  2. solve the same MILP with HiGHS and with OR-Tools (SCIP backend),
  3. solve the CP-SAT scheduling model of OR-Tools,
  4. compare each rule with the best solution found and the best proven bound.

Every schedule passes Schedule.validate() before it is recorded. The best
schedule per instance is saved to results/02_exact_solvers/solutions/ as
teacher data for experiment 03.

    python experiments/02_exact_solvers/run.py --products 2 --time-limit 30
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from fabsched import RULES, dispatch
from fabsched.cpsat import solve_cpsat
from fabsched.milp import build_model, solve_highs, solve_ortools_mip
from fabsched.report import to_markdown
from fabsched.toyfab import BENCHMARK_SIZES, make_toyfab

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "results" / "02_exact_solvers"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--products", type=int, default=2)
    ap.add_argument("--sizes", type=int, default=3, help="how many of the benchmark sizes to use, smallest first")
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--time-limit", type=float, default=30.0, help="seconds per solver per instance")
    ap.add_argument("--threads", type=int, default=1)
    args = ap.parse_args()

    tag = f"toyfab_p{args.products}"
    (OUT / "solutions").mkdir(parents=True, exist_ok=True)
    solver_rows, rule_rows = [], []
    for lots, steps in BENCHMARK_SIZES[: args.sizes]:
        for seed in range(args.seeds):
            inst = make_toyfab(n_lots=lots, n_products=args.products, n_toolgroups=10, route_len=steps, seed=seed)
            rules = {r: dispatch(inst, r) for r in RULES if r != "RANDOM"}
            best_rule = min(rules, key=lambda r: rules[r].makespan)
            warm = rules[best_rule]
            print(f"{inst.name}: {inst.n_ops} ops, best rule {best_rule} = {warm.makespan:.1f}", flush=True)

            md = build_model(inst, warm)
            runs = [
                lambda: solve_highs(inst, md, args.time_limit, args.threads),
                lambda: solve_ortools_mip(inst, md, args.time_limit, args.threads, "SCIP"),
                lambda: solve_cpsat(inst, warm, args.time_limit, args.threads),
            ]
            results = []
            for run in runs:
                res = run()
                res.schedule.validate(inst)
                results.append(res)
                print(
                    f"  {res.solver:16s} {res.status:10s} makespan {res.makespan:9.1f} "
                    f"bound {res.bound:9.1f} gap {res.gap_pct:6.2f}% {res.seconds:6.1f}s",
                    flush=True,
                )
                solver_rows.append(
                    {
                        **inst.summary(),
                        "solver": res.solver,
                        "status": res.status,
                        "makespan": round(res.makespan, 1),
                        "bound": round(res.bound, 1),
                        "gap_pct": round(res.gap_pct, 2),
                        "improvement_vs_best_rule_pct": round(100 * (warm.makespan - res.makespan) / warm.makespan, 2),
                        "seconds": round(res.seconds, 2),
                        "vars": res.n_vars,
                        "constraints": res.n_rows,
                    }
                )

            best = min(results, key=lambda r: r.makespan)
            best_ms = best.makespan
            best_bound = max(r.bound for r in results)
            best.schedule.method = f"best_known:{best.solver}"
            inst.to_json(OUT / "solutions" / f"{inst.name}.instance.json")
            pd.DataFrame([a.__dict__ for a in best.schedule.assignments]).to_csv(
                OUT / "solutions" / f"{inst.name}.schedule.csv", index=False
            )
            for r, s in rules.items():
                rule_rows.append(
                    {
                        "name": inst.name,
                        "operations": inst.n_ops,
                        "rule": r,
                        "makespan": s.makespan,
                        "gap_to_best_known_pct": 100 * (s.makespan - best_ms) / best_ms,
                        "gap_to_bound_pct": 100 * (s.makespan - best_bound) / best_bound,
                        "proven_optimal": best_ms <= best_bound + 1e-6,
                    }
                )

    solvers = pd.DataFrame(solver_rows)
    rules_df = pd.DataFrame(rule_rows)
    solvers.to_csv(OUT / f"solvers_{tag}.csv", index=False)
    rules_df.to_csv(OUT / f"rules_vs_best_{tag}.csv", index=False)

    by_solver = (
        solvers.assign(optimal=solvers["status"].eq("optimal"))
        .groupby(["operations", "solver"])
        .agg(
            instances=("name", "count"),
            proven_optimal=("optimal", "sum"),
            mean_gap_pct=("gap_pct", "mean"),
            mean_improvement_vs_best_rule_pct=("improvement_vs_best_rule_pct", "mean"),
            mean_seconds=("seconds", "mean"),
        )
        .round(2)
        .reset_index()
        .set_index("operations")
    )
    by_rule = (
        rules_df.groupby("rule")
        .agg(
            mean_gap_to_best_known_pct=("gap_to_best_known_pct", "mean"),
            max_gap_to_best_known_pct=("gap_to_best_known_pct", "max"),
        )
        .round(2)
        .sort_values("mean_gap_to_best_known_pct")
    )
    n_opt = rules_df.drop_duplicates("name")["proven_optimal"].sum()
    md_lines = [
        f"# Experiment 02 results ({tag})",
        "",
        f"Time limit {args.time_limit:.0f} s per solver per instance, {args.threads} thread(s). "
        f"Warm start and big-M come from the best dispatching rule. "
        f"{n_opt} of {rules_df['name'].nunique()} instances were solved to proven optimality by at least one solver.",
        "",
        "## Solvers",
        "",
        "gap_pct = (makespan - proven bound) / makespan. improvement = how much shorter than the best rule.",
        "",
        to_markdown(by_solver),
        "",
        "## Dispatching rules vs the best known schedule",
        "",
        to_markdown(by_rule),
        "",
    ]
    (OUT / f"results_{tag}.md").write_text("\n".join(md_lines))
    print("\n".join(md_lines))


if __name__ == "__main__":
    main()
