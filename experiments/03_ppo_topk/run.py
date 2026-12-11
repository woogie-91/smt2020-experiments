"""실험 03: 모방학습 + PPO로 설비 선택을 배우고, 그 정책으로 MILP를 줄여서(Top-K) 풉니다.

1. lot 규칙 정하기: 학습 세트에서 가장 좋은 빌더 규칙을 고정해 씁니다.
2. 모방학습: 학습 인스턴스를 교사의 설비로 한 번 돌리고(teacher forcing),
   정책으로 한 번 더 돌려(DAgger) 정책이 실제로 가는 상태에서도 교사 답을 모은 뒤,
   설비 정책을 교사의 선택에 맞춥니다 (docs/formulations.md 8절 P1).
3. PPO: 모방학습 정책을 makespan으로 미세조정합니다 (그룹 기준선, P2).
   비교를 위해 무작위 초기값에서 같은 예산으로 PPO만 한 것도 학습합니다.
4. 시험 (seed 0~2): 정책마다 greedy 스케줄, 가장 좋은 해의 설비가 정책 상위 K개에
   들어 있는 비율, 그리고 공정마다 상위 K개 설비만 허용한 축소 MILP를 기준 실행의
   전체 MILP와 같은 30초 제한으로 HiGHS에 풀린 결과 (docs 6절).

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

# 같은 폴더의 topk.py를 import하기 위해 경로 추가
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
VAL_SEEDS = range(200, 208)  # 검증용 seed (학습·시험과 겹치지 않음). PPO의 최선 가중치 선택에 사용


def teacher_map(inst):
    """학습 인스턴스의 교사 스케줄에서 (job, 공정) -> 설비 사전."""
    s = load_schedule(inst, BENCH / "train")
    return {(a.job, a.op_index): a.machine for a in s.assignments}


def topk_solve(args):
    """Top-K 후보만 허용한 축소 MILP를 HiGHS로 풂 (프로세스 풀에서 병렬 실행)."""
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
    torch.set_num_threads(1)  # 프로세스마다 스레드 1개 (시간 비교를 공정하게)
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

    val = [make(lots, steps, s) for lots, steps in BENCHMARK_SIZES[:2] for s in VAL_SEEDS]  # 검증 세트: 학습과 같은 크기
    val_ref = {i.name: best_rule(i)[1].makespan for i in val}  # 검증 기준: 가장 좋은 규칙의 makespan

    def evaluate(policy) -> float:
        """검증 점수 = 평균(greedy makespan / 가장 좋은 규칙). 작을수록 좋음."""
        with torch.no_grad():
            return statistics.mean(
                rollout(i, policy, "greedy", lot_rule)[1].makespan / val_ref[i.name] for i in val
            )

    def ppo_rollout(inst, policy, mode):
        """ppo()가 요구하는 형태: (결정 목록, makespan)."""
        steps, s = rollout(inst, policy, mode, lot_rule)
        return steps, s.makespan

    if args.skip_train:
        # 저장해 둔 정책을 읽고 시험만 다시 돌림
        nets = {}
        for name in ("il", "il_ppo", "ppo_scratch"):
            nets[name] = SetScorer(N_FEATURES)
            nets[name].load_state_dict(torch.load(OUT / f"policy_{name}.pt"))
        il, il_ppo, scratch = nets["il"], nets["il_ppo"], nets["ppo_scratch"]
        info = json.load(open(OUT / "train_info.json"))
        il_secs, ft_secs = info["il_secs"], info["ft_secs"]
        log_lines[:] = (OUT / "train_log.txt").read_text().splitlines()
    else:
        # 2. 모방학습 (teacher forcing + DAgger 한 번)
        t0 = time.perf_counter()
        torch.manual_seed(args.seed)
        il = SetScorer(N_FEATURES)
        data = []
        for i in train:
            data += rollout(i, None, "teacher", lot_rule, teachers[i.name])[0]  # 교사 설비로 rollout하며 라벨 수집
        log(f"imitation: {len(data)} machine decisions from {len(train)} teacher schedules")
        imitate(il, data, epochs=args.il_epochs // 2, seed=args.seed, log=log)  # 학습 epoch의 절반
        with torch.no_grad():
            for i in train:
                data += rollout(i, il, "dagger", lot_rule, teachers[i.name])[0]  # 정책으로 rollout, 라벨은 교사 설비 (DAgger)
        log(f"DAgger: {len(data)} decisions after one round with the policy")
        imitate(il, data, epochs=args.il_epochs - args.il_epochs // 2, seed=args.seed + 1, log=log)  # 나머지 절반을 모은 데이터 전체로
        il_secs = time.perf_counter() - t0
        log(f"imitation done in {il_secs:.0f}s, validation {evaluate(il):.4f} (greedy / best rule)")

        # 3. 모방학습 정책에서 시작한 PPO 미세조정, 그리고 처음부터 PPO만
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

    # 4. 시험
    ref = pd.read_csv(BENCH / "test_reference.csv").set_index("name")
    same = all(torch.equal(il.state_dict()[k], il_ppo.state_dict()[k]) for k in il.state_dict())  # PPO가 검증에서 모방학습을 못 이기면 가중치가 그대로
    policies = {"IL": il, "PPO only": scratch} if same else {"IL": il, "IL+PPO": il_ppo, "PPO only": scratch}
    if same:
        log("IL+PPO kept the imitation weights (no PPO checkpoint beat it on validation), so it is not listed")
    rows, jobs = [], []
    for inst in test_set():
        best = load_schedule(inst, BENCH / "test")
        best_m = {(a.job, a.op_index): a.machine for a in best.assignments}  # 가장 좋은 해의 설비 (정답 비교용)
        r = ref.loc[inst.name]
        _, rule_s = best_rule(inst)
        rule_m = {(a.job, a.op_index): a.machine for a in rule_s.assignments}  # 가장 좋은 규칙의 설비
        base = {"name": inst.name, "operations": inst.n_ops, "best_known": r.best_known}
        # 비교 기준 행: 규칙, 전체 MILP, 전체 CP-SAT
        eft = rollout(inst, None, "eft", lot_rule)[1]
        eft.validate(inst)
        rows.append({**base, "method": f"rule {lot_rule} + earliest finish", "makespan": eft.makespan})
        rows.append({**base, "method": "best of all 20 rules", "makespan": r.best_rule_makespan})
        rows.append({**base, "method": "HiGHS full MILP (start: best rule)", "makespan": r.highs_makespan,
                     "vars": r.highs_vars})
        rows.append({**base, "method": "CP-SAT full", "makespan": r.cpsat_makespan})
        for pname, net in policies.items():
            with torch.no_grad():
                steps, sched, cands = rollout(inst, net, "greedy", lot_rule, topk=3)  # 상위 3개 설비 후보도 받음
            sched.validate(inst)
            decided = list(cands)
            rec = {k: sum(best_m[key] in cands[key][:k] for key in decided) / max(len(decided), 1) for k in (1, 2, 3)}  # 상위 k개 안에 정답 설비가 있는 결정의 비율
            rows.append({**base, "method": f"{pname} greedy", "makespan": sched.makespan,
                         "top1_hit": rec[1], "top2_hit": rec[2], "top3_hit": rec[3]})
            for k in (1, 2):
                # (a) 방법 그대로: 상위 K개 설비만, 정책 자신의 스케줄에서 시작
                ck = {key: v[:k] for key, v in cands.items()}
                jobs.append((inst, sched, ck, k, args.time_limit))
                rows.append({**base, "method": f"{pname} Top-{k} + HiGHS (start: policy)", "_job": len(jobs) - 1})
                # (b) 전체 MILP와 같은 시작해: 모든 후보 목록에 가장 좋은 규칙의 설비를 추가
                cr = {key: list(dict.fromkeys(v[:k] + [rule_m[key]])) for key, v in cands.items()}
                start = rule_s if rule_s.makespan <= sched.makespan else sched
                if start is sched:
                    cr = ck
                jobs.append((inst, start, cr, k, args.time_limit))
                rows.append({**base, "method": f"{pname} Top-{k} + rule machine + HiGHS (start: best)",
                             "_job": len(jobs) - 1})
    # 축소 MILP들을 병렬로 풀고 결과를 자리표(_job)에 채움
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

    # 결과 표: 방법 x 크기별 best known 대비 차이(%), Top-K 적중률, MILP 변수 수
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
