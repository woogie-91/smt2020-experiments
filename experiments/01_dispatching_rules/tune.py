"""Tune the weights of the linear composite rule (fabsched.weighted_rule).

Grid search on toy fab instances with seeds 100-104 (never the seeds 0-2
used in the reported results), minimizing the mean gap to the lower bound.
Writes results/01_dispatching_rules/tuned_weights_p<products>.json, which run.py picks
up as the rule "WEIGHTED".

    python experiments/01_dispatching_rules/tune.py --products 2
"""

from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path

from fabsched import dispatch, makespan_lower_bound, weighted_rule
from fabsched.toyfab import toyfab_benchmark

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "results" / "01_dispatching_rules"
TRAIN_SEEDS = range(100, 105)
GRID = [0.0, 0.5, 1.0, 2.0]


def mean_gap(instances, weights) -> float:
    key = weighted_rule(*weights)
    gaps = []
    for inst in instances:
        lb = makespan_lower_bound(inst)
        ms = dispatch(inst, "WEIGHTED", key=key).makespan
        gaps.append(100 * (ms - lb) / lb)
    return sum(gaps) / len(gaps)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--products", type=int, default=2, help="products in the toy fab")
    args = ap.parse_args()
    train = toyfab_benchmark(TRAIN_SEEDS, n_products=args.products)
    names = ["w_pt", "w_wkr", "w_winq", "w_npt"]
    results = []
    for weights in itertools.product(GRID, repeat=len(names)):
        if not any(weights):
            continue
        results.append((mean_gap(train, weights), weights))
    results.sort()
    best_gap, best = results[0]
    print("top 5 on the training seeds:")
    for gap, w in results[:5]:
        print(f"  {dict(zip(names, w))}  mean gap {gap:.2f}%")
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"tuned_weights_p{args.products}.json"
    out = {
        **dict(zip(names, best)),
        "train_mean_gap_pct": round(best_gap, 2),
        "train_seeds": list(TRAIN_SEEDS),
        "grid": GRID,
        "products": args.products,
        "combinations_tried": len(results),
    }
    path.write_text(json.dumps(out, indent=2))
    print(f"saved {path}")


if __name__ == "__main__":
    main()
