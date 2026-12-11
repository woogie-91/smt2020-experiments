"""실험 05: (lot, 설비) 쌍을 직접 고르는 GNN 정책.

학습 방법은 실험 03과 같습니다 (교사 스케줄 모방학습 + DAgger 1회, 그다음
makespan으로 PPO 미세조정). 다른 점은 정책이 설비뿐 아니라 lot도 직접 고른다는
것입니다. 모든 공정으로 만든 그래프를 보고 고르므로 디스패칭 규칙이 끼지 않습니다.
48개, 120개 공정 인스턴스로만 학습하고, 400개 공정 테스트 인스턴스로 더 큰 fab에도
통하는지 확인합니다.

전체 흐름:
    1. 학습 인스턴스와 교사 스케줄(사전 계산된 CP-SAT 해) 읽기
    2. 모방학습 (교사를 따라가며 모은 결정) -> DAgger (정책이 움직이고 교사가 라벨) -> 모방학습 계속
    3. PPO로 makespan 직접 최적화
    4. 테스트 인스턴스에서 규칙, 모방학습만, 모방학습+PPO, CP-SAT 비교 표 작성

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

OUT = ROOT / "results" / "05_gnn_dispatching"  # 결과 폴더
VAL_SEEDS = range(200, 208)  # 검증용 인스턴스 시드 (학습/테스트와 겹치지 않음)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--il-epochs", type=int, default=30)  # 모방학습 epoch 합계 (DAgger 앞뒤로 반씩)
    ap.add_argument("--ppo-iters", type=int, default=40)  # PPO 반복 횟수
    ap.add_argument("--batch", type=int, default=6)  # PPO 반복마다 쓰는 인스턴스 수
    ap.add_argument("--group", type=int, default=8)  # 인스턴스마다 뽑는 스케줄 수 (그룹 평균이 기준선)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(1)  # CPU 스레드 1개로 고정해 시간 비교를 공정하게
    log_lines: list[str] = []

    def log(msg: str) -> None:
        print(msg, flush=True)
        log_lines.append(msg)

    # 1. 학습 데이터: 인스턴스, 그래프 구조, 교사 스케줄
    train = train_set()
    graphs = {i.name: Graph(i) for i in train}  # 그래프 구조는 인스턴스마다 한 번만 만듦
    teachers = {}
    for i in train:
        s = load_schedule(i, BENCH / "train")
        teachers[i.name] = {(a.job, a.op_index): (a.machine, a.start) for a in s.assignments}  # (job, 공정) -> (설비, 시작 시각)
    val = [make(lots, steps, s) for lots, steps in BENCHMARK_SIZES[:2] for s in VAL_SEEDS]  # 작은 두 크기 x 검증 시드 8개
    val_ref = {i.name: best_rule(i)[1].makespan for i in val}  # 검증 기준: 20개 규칙 중 최고 makespan
    val_graphs = {i.name: Graph(i) for i in val}

    # 검증 점수 = greedy 정책 makespan / 최고 규칙 makespan 의 평균 (1보다 작으면 규칙보다 좋음)
    def evaluate(policy) -> float:
        return statistics.mean(
            rollout(i, policy, "greedy", graph=val_graphs[i.name])[1].makespan / val_ref[i.name] for i in val
        )

    # 2. 모방학습: 교사 결정 -> 학습 -> DAgger로 데이터 추가 -> 다시 학습
    torch.manual_seed(args.seed)
    net = GNNPolicy()
    t0 = time.perf_counter()
    data = []
    for i in train:
        data += rollout(i, None, "teacher", teachers[i.name], graphs[i.name])[0]  # 교사를 따라가며 (상태, 교사 행동) 수집
    log(f"imitation: {len(data)} decisions from {len(train)} teacher schedules")
    imitate(net, data, epochs=args.il_epochs // 2, seed=args.seed, log=log, logp_fn=gnn_logp)
    for i in train:
        data += rollout(i, net, "dagger", teachers[i.name], graphs[i.name])[0]  # 정책이 행동한 상태에서 교사가 정답을 붙임
    log(f"DAgger: {len(data)} decisions after one round with the policy")
    imitate(net, data, epochs=args.il_epochs - args.il_epochs // 2, seed=args.seed + 1, log=log, logp_fn=gnn_logp)
    il_secs = time.perf_counter() - t0
    log(f"imitation done in {il_secs:.0f}s, validation {evaluate(net):.4f} (greedy / best rule)")
    torch.save(net.state_dict(), OUT / "policy_il.pt")
    il_state = {k: v.clone() for k, v in net.state_dict().items()}  # PPO 전 가중치를 비교용으로 보관

    # 3. PPO: rollout(i, 정책, 모드) -> (결정 목록, makespan) 형태로 감싸서 넘김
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

    # 4. 테스트: 400개 공정까지 세 크기 x 시드 3개. 참조값(최고 규칙, CP-SAT)은 미리 계산된 표에서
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
            s.validate(inst)  # 스케줄이 모든 제약을 지키는지 검사
            rows.append({**base, "method": f"{name} (greedy)", "makespan": s.makespan,
                         "seconds": round(time.perf_counter() - t1, 2)})
        rows.append({**base, "method": "CP-SAT 30 s", "makespan": r.cpsat_makespan})
    df = pd.DataFrame(rows)
    df["gap_to_best_known_pct"] = 100 * (df.makespan / df.best_known - 1)  # best known 대비 gap (%)
    df.to_csv(OUT / "results_test.csv", index=False)
    df["method_key"] = df.method.str.replace(r"best of all 20 rules \(.*\)", "best of all 20 rules", regex=True)  # 규칙 이름을 빼서 같은 행으로 묶음
    order = list(dict.fromkeys(df.method_key))  # 처음 나온 순서 유지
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
