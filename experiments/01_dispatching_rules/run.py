"""Experiment 01: dispatching-rule baselines for makespan.

Runs every rule on a set of instances, checks each schedule for
feasibility, and writes results/01_dispatching_rules/{results.csv,results.md}.

Toy fab (runs without any download):
    python experiments/01_dispatching_rules/tune.py --products 2
    python experiments/01_dispatching_rules/run.py --source toyfab --products 2

SMT2020 (after scripts/convert_smt2020.py):
    python experiments/01_dispatching_rules/run.py --source smt2020 \
        --processed data/processed/hvlm --lots "Route_Product_3=50,Route_Product_4=50" \
        --n-steps 20 40 80 --tag lots50

    Batch steps run as batches and sampled (metrology) steps are drawn per lot,
    one instance per --sampling-seeds value (default 0 1 2).
    --no-batching / --no-sampling switch either off for comparison.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import pandas as pd

from fabsched import COMPOSITE_RULES, SINGLE_RULES, dispatch, makespan_lower_bound, weighted_rule
from fabsched.dispatch import BATCH_POLICIES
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


def smt2020_instances(
    processed: str,
    lots: str,
    n_steps: list[int],
    first_step: int,
    batching: bool = True,
    sampling_seeds: list[int | None] = (0,),
    releases: bool = True,
    horizon_days: float | None = None,
    cascading: bool = True,
    downtime: bool = True,
) -> list[Instance]:
    from fabsched.smt2020 import build_instance, load_downtime, load_processed, load_releases

    routes, toolgroups = load_processed(processed)
    plan = load_releases(processed) if releases else None
    if releases and plan is None:
        raise FileNotFoundError(f"{processed}/releases.csv missing: rerun scripts/convert_smt2020.py, or pass --no-release")
    down = load_downtime(processed) if downtime else None
    if downtime and down is None:
        raise FileNotFoundError(f"{processed}/downtime.csv missing: rerun scripts/convert_smt2020.py, or pass --no-downtime")
    if horizon_days is not None:
        mix, products = None, (lots.split(",") if lots else None)
    else:
        mix, products = {k: int(v) for k, v in (item.split("=") for item in lots.split(","))}, None
    return [
        build_instance(
            routes, toolgroups, mix, first_step, n, batching=batching, sampling_seed=s, releases=plan,
            horizon_min=None if horizon_days is None else horizon_days * 1440, products=products,
            cascading=cascading, downtime=down, downtime_seed=s or 0,
        )
        for n in n_steps
        for s in sampling_seeds
    ]


def due_stats(inst: Instance, sched) -> dict:
    """On-time completion, tardiness and cycle time (lots with a due date)."""
    done: dict[int, float] = {}
    for a in sched.assignments:
        done[a.job] = max(done.get(a.job, 0.0), a.end)
    lots = [j for j in inst.jobs if j.due is not None and j.ops]
    if not lots:
        return {}
    late = [max(0.0, done[j.id] - j.due) for j in lots]
    on_time = sum(x <= 1e-6 for x in late)
    hot = [j for j in lots if j.priority > min(k.priority for k in lots)]
    hot_on_time = sum(done[j.id] <= j.due + 1e-6 for j in hot)
    return {
        "due_lots": len(lots),
        "on_time": on_time,
        "on_time_pct": round(100 * on_time / len(lots), 2),
        "hot_on_time_pct": round(100 * hot_on_time / len(hot), 2) if hot else None,
        "mean_tardiness": round(sum(late) / len(lots), 1),
        "max_tardiness": round(max(late), 1),
        "mean_cycle_time": round(sum(done[j.id] - j.release for j in lots) / len(lots), 1),
    }


def downtime_stats(inst: Instance, sched) -> dict:
    """PM/breakdown periods started before the end, and the share of machine
    time (all machines, 0 to makespan) they took."""
    if not inst.downtime:
        return {}
    n_machines = sum(len(ms) for ms in inst.machines.values())
    end = sched.makespan
    down = sum(min(e, end) - s for _, s, e, _ in sched.downtime)
    return {"down_events": len(sched.downtime), "down_pct": round(100 * down / (n_machines * end), 2) if end else 0.0}


def batch_stats(inst: Instance, sched) -> dict:
    """Number of batches, mean lots per batch and batches below batch_min."""
    ops = {(j.id, op.index): op for j in inst.jobs for op in j.ops}
    size: dict[int, int] = {}
    bmin: dict[int, int] = {}
    for a in sched.assignments:
        if a.batch >= 0:
            size[a.batch] = size.get(a.batch, 0) + 1
            bmin[a.batch] = ops[(a.job, a.op_index)].batch_min
    n = len(size)
    return {
        "batches": n,
        "mean_batch_size": round(sum(size.values()) / n, 2) if n else 0.0,
        "batches_below_min": sum(size[b] < bmin[b] for b in size),
    }


def objective_summary(df: pd.DataFrame) -> str:
    """Rank rules by the objective: most lots on time first, then shortest
    makespan. Per instance, a rule wins if no other rule has more lots on
    time, or as many on time and a shorter makespan."""
    per = df.groupby(["name", "rule"], as_index=False)[
        ["on_time", "on_time_pct", "hot_on_time_pct", "mean_tardiness", "mean_cycle_time", "makespan"]
    ].mean()
    det = per[per["rule"] != "RANDOM"].copy()
    best_on_time = det.groupby("name")["on_time"].transform("max")
    top = det[det["on_time"] == best_on_time]
    winners = top[top["makespan"] == top.groupby("name")["makespan"].transform("min")]
    table = (
        per.groupby("rule")
        .agg(
            on_time_pct=("on_time_pct", "mean"),
            hot_on_time_pct=("hot_on_time_pct", "mean"),
            mean_tardiness=("mean_tardiness", "mean"),
            mean_cycle_time=("mean_cycle_time", "mean"),
            makespan=("makespan", "mean"),
        )
        .round(1)
    )
    table["wins"] = winners.groupby("rule").size().reindex(table.index).fillna(0).astype(int)
    table = table.sort_values(["on_time_pct", "makespan"], ascending=[False, True])
    return "\n".join(
        [
            "## Objective: lots on time first, then makespan",
            "",
            to_markdown(table),
            "",
            "wins: instances where the rule is best on (lots on time, then makespan), ties counted for every rule tied; "
            "RANDOM excluded. Times in minutes. hot = lots with a priority above regular.",
        ]
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", choices=["toyfab", "smt2020"], default="toyfab")
    ap.add_argument("--processed", help="data/processed/<dataset> folder (smt2020 only)")
    ap.add_argument(
        "--lots",
        default="",
        help='lot mix, e.g. "Route_Product_3=5,Route_Product_4=5"; with --horizon-days, an optional product list',
    )
    ap.add_argument(
        "--horizon-days",
        type=float,
        help="smt2020: instead of --lots counts, every lot of every lot type (regular, hot, super hot) "
        "released in this many days, i.e. the release target",
    )
    ap.add_argument(
        "--n-steps",
        type=lambda s: None if s == "all" else int(s),
        nargs="+",
        default=[20],
        help='route steps per lot (from --first-step); "all" for the whole route',
    )
    ap.add_argument("--first-step", type=int, default=0)
    ap.add_argument("--random-seeds", type=int, default=5)
    ap.add_argument("--products", type=int, default=2, help="products in the toy fab")
    ap.add_argument(
        "--no-batching",
        action="store_true",
        help="smt2020: run batch steps one lot at a time (old behaviour, for comparison)",
    )
    ap.add_argument(
        "--sampling-seeds",
        type=int,
        nargs="+",
        default=[0, 1, 2],
        help="smt2020: one instance per seed for the sampled (metrology) steps",
    )
    ap.add_argument(
        "--no-sampling",
        action="store_true",
        help="smt2020: every lot runs every sampled step (old behaviour, for comparison)",
    )
    ap.add_argument(
        "--no-release",
        action="store_true",
        help="smt2020: release every lot at time 0 instead of on the Lotrelease plan",
    )
    ap.add_argument(
        "--batch-policy",
        choices=BATCH_POLICIES,
        default="rate",
        help="rate: wait for known arrivals when it raises lots per minute; min: start at batch_min",
    )
    ap.add_argument(
        "--no-cascading",
        action="store_true",
        help="smt2020: cascading tools hold the machine for the whole processing time (old behaviour)",
    )
    ap.add_argument(
        "--no-downtime",
        action="store_true",
        help="smt2020: no PM or breakdowns (old behaviour); otherwise the downtime seed is the sampling seed",
    )
    ap.add_argument(
        "--no-priority",
        action="store_true",
        help="smt2020: ignore lot priority (by default higher-priority lots go first, then the rule)",
    )
    ap.add_argument("--tag", default="", help="suffix for the result file names, e.g. lots50")
    args = ap.parse_args()
    priority_first = args.source == "smt2020" and not args.no_priority

    if args.source == "toyfab":
        instances = toyfab_benchmark(range(3), n_products=args.products)
    else:
        if not args.processed or not (args.lots or args.horizon_days):
            ap.error("--processed and --lots (or --horizon-days) are required for --source smt2020")
        instances = smt2020_instances(
            args.processed,
            args.lots,
            args.n_steps,
            args.first_step,
            batching=not args.no_batching,
            sampling_seeds=[None] if args.no_sampling else args.sampling_seeds,
            releases=not args.no_release,
            horizon_days=args.horizon_days,
            cascading=not args.no_cascading,
            downtime=not args.no_downtime,
        )

    rows = []
    for inst in instances:
        lb = makespan_lower_bound(inst)
        for rule, rtype, key in rule_set(args.products):
            seeds = range(args.random_seeds) if rule == "RANDOM" else [0]
            for seed in seeds:
                t0 = time.perf_counter()
                sched = dispatch(
                    inst, rule, seed=seed, key=key, batch_policy=args.batch_policy, priority_first=priority_first
                )
                secs = time.perf_counter() - t0
                sched.validate(inst)  # raises if infeasible
                rows.append(
                    {
                        **inst.summary(),
                        **batch_stats(inst, sched),
                        **due_stats(inst, sched),
                        **downtime_stats(inst, sched),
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
    if args.source == "smt2020" and args.no_batching:
        tag += "_nobatch"
    if args.source == "smt2020" and args.no_sampling:
        tag += "_nosample"
    if args.source == "smt2020" and args.no_release:
        tag += "_t0"
    if args.batch_policy != "rate":
        tag += f"_{args.batch_policy}"
    if args.source == "smt2020" and args.no_priority:
        tag += "_noprio"
    if args.source == "smt2020" and args.no_cascading:
        tag += "_nocascade"
    if args.source == "smt2020" and args.no_downtime:
        tag += "_nodown"
    if args.tag:
        tag += f"_{args.tag}"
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
    ]
    if "on_time_pct" in df.columns:
        md += [objective_summary(df), ""]
    md += [
        "## Makespan",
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
