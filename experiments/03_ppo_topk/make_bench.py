"""실험 03~06의 벤치마크를 만듭니다 (설비 속도가 다른 합성 fab).

train: seed 100~139, 공정 48개와 120개. 가장 좋은 규칙을 시작해로 넣은 CP-SAT이
       모방학습용 교사 스케줄을 만듭니다.
test:  seed 0~2, 공정 48 / 120 / 400개. 실험 02와 같은 설정(HiGHS 전체 MILP와 CP-SAT,
       30초, 스레드 1개)으로 기준값을 구하고, 그다음 더 긴 CP-SAT으로 지금까지 가장 좋은 해
       (best known)를 구합니다.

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
    """학습 인스턴스 하나의 교사 해: 가장 좋은 규칙 -> CP-SAT(limit초) -> 저장."""
    inst, limit = args
    rule, warm = best_rule(inst)
    res = solve_cpsat(inst, warm, limit, 1)
    res.schedule.validate(inst)
    save_solution(inst, res.schedule, BENCH / "train")
    return {"name": inst.name, "operations": inst.n_ops, "best_rule": rule, "rule_makespan": warm.makespan,
            "teacher_makespan": res.makespan, "teacher_status": res.status, "bound": res.bound}


def reference(args):
    """시험 인스턴스 하나의 기준값: HiGHS, CP-SAT, 그리고 둘 중 좋은 해에서 다시 긴 CP-SAT."""
    inst, limit, long_limit = args
    rule, warm = best_rule(inst)
    row = {**inst.summary(), "lower_bound": makespan_lower_bound(inst), "best_rule": rule,
           "best_rule_makespan": warm.makespan}
    md = build_model(inst, warm)
    h = solve_highs(inst, md, limit, 1)
    c = solve_cpsat(inst, warm, limit, 1)
    start = min((h.schedule, c.schedule, warm), key=lambda s: s.makespan)
    long = solve_cpsat(inst, start, long_limit, 1)  # 세 해 중 가장 좋은 것에서 출발
    for tag, r in (("highs", h), ("cpsat", c), ("cpsat_long", long)):
        r.schedule.validate(inst)
        row.update({f"{tag}_makespan": r.makespan, f"{tag}_bound": r.bound, f"{tag}_status": r.status,
                    f"{tag}_seconds": round(r.seconds, 2)})
    best = min((h, c, long), key=lambda r: r.makespan)
    row["best_known"] = best.makespan
    row["best_bound"] = max(h.bound, c.bound, long.bound)  # 세 솔버 하한 중 가장 큰 것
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
        # 인스턴스마다 독립이므로 여러 프로세스로 나눠 풂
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
