"""Experiment 01: dispatching-rule baselines for makespan.

Runs every rule on a set of instances, checks each schedule for
feasibility, and writes results/01_dispatching_rules/{results.csv,results.md}.

Toy fab (runs without any download):
    python experiments/01_dispatching_rules/tune.py --products 2
    python experiments/01_dispatching_rules/run.py --source toyfab --products 2

SMT2020 (after scripts/convert_smt2020.py):
    python experiments/01_dispatching_rules/run.py --source smt2020 \
        --processed data/processed/hvlm --lots "Product_3=5,Product_4=5" \
        --n-steps 20 40 80
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import pandas as pd

from fabsched import COMPOSITE_RULES, SINGLE_RULES, dispatch, makespan_lower_bound, weighted_rule
from fabsched.instance import Instance
from fabsched.report import to_markdown
from fabsched.toyfab import toyfab_benchmark

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "results" / "01_dispatching_rules"


def rule_set(products: int) -> list[tuple[str, str, object]]:
    """(name, type, key) for every rule; key None means look up by name."""
    rules = [(r, "single", None) for r in SINGLE_RULES]
    rules += [(r, "composite", None) for r in COMPOSITE_RULES]
    tuned = OUT / f"tuned_weights_p{products}.json"
    if tuned.exists():
        w = json.loads(tuned.read_text())
        key = weighted_rule(w["w_pt"], w["w_wkr"], w["w_winq"], w["w_npt"])
        rules.append(("WEIGHTED", "composite (tuned)", key))
    else:
        print(f"note: run tune.py --products {products} first to include the tuned WEIGHTED rule")
    return rules


def smt2020_instances(processed: str, lots: str, n_steps: list[int], first_step: int) -> list[Instance]:
    from fabsched.smt2020 import build_instance, load_processed

    routes, toolgroups = load_processed(processed)
    mix = {k: int(v) for k, v in (item.split("=") for item in lots.split(","))}
    return [build_instance(routes, toolgroups, mix, first_step, n) for n in n_steps]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", choices=["toyfab", "smt2020"], default="toyfab")
    ap.add_argument("--processed", help="data/processed/<dataset> folder (smt2020 only)")
    ap.add_argument("--lots", default="", help='lot mix, e.g. "Product_3=5,Product_4=5"')
    ap.add_argument("--n-steps", type=int, nargs="+", default=[20])
    ap.add_argument("--first-step", type=int, default=0)
    ap.add_argument("--random-seeds", type=int, default=5)
    ap.add_argument("--products", type=int, default=2, help="products in the toy fab")
    args = ap.parse_args()

    if args.source == "toyfab":
        instances = toyfab_benchmark(range(3), n_products=args.products)
    else:
        if not args.processed or not args.lots:
            ap.error("--processed and --lots are required for --source smt2020")
        instances = smt2020_instances(args.processed, args.lots, args.n_steps, args.first_step)

    rows = []
    for inst in instances:
        lb = makespan_lower_bound(inst)
        for rule, rtype, key in rule_set(args.products):
            seeds = range(args.random_seeds) if rule == "RANDOM" else [0]
            for seed in seeds:
                t0 = time.perf_counter()
                sched = dispatch(inst, rule, seed=seed, key=key)
                secs = time.perf_counter() - t0
                sched.validate(inst)  # raises if infeasible
                rows.append(
                    {
                        **inst.summary(),
                        "rule": rule,
                        "type": rtype,
                        "seed": seed,
                        "makespan": round(sched.makespan, 1),
                        "lower_bound": round(lb, 1),
                        "gap_to_lb_pct": round(100 * (sched.makespan - lb) / lb, 2) if lb else 0.0,
                        "seconds": round(secs, 4),
                    }
                )

    df = pd.DataFrame(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    tag = f"toyfab_p{args.products}" if args.source == "toyfab" else "smt2020"
    df.to_csv(OUT / f"results_{tag}.csv", index=False)

    # Per instance: improvement over FIFO (RANDOM averaged over seeds first).
    per = df.groupby(["name", "rule", "type"], as_index=False)["makespan"].mean()
    fifo = per[per["rule"] == "FIFO"].set_index("name")["makespan"]
    per["vs_fifo_pct"] = 100 * (fifo.reindex(per["name"]).values - per["makespan"]) / fifo.reindex(per["name"]).values
    gaps = df.groupby(["name", "rule"], as_index=False)["gap_to_lb_pct"].mean()
    per = per.merge(gaps, on=["name", "rule"])

    summary = (
        per.groupby(["rule", "type"])
        .agg(
            mean_gap_pct=("gap_to_lb_pct", "mean"),
            max_gap_pct=("gap_to_lb_pct", "max"),
            mean_vs_fifo_pct=("vs_fifo_pct", "mean"),
        )
        .round(2)
        .reset_index()
        .sort_values("mean_gap_pct")
        .set_index("rule")
    )
    det = per[per["rule"] != "RANDOM"]
    wins = det.loc[det.groupby("name")["makespan"].transform("min") == det["makespan"]].groupby("rule").size()
    summary["best_on_instances"] = wins.reindex(summary.index).fillna(0).astype(int)

    # Best single rule vs best composite rule, chosen per instance (an oracle pick).
    best = det.groupby(["name", det["type"].str.startswith("composite")])["makespan"].min().unstack()
    oracle_gain = (100 * (best[False] - best[True]) / best[False]).round(2)
    head_to_head = (
        f"Per instance, the best composite rule beats the best single rule on "
        f"{int((oracle_gain > 0).sum())} of {len(oracle_gain)} instances, ties on {int((oracle_gain == 0).sum())}; "
        f"mean makespan change {-oracle_gain.mean():+.2f}% (negative = composite shorter)."
    )

    md = [
        f"# Experiment 01 results ({tag})",
        "",
        f"{len(instances)} instances, {df['operations'].min()} to {df['operations'].max()} operations each. "
        "Gap is measured against a simple lower bound, so it overstates the true optimality gap.",
        "",
        to_markdown(summary),
        "",
        head_to_head,
        "",
        "mean_vs_fifo_pct > 0 means a shorter makespan than FIFO. best_on_instances counts ties for every rule tied; RANDOM is excluded.",
        "",
    ]
    (OUT / f"results_{tag}.md").write_text("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    main()
