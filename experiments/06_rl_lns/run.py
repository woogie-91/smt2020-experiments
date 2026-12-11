"""실험 06: 학습된 정책이 다시 풀 시간 구간을 고르는 CP-SAT LNS (PPO, 처음부터 학습).

모든 방법은 20개 규칙 중 최고 스케줄에서 시작하고, 같은 LNS 단계 수와 단계당 같은
CP-SAT 작업량을 받습니다. 그래서 다른 것은 "어느 구간을 고르느냐"뿐입니다:
차례대로(sweep), 무작위(random), 정책(RL). 문제 전체를 CP-SAT로 30초 푼 결과가 참조값입니다.

전체 흐름:
    1. 120개 공정 학습 인스턴스와 시작 스케줄(최고 규칙) 준비
    2. 검증 세트에서 sweep, random 기준 점수 기록
    3. PPO로 구간 선택 정책 학습 (보상 = LNS 후 makespan)
    4. 테스트 인스턴스에서 모든 방법 비교 (random과 sampled는 시드 5개 평균)

    python experiments/06_rl_lns/run.py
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
from lns import N_FEATURES, lns  # noqa: E402

from fabsched.bench import BENCH, ROOT, best_rule, make, test_set, train_set  # noqa: E402
from fabsched.learn.nets import SetScorer  # noqa: E402
from fabsched.learn.ppo import ppo  # noqa: E402
from fabsched.report import to_markdown  # noqa: E402
from fabsched.toyfab import BENCHMARK_SIZES  # noqa: E402

OUT = ROOT / "results" / "06_rl_lns"  # 결과 폴더
VAL_SEEDS = range(200, 208)  # 검증용 인스턴스 시드


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ppo-iters", type=int, default=30)  # PPO 반복 횟수
    ap.add_argument("--batch", type=int, default=4)  # PPO 반복마다 쓰는 인스턴스 수
    ap.add_argument("--group", type=int, default=8)  # 인스턴스마다 돌리는 LNS 에피소드 수
    ap.add_argument("--train-steps", type=int, default=15)  # 학습 때 에피소드당 LNS 단계 수
    ap.add_argument("--test-steps", type=int, default=30)  # 테스트 때 LNS 단계 수
    ap.add_argument("--work", type=float, default=0.5, help="CP-SAT deterministic work limit per LNS step")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--skip-train", action="store_true", help="load the saved policy and only run the test")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(1)
    log_lines: list[str] = []

    def log(msg: str) -> None:
        print(msg, flush=True)
        log_lines.append(msg)

    train = train_set(sizes=BENCHMARK_SIZES[1:2])  # 120개 공정만: 48개짜리는 대부분 규칙으로 이미 최적에 가까움
    starts = {i.name: best_rule(i)[1] for i in train}  # 시작 스케줄 = 최고 규칙
    val = [make(*BENCHMARK_SIZES[1], s) for s in VAL_SEEDS]
    val_start = {i.name: best_rule(i)[1] for i in val}

    # 검증 점수 = LNS 후 makespan / 시작 makespan 의 평균 (작을수록 좋음)
    def evaluate(policy) -> float:
        return statistics.mean(
            lns(i, val_start[i.name], policy, "greedy", args.train_steps, work=args.work)[1].makespan
            / val_start[i.name].makespan
            for i in val
        )

    if args.skip_train:  # 저장된 정책만 읽어 테스트만 실행
        net = SetScorer(N_FEATURES)
        net.load_state_dict(torch.load(OUT / "policy.pt"))
        secs = json.load(open(OUT / "train_info.json"))["secs"]
        log_lines[:] = (OUT / "train_log.txt").read_text().splitlines()
    else:
        # 비교 기준: 정책 없이 sweep, random으로 돌린 검증 점수
        for mode in ("sweep", "random"):
            score = statistics.mean(
                lns(i, val_start[i.name], None, mode, args.train_steps, work=args.work)[1].makespan
                / val_start[i.name].makespan for i in val
            )
            log(f"validation {mode}: {score:.4f} (final makespan / start)")

        torch.manual_seed(args.seed)
        net = SetScorer(N_FEATURES)
        t0 = time.perf_counter()
        counter = {"n": 0}  # 학습 중 돌린 에피소드 수

        # PPO가 부르는 형태: (인스턴스, 정책, 모드) -> (결정 목록, 최종 makespan)
        def rollout(inst, policy, mode):
            counter["n"] += 1
            steps, s, _ = lns(inst, starts[inst.name], policy, mode, args.train_steps, work=args.work)
            return steps, s.makespan

        hist = ppo(net, rollout, train, iters=args.ppo_iters, batch_instances=args.batch, group=args.group,
                   seed=args.seed, log=log, evaluate=lambda: evaluate(net), eval_every=5)
        secs = time.perf_counter() - t0
        log(f"PPO done in {secs:.0f}s ({counter['n']} training episodes)")
        torch.save(net.state_dict(), OUT / "policy.pt")
        json.dump(hist, open(OUT / "ppo_history.json", "w"), indent=1)

        json.dump({"secs": secs}, open(OUT / "train_info.json", "w"))

    # 테스트: 인스턴스마다 모든 방법을 같은 시작 스케줄에서 실행
    ref = pd.read_csv(BENCH / "test_reference.csv").set_index("name")
    rows, traces = [], {}
    for inst in test_set():
        r = ref.loc[inst.name]
        start = best_rule(inst)[1]
        base = {"name": inst.name, "operations": inst.n_ops, "best_known": r.best_known}
        rows.append({**base, "method": "start: best of all 20 rules", "makespan": start.makespan})
        runs = {"LNS sweep": ("sweep", 0), "RL-guided LNS, greedy": ("greedy", 0)}  # 이름 -> (모드, 시드)
        runs.update({f"LNS random (seed {k})": ("random", k) for k in range(5)})
        runs.update({f"RL-guided LNS, sampled (seed {k})": ("sample", k) for k in range(5)})
        for name, (mode, seed) in runs.items():
            torch.manual_seed(seed)  # sampled 모드의 무작위성 고정
            t1 = time.perf_counter()
            _, s, tr = lns(inst, start, net, mode, args.test_steps, work=args.work, seed=seed)
            s.validate(inst)  # 스케줄이 모든 제약을 지키는지 검사
            traces[f"{inst.name}|{name}"] = tr  # 단계별 makespan 기록 (수렴 그래프용)
            rows.append({**base, "method": name, "makespan": s.makespan, "seconds": time.perf_counter() - t1})
        rows.append({**base, "method": "CP-SAT full 30 s", "makespan": r.cpsat_makespan, "seconds": r.cpsat_seconds})
    df = pd.DataFrame(rows)
    df["gap_to_best_known_pct"] = 100 * (df.makespan / df.best_known - 1)  # best known 대비 gap (%)
    df.to_csv(OUT / "results_test.csv", index=False)
    json.dump(traces, open(OUT / "traces_test.json", "w"))
    df["method_key"] = df.method.str.replace(r" \(seed \d\)", " (mean of 5 seeds)", regex=True)  # 시드별 행을 하나로 묶어 평균
    order = list(dict.fromkeys(df.method_key))
    table = (
        df.pivot_table(index="method_key", columns="operations", values="gap_to_best_known_pct", aggfunc="mean")
        .reindex(order).round(2)
    )
    table.columns = [f"{c} ops" for c in table.columns]
    table["mean"] = df.groupby("method_key").gap_to_best_known_pct.mean().reindex(order).round(2)
    table["mean_seconds"] = df.groupby("method_key").seconds.mean().reindex(order).round(1)
    table.index.name = "method"
    md = [
        "# Experiment 06 results (toy fab with machine speeds, test seeds 0-2)",
        "",
        f"Gap = makespan / best known - 1, in %. Every LNS run: {args.test_steps} steps, window = 25% of the "
        f"horizon, CP-SAT work limit {args.work} per step, 1 thread. PPO {args.ppo_iters} iterations on 120 "
        f"operation instances, {secs:.0f} s.",
        "",
        to_markdown(table),
        "",
    ]
    (OUT / "results_test.md").write_text("\n".join(md))
    (OUT / "train_log.txt").write_text("\n".join(log_lines) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
