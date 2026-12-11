"""같은 FJSP를 OR-Tools CP-SAT으로 푸는 모델 (실험 02, 03, 06).

CP-SAT은 OR-Tools의 제약 프로그래밍(CP) 솔버입니다. MILP처럼 big-M으로
"둘 중 하나는 먼저"를 표현하지 않고, 스케줄링 전용 제약을 직접 씁니다.

    - 공정마다, 쓸 수 있는 설비마다 "선택적 구간(optional interval)"을 하나씩 만들고
    - 그중 정확히 하나만 실제로 존재하게 하고 (= 설비 하나 선택)
    - 설비마다 그 위의 구간들이 서로 겹치지 않게(NoOverlap) 합니다.

수식 전체와 설명은 docs/formulations.md 3절에 있고, 아래 (C1)~(C5) 번호가
그 문서의 번호와 같습니다.

시간 단위
    CP-SAT은 정수만 다루므로 시간에 scale(기본 10)을 곱해 반올림한 "tick"을 씁니다.
    기본값이면 1 tick = 0.1분입니다. 설비마다 속도가 다르면 구간 길이도 설비마다 다릅니다.

변수 (o = 공정, m = 설비, d[o,m] = tick 단위 처리시간)
    S[o], E[o]   공정 o의 시작, 종료 tick (정수)
    b[o,m]       공정 o를 설비 m에서 하면 1 (bool, 구간의 존재 여부)
    I[o,m]       선택적 구간 [S[o], E[o]), 길이 d[o,m], b[o,m] = 1일 때만 존재
    Cmax         makespan (tick)

제약
    (C1) sum_m b[o,m] = 1                              설비 정확히 하나 (AddExactlyOne)
    (C2) b[o,m] = 1  =>  E[o] = S[o] + d[o,m]           선택한 설비의 처리시간 (optional interval)
    (C3) NoOverlap({I[o,m] : 설비 m에 올 수 있는 o})   설비 위 겹침 금지
    (C4) S[o_next] >= E[o]                             lot 안 route 순서
    (C5) Cmax >= E[마지막 공정],  목적: min Cmax
"""

from __future__ import annotations

import time

from ortools.sat.python import cp_model

from .instance import Instance, makespan_lower_bound
from .milp import SolveResult, allowed_machines, canonical_rename, group_ops, schedule_from_sequence
from .schedule import Schedule


