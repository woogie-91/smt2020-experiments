"""선형 합성 규칙(fabsched.weighted_rule)의 가중치 튜닝.

합성 규칙의 점수 (낮을수록 먼저 처리):
    score = w_pt * PT/평균PT - w_wkr * WKR/평균작업량 + w_winq * WINQ/평균PT + w_npt * NPT/평균PT

가중치 4개를 각각 GRID 값 {0, 0.5, 1, 2} 중에서 고르는 격자 탐색입니다 (4^4 - 1 = 255개 조합,
모두 0인 조합은 제외). 목표는 하한 대비 평균 gap 최소화:
    gap = 100 x (makespan - 하한) / 하한

결과 보고에 쓰는 시드 0~2와 겹치지 않게 toy fab 시드 100~104로만 튜닝합니다.
결과는 results/01_dispatching_rules/tuned_weights_p<제품 수>.json에 저장되고,
run.py가 이것을 규칙 "WEIGHTED"로 읽어 씁니다.

    python experiments/01_dispatching_rules/tune.py --products 2
"""

from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path

from fabsched import dispatch, makespan_lower_bound, weighted_rule
from fabsched.toyfab import toyfab_benchmark

ROOT = Path(__file__).resolve().parents[2]  # 저장소 루트
OUT = ROOT / "results" / "01_dispatching_rules"
TRAIN_SEEDS = range(100, 105)  # 튜닝 전용 시드 (보고용 시드 0~2와 분리)
GRID = [0.0, 0.5, 1.0, 2.0]  # 가중치 하나가 가질 수 있는 값


def mean_gap(instances, weights) -> float:
    """주어진 가중치로 각 인스턴스를 시뮬레이션해 하한 대비 평균 gap(%)을 돌려줍니다."""
    key = weighted_rule(*weights)  # 가중치로 우선순위 키 함수를 만듦
    gaps = []
    for inst in instances:
        lb = makespan_lower_bound(inst)  # makespan 하한 = max(job 하한, group 하한)
        ms = dispatch(inst, "WEIGHTED", key=key).makespan
        gaps.append(100 * (ms - lb) / lb)
    return sum(gaps) / len(gaps)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--products", type=int, default=2, help="products in the toy fab")
    args = ap.parse_args()
    train = toyfab_benchmark(TRAIN_SEEDS, n_products=args.products)  # 튜닝용 인스턴스들
    names = ["w_pt", "w_wkr", "w_winq", "w_npt"]
    results = []
    for weights in itertools.product(GRID, repeat=len(names)):  # 4개 가중치의 모든 조합 (4^4 = 256개)
        if not any(weights):  # 모두 0이면 규칙이 아니므로 건너뜀
            continue
        results.append((mean_gap(train, weights), weights))
    results.sort()  # gap이 작은 순서로 정렬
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
