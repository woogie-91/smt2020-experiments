"""실험 02: 최적해 솔버 vs 규칙기반 디스패칭.

toy fab 인스턴스마다:
  1. 실험 01의 모든 디스패칭 규칙을 돌려 가장 좋은 것을 최적해 솔버의 초기해(warm start)와
     big-M 값으로 씁니다 (big-M = 그 규칙의 makespan, 최적 makespan보다 작을 수 없음),
  2. 같은 MILP를 HiGHS와 OR-Tools(SCIP 백엔드)로 풉니다 (수식: src/fabsched/milp.py),
  3. OR-Tools의 CP-SAT 스케줄링 모델로 풉니다 (수식: src/fabsched/cpsat.py),
  4. 각 규칙을 찾은 최고 해(best known), 증명된 최고 하한(bound)과 비교합니다.

모든 스케줄은 기록 전에 Schedule.validate()로 제약 위반이 없는지 검사합니다.
인스턴스별 최고 스케줄은 실험 03의 교사 데이터로 results/02_exact_solvers/solutions/에 저장합니다.
수식 전체와 설명은 docs/formulations.md에 있습니다.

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

ROOT = Path(__file__).resolve().parents[2]  # 저장소 루트
OUT = ROOT / "results" / "02_exact_solvers"  # 결과 폴더


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--products", type=int, default=2)  # toy fab 제품 수
    ap.add_argument("--sizes", type=int, default=3, help="how many of the benchmark sizes to use, smallest first")
    ap.add_argument("--seeds", type=int, default=3)  # 크기마다 시드 수
    ap.add_argument("--time-limit", type=float, default=30.0, help="seconds per solver per instance")
    ap.add_argument("--threads", type=int, default=1)  # 솔버가 쓸 CPU 스레드 수
    args = ap.parse_args()

    tag = f"toyfab_p{args.products}"
    (OUT / "solutions").mkdir(parents=True, exist_ok=True)
    solver_rows, rule_rows = [], []
    # 1. 인스턴스 만들고 모든 규칙 실행 (RANDOM은 제외)
    for lots, steps in BENCHMARK_SIZES[: args.sizes]:
        for seed in range(args.seeds):
            inst = make_toyfab(n_lots=lots, n_products=args.products, n_toolgroups=10, route_len=steps, seed=seed)
            rules = {r: dispatch(inst, r) for r in RULES if r != "RANDOM"}
            best_rule = min(rules, key=lambda r: rules[r].makespan)
            warm = rules[best_rule]  # 가장 짧은 규칙 스케줄 = 초기해이자 big-M
            print(f"{inst.name}: {inst.n_ops} ops, best rule {best_rule} = {warm.makespan:.1f}", flush=True)

            # 2~3. MILP를 한 번 만들어 HiGHS와 SCIP에 같이 넘기고, CP-SAT는 자체 모델로 풂
            md = build_model(inst, warm)  # 변수와 제약 (M1)~(M6), big-M = warm.makespan
            runs = [
                lambda: solve_highs(inst, md, args.time_limit, args.threads),
                lambda: solve_ortools_mip(inst, md, args.time_limit, args.threads, "SCIP"),
                lambda: solve_cpsat(inst, warm, args.time_limit, args.threads),
            ]
            results = []
            for run in runs:
                res = run()
                res.schedule.validate(inst)  # 해가 제약을 모두 지키는지 검사 (어기면 예외)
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

            # 4. 세 솔버 중 최고 해와 최고 하한으로 규칙들을 평가
            best = min(results, key=lambda r: r.makespan)
            best_ms = best.makespan
            best_bound = max(r.bound for r in results)  # 하한은 클수록 좋으므로 max
            best.schedule.method = f"best_known:{best.solver}"  # 실험 03 교사 데이터로 쓰려고 출처를 표시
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
                        "gap_to_best_known_pct": 100 * (s.makespan - best_ms) / best_ms,  # best known 대비 규칙의 gap
                        "gap_to_bound_pct": 100 * (s.makespan - best_bound) / best_bound,  # 증명된 하한 대비 gap (진짜 최적 대비 gap의 상한)
                        "proven_optimal": best_ms <= best_bound + 1e-6,  # 최고 해가 하한과 같으면 최적이 증명됨
                    }
                )

    solvers = pd.DataFrame(solver_rows)
    rules_df = pd.DataFrame(rule_rows)
    solvers.to_csv(OUT / f"solvers_{tag}.csv", index=False)
    rules_df.to_csv(OUT / f"rules_vs_best_{tag}.csv", index=False)

    # 크기 x 솔버별 요약: 최적 증명 수, 평균 gap, 규칙 대비 개선, 시간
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
    # 규칙별 요약: best known 대비 평균, 최대 gap
    by_rule = (
        rules_df.groupby("rule")
        .agg(
            mean_gap_to_best_known_pct=("gap_to_best_known_pct", "mean"),
            max_gap_to_best_known_pct=("gap_to_best_known_pct", "max"),
        )
        .round(2)
        .sort_values("mean_gap_to_best_known_pct")
    )
    n_opt = rules_df.drop_duplicates("name")["proven_optimal"].sum()  # 최적이 증명된 인스턴스 수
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