def solve_cpsat(
    inst: Instance,
    warm_start: Schedule | None = None,
    time_limit: float = 60.0,
    threads: int = 1,
    scale: int = 10,
    candidates: dict | None = None,
    constrain=None,
    deterministic_time: float | None = None,
) -> SolveResult:
    """CP-SAT 모델을 만들고 풉니다.

    warm_start: 시작해. 그 makespan이 시간 상한(horizon)이 되고, 해 힌트로도 들어갑니다.
    scale: 1분을 몇 tick으로 볼지. 10이면 0.1분 단위.
    candidates: 공정별 허용 설비 (``build_model``과 같음, 실험 03의 Top-K).
    constrain(model, start, end, present, ticks): 모델에 제약을 더 넣는 콜백.
        실험 06(LNS)은 이것으로 이웃 밖의 공정을 현재 해에 고정합니다.
    deterministic_time: 실행 환경과 무관하게 같은 양의 일만 하게 하는 작업량 한도
        (실험 06에서 결과 재현에 사용).
    """
    # 배치, 투입 시각, cascading, PM·고장이 있는 인스턴스는 이 모델로 표현하지 못하므로 거절
    inst.require_plain("CP-SAT")
    def ticks(t: float) -> int:
        """분 -> tick (정수)."""
        return int(round(t * scale))

    groups = group_ops(inst)
    # MILP와 같은 허용 설비 규칙: 같은 속도 group의 대칭 제거, 또는 Top-K 후보
    allowed = allowed_machines(inst, groups, candidates)
    # horizon = 시간 상한 (MILP의 big-M과 같은 역할).
    # 시작해가 있으면 그 makespan, 없으면 모든 공정을 가장 느린 설비에서 차례로 처리한 총합.
    if warm_start:
        horizon = ticks(warm_start.makespan)
    else:
        horizon = sum(
            ticks(max(inst.proc(op, mm) for mm in inst.machines[op.toolgroup])) for j in inst.jobs for op in j.ops
        )
    m = cp_model.CpModel()

    # start[(job, idx)] = S[o], end[(job, idx)] = E[o], present[(job, idx, 설비)] = b[o,m]
    start, end, present = {}, {}, {}
    machine_intervals: dict[str, list] = {}  # 설비 -> 그 설비 위에 올 수 있는 구간 I[o,m] 목록
    for g, ops in groups.items():
        for op in ops:
            key = (op.job, op.index)
            durs = {mach: ticks(inst.proc(op, mach)) for mach in allowed[key]}  # d[o,m]
            # 변수 범위를 좁혀 탐색을 줄임: 가장 빠른 설비로 해도 horizon 안에 끝나야 함
            start[key] = m.NewIntVar(0, horizon - min(durs.values()), "")
            end[key] = m.NewIntVar(min(durs.values()), horizon, "")
            lits = []
            for mach, d in durs.items():
                lit = m.NewBoolVar("")  # b[o,m]
                # (C2) 선택적 구간: lit = 1 일 때만 E = S + d 가 강제되고 NoOverlap에 참여.
                # 모든 구간이 공정의 같은 S, E 변수를 공유하므로 공정당 시작·종료는 하나뿐입니다.
                iv = m.NewOptionalIntervalVar(start[key], d, end[key], lit, "")
                machine_intervals.setdefault(mach, []).append(iv)
                present[(*key, mach)] = lit
                lits.append(lit)
            # (C1) 설비 정확히 하나
            m.AddExactlyOne(lits)
    # (C3) 설비마다 존재하는 구간끼리 겹치지 않음. 존재하지 않는 구간(b = 0)은 무시됩니다.
    for ivs in machine_intervals.values():
        m.AddNoOverlap(ivs)

    # Cmax의 하한은 간단한 하한(docs 4절)에서 1 tick을 뺀 값. 반올림 때문에
    # 하한이 실제 최적 tick보다 커지는 일이 없도록 한 칸 여유를 둡니다.
    cmax = m.NewIntVar(ticks(makespan_lower_bound(inst)) - 1, horizon, "cmax")
    for j in inst.jobs:
        for a, b in zip(j.ops, j.ops[1:]):
            # (C4) 같은 lot에서 다음 공정은 앞 공정이 끝난 뒤 시작
            m.Add(start[(b.job, b.index)] >= end[(a.job, a.index)])
        # (C5) makespan은 모든 lot의 마지막 공정 종료 이후
        m.Add(cmax >= end[(j.ops[-1].job, j.ops[-1].index)])
    m.Minimize(cmax)

    # 외부에서 제약을 더 넣는 자리 (실험 06의 LNS: 이웃 밖 공정 고정)
    if constrain is not None:
        constrain(m, start, end, present, ticks)

    # 시작해를 힌트로 넣음. CP-SAT은 힌트에서 출발해 첫 해를 빨리 찾습니다.
    # 대칭 제거를 쓸 때는 설비 이름을 MILP와 같은 방식으로 바꿔야 힌트가 허용 범위 안에 들어갑니다.
    if warm_start is not None:
        by_op = {(a.job, a.op_index): a for a in warm_start.assignments}
        rename = canonical_rename(inst, warm_start, groups) if candidates is None else {}
        for k, var in start.items():
            m.AddHint(var, ticks(by_op[k].start))
        for (job, idx, mach), lit in present.items():
            orig = by_op[(job, idx)].machine
            m.AddHint(lit, rename.get(orig, orig) == mach)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit)
    solver.parameters.num_workers = int(threads)  # 병렬 탐색 worker 수
    solver.parameters.random_seed = 0
    if deterministic_time is not None:  # 재현 가능한 작업량 한도 (실험 06)
        solver.parameters.max_deterministic_time = float(deterministic_time)
    t0 = time.perf_counter()
    code = solver.Solve(m)
    secs = time.perf_counter() - t0
    if code not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError(f"CP-SAT found no feasible solution ({solver.StatusName(code)})")

    # 해에서 설비 배정(b = 1인 설비)과 설비 위 순서(시작 tick 순)만 꺼내고,
    # 정확한 시작 시각은 분 단위로 다시 계산합니다 (docs 5절). tick 반올림 오차가 없어집니다.
    machine_of = {(job, idx): mach for (job, idx, mach), lit in present.items() if solver.Value(lit)}
    order_key = {k: (solver.Value(v), k) for k, v in start.items()}
    sched = schedule_from_sequence(inst, machine_of, order_key, "OR-Tools CP-SAT")
    ms = sched.makespan
    # 하한: 솔버 하한(tick -> 분)과 간단한 하한 중 큰 값, 단 다시 계산한 makespan 이하.
    # 솔버 하한은 반올림된 tick 기준이라, 처리시간이 1/scale의 배수일 때 정확합니다.
    bound = min(max(solver.BestObjectiveBound() / scale, makespan_lower_bound(inst)), ms)
    status = "optimal" if code == cp_model.OPTIMAL or bound >= ms - 1e-6 else "time_limit"
    return SolveResult(
        schedule=sched,
        solver="OR-Tools CP-SAT",
        status=status,
        makespan=ms,
        bound=bound,
        gap_pct=100 * (ms - bound) / ms if ms else 0.0,
        seconds=secs,
        n_vars=len(m.Proto().variables),
        n_rows=len(m.Proto().constraints),
    )
