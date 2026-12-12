"""실험 03~05에서 학습한 디스패칭 정책을 더 큰 별도 세트로 확인합니다.
시험 세트가 인스턴스 9개뿐이라 그 결과만으로는 우연일 수 있기 때문입니다.

별도 세트: 공정 48개·120개는 seed 300~329, 공정 400개는 seed 300~309 (총 70개).
학습에도 모델 선택에도 쓰지 않은 인스턴스입니다. 여기서는 최적해 솔버를 돌리지 않으므로,
기준은 인스턴스마다 (사후에 고른) 20개 규칙기반 스케줄 중 최선입니다:
    비율 = makespan / 가장 좋은 규칙의 makespan

    python experiments/heldout_eval.py
"""

from __future__ import annotations

import statistics
import sys
from pathlib import Path

import pandas as pd
import torch

HERE = Path(__file__).parent
# 실험 폴더의 모듈(topk, rulesel, gnn)을 import하기 위해 경로 추가
for d in ("03_ppo_topk", "04_rule_selection_rl", "05_gnn_dispatching"):
    sys.path.insert(0, str(HERE / d))

import gnn  # noqa: E402
import rulesel  # noqa: E402
import topk  # noqa: E402

from fabsched.bench import ROOT, best_rule, make  # noqa: E402
from fabsched.learn.nets import SetScorer  # noqa: E402
from fabsched.report import to_markdown  # noqa: E402
from fabsched.toyfab import BENCHMARK_SIZES  # noqa: E402

OUT = ROOT / "results" / "heldout"
LOT_RULE = "MWKR-PT"  # 실험 03에서 학습 세트로 고른 lot 규칙


def load(net, path):
    """저장된 가중치를 신경망에 읽어 넣고 그 신경망을 돌려줌."""
    net.load_state_dict(torch.load(path))
    return net


def main() -> None:
    torch.set_num_threads(1)
    OUT.mkdir(parents=True, exist_ok=True)
    res = ROOT / "results"
    # 각 실험이 저장한 정책들
    m03_il = load(SetScorer(topk.N_FEATURES), res / "03_ppo_topk" / "policy_il.pt")
    m03_ppo = load(SetScorer(topk.N_FEATURES), res / "03_ppo_topk" / "policy_ppo_scratch.pt")
    m04 = load(SetScorer(rulesel.N_FEATURES), res / "04_rule_selection_rl" / "policy.pt")
    m05_il = load(gnn.GNNPolicy(), res / "05_gnn_dispatching" / "policy_il.pt")
    m05_ppo = load(gnn.GNNPolicy(), res / "05_gnn_dispatching" / "policy_il_ppo.pt")

    # 별도 세트 70개
    insts = [make(*BENCHMARK_SIZES[k], s) for k in (0, 1) for s in range(300, 330)]
    insts += [make(*BENCHMARK_SIZES[2], s) for s in range(300, 310)]
    rows = []
    with torch.no_grad():
        for inst in insts:
            ref = best_rule(inst)[1].makespan  # 기준: 사후 최선 규칙
            # 같은 빌더 안의 고정 규칙 10개 (실험 04의 행동 후보들)
            runs = {f"fixed {r}": rulesel.rollout(inst, None, r)[1]
                    for r in rulesel.RULE_NAMES}
            runs["03 machine policy, imitation"] = topk.rollout(inst, m03_il, "greedy", LOT_RULE)[1]
            runs["03 machine policy, PPO only"] = topk.rollout(inst, m03_ppo, "greedy", LOT_RULE)[1]
            runs["04 RL rule selection"] = rulesel.rollout(inst, m04, "greedy")[1]
            g = gnn.Graph(inst)
            runs["05 GNN, imitation"] = gnn.rollout(inst, m05_il, "greedy", graph=g)[1]
            runs["05 GNN, imitation + PPO"] = gnn.rollout(inst, m05_ppo, "greedy", graph=g)[1]
            for name, s in runs.items():
                s.validate(inst)
                rows.append({"name": inst.name, "operations": inst.n_ops, "method": name,
                             "ratio_to_best_rule": s.makespan / ref})
            print(inst.name, flush=True)
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "heldout.csv", index=False)
    df["gap_pct"] = 100 * (df.ratio_to_best_rule - 1)
    table = df.pivot_table(index="method", columns="operations", values="gap_pct", aggfunc="mean").round(2)
    table.columns = [f"{c} ops" for c in table.columns]
    table["mean"] = df.groupby("method").gap_pct.mean().round(2)
    # 같은 빌더의 고정 규칙 10개 모두보다 나쁘지 않은 인스턴스 비율
    fixed = df[df.method.str.startswith("fixed ")].groupby("name").ratio_to_best_rule.min()
    df["beats_all_fixed"] = df.ratio_to_best_rule <= df.name.map(fixed) + 1e-9
    table["share_at_least_best_fixed"] = df.groupby("method").beats_all_fixed.mean().round(2)
    table = table.sort_values("mean")
    md = [
        "# Held-out check of the learned dispatching policies (experiments 03-05)",
        "",
        f"{len(insts)} instances (seeds 300-329 at 48 and 120 operations, 300-309 at 400). "
        "Gap = makespan / best of all 20 rules on the same instance - 1, in %. "
        "share_at_least_best_fixed = share of instances where the method is no worse than the best of the "
        "10 fixed rules in the same step-by-step builder.",
        "",
        to_markdown(table),
        "",
    ]
    (OUT / "results_heldout.md").write_text("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    main()
