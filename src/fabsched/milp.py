"""FJSP makespan 최소화 MILP (실험 02, 03).

모델을 솔버와 무관한 형태(열 = 변수, 행 = 제약)로 한 번만 만들고, 그대로
HiGHS(highspy)와 OR-Tools MIP 인터페이스(pywraplp, 기본 SCIP)에 넣습니다.
그래서 두 솔버는 완전히 같은 정식화를 풉니다.

수식 전체와 설명은 docs/formulations.md 2절에 있고, 아래 주석의 (M1)~(M6)
번호가 그 문서의 번호와 같습니다.

변수
    s[o]      공정 o의 시작 시각 (연속)
    x[o,m]    공정 o를 tool group 안의 설비 m에 배정하면 1 (이진)
    z[a,b]    공정 a, b가 같은 설비에 놓이면 1 (같은 group, 다른 lot인 쌍만)
    y[a,b]    같은 설비일 때 a가 b보다 먼저면 1
    C         makespan (목적함수)

처리시간은 고른 설비에 따라 다르므로 P[o] = sum_m p[o,m] * x[o,m] 으로 씁니다.

제약
    (M1) sum_m x[o,m] = 1                                 공정마다 설비 하나
    (M2) C >= s[마지막 공정] + P[마지막 공정]               makespan 정의
    (M3) s[o_next] >= s[o] + P[o]                          lot 안 route 순서
    (M4) z[a,b] >= x[a,m] + x[b,m] - 1    (모든 공유 설비 m)  같은 설비 여부
    (M5a) s[b] >= s[a] + P[a] - M(1 - y[a,b]) - M(1 - z[a,b])  a가 먼저
    (M5b) s[a] >= s[b] + P[b] - M y[a,b]      - M(1 - z[a,b])  b가 먼저
    (M6) LB <= C <= M                                      간단한 하한과 상한

big-M 값 M은 시작해(보통 가장 좋은 디스패칭 규칙)의 makespan이고, 그 시작해는
솔버의 첫 해(incumbent)로도 들어갑니다.

대칭 제거: 같은 속도의 설비만 있는 group에서는 설비 이름만 바꾼 해가 모두
같은 makespan을 가지므로, group의 k번째 공정은 설비 0..k만 쓰게 합니다.
``candidates`` (실험 03의 Top-K)를 주면 대칭 제거 대신 정책이 고른 설비만 남깁니다.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from itertools import combinations

from .instance import Instance, Operation, makespan_lower_bound
from .schedule import Assignment, Schedule

INF = float("inf")


@dataclass
class SolveResult:
    """솔버 한 번 실행의 결과. 세 솔버(HiGHS, SCIP, CP-SAT)가 같은 형식으로 돌려줍니다."""

    schedule: Schedule  # 솔버 해를 다시 계산한 실행 가능 스케줄 (docs 5절)
    solver: str
    status: str  # "optimal"(최적 증명) 또는 "time_limit"(시간 제한에 걸림)
    makespan: float
    bound: float  # 솔버가 증명한 makespan 하한
    gap_pct: float  # (makespan - bound) / makespan, %. 0이면 최적
    seconds: float
    n_vars: int  # 모델 변수 수
    n_rows: int  # 모델 제약 수


@dataclass
class Model:
    """솔버와 무관한 MILP 모델.

    열(변수)마다 하한 lb, 상한 ub, 정수 여부 integer를 갖고,
    행(제약)은 (하한, 상한, 열 번호 목록, 계수 목록) 즉 lo <= sum(계수 * 변수) <= hi 입니다.
    목적함수는 항상 cmax 열 하나를 최소화하는 것이라 따로 저장하지 않습니다.
    """

    lb: list[float] = field(default_factory=list)
    ub: list[float] = field(default_factory=list)
    integer: list[bool] = field(default_factory=list)
    rows: list[tuple[float, float, list[int], list[float]]] = field(default_factory=list)
    cmax: int = -1  # makespan 변수 C의 열 번호
    s: dict = field(default_factory=dict)  # (job, idx) -> 시작 시각 s[o]의 열 번호
    x: dict = field(default_factory=dict)  # (job, idx, machine) -> 배정 변수 x[o,m]의 열 번호
    pairs: dict = field(default_factory=dict)  # (ka, kb) -> (y 열, z 열 또는 -1)
    simple_lb: float = 0.0  # docs 4절의 간단한 makespan 하한 LB
    warm: list[float] | None = None  # 시작해를 열 순서대로 펼친 값 (없으면 None)

    def col(self, lb: float, ub: float, integer: bool) -> int:
        """변수(열)를 하나 추가하고 그 번호를 돌려줍니다."""
        self.lb.append(lb)
        self.ub.append(ub)
        self.integer.append(integer)
        return len(self.lb) - 1

    def row(self, lo: float, hi: float, idx: list[int], val: list[float]) -> None:
        """제약 lo <= sum(val[i] * 변수[idx[i]]) <= hi 를 추가합니다."""
        self.rows.append((lo, hi, idx, val))


def group_ops(inst: Instance) -> dict[str, list[Operation]]:
    """tool group별 공정 목록. (lot, 공정 번호) 순으로 정렬해 순서를 고정합니다.

    이 순서가 대칭 제거에서 "k번째 공정"의 기준이 됩니다.
    """
    groups: dict[str, list[Operation]] = {}
    for j in inst.jobs:
        for op in j.ops:
            groups.setdefault(op.toolgroup, []).append(op)
    for ops in groups.values():
        ops.sort(key=lambda o: (o.job, o.index))
    return groups


def allowed_machines(inst: Instance, groups, candidates: dict | None = None) -> dict:
    """모델 안에서 각 공정이 쓸 수 있는 설비 A(o) (docs 2.4절, 6절).

    - 같은 속도의 설비만 있는 group이고 candidates가 없으면: 대칭 제거.
      group의 k번째 공정(0부터)은 설비 0..k만 씁니다.
    - candidates가 있으면: (job, 공정 번호) -> 설비 목록. 실험 03의 Top-K 축소입니다.
      candidates에 없는 공정은 모든 설비를 씁니다.
    - 그 밖에는 group의 모든 설비를 씁니다.
    """
    allowed = {}
    for g, ops in groups.items():
        machines = inst.machines[g]
        sym = candidates is None and inst.identical(g)
        for k, op in enumerate(ops):
            key = (op.job, op.index)
            if sym:
                # 앞의 k개 공정이 모두 서로 다른 설비를 써도, k번째 공정은 설비 k까지만 있으면 충분
                allowed[key] = machines[: k + 1]
            elif candidates is not None and key in candidates:
                # 설비 순서는 group 정의 순서를 유지 (결과 재현성)
                allowed[key] = [m for m in machines if m in candidates[key]]
            else:
                allowed[key] = list(machines)
    return allowed


def build_model(
    inst: Instance, warm_start: Schedule | None = None, candidates: dict | None = None
) -> Model:
    """MILP 모델을 만듭니다. 수식은 모듈 설명과 docs/formulations.md 2절 참고.

    warm_start: 시작해. 그 makespan이 big-M이 되고, 솔버의 첫 해로도 들어갑니다.
    candidates: 공정별로 허용할 설비 목록 (Top-K 축소, 실험 03).
    """
    # 배치, 투입 시각, cascading, PM·고장이 있는 인스턴스는 이 모델이 표현하지 못하므로 거절
    inst.require_plain("the MILP")
    groups = group_ops(inst)
    allowed = allowed_machines(inst, groups, candidates)
    md = Model(simple_lb=makespan_lower_bound(inst))

    # big-M: 시작해의 makespan. 최적해는 이보다 짧으므로 모든 공정이 [0, M] 안에서 끝남.
    # 시작해가 없으면 모든 공정을 가장 느린 설비에서 차례로 처리한 총합(항상 충분히 큼).
    big_m = (
        warm_start.makespan
        if warm_start
        else sum(max(inst.proc(op, m) for m in inst.machines[op.toolgroup]) for j in inst.jobs for op in j.ops)
    )

    def p(op: Operation, m: str) -> float:
        """공정 op를 설비 m에서 처리하는 시간 p[o,m] (설비 속도 반영)."""
        return inst.proc(op, m)

    # ---- 변수 ----
    # C: (M6) 하한 LB, 상한 M
    md.cmax = md.col(md.simple_lb, big_m, False)
    # s[o]: 0 <= s[o] <= M - (가장 빠른 허용 설비의 처리시간). M 안에 끝나야 하므로.
    for j in inst.jobs:
        for op in j.ops:
            pmin = min(p(op, m) for m in allowed[(op.job, op.index)])
            md.s[(op.job, op.index)] = md.col(0.0, big_m - pmin, False)

    # x[o,m] 와 (M1) sum_m x[o,m] = 1
    for g, ops in groups.items():
        for op in ops:
            ms = allowed[(op.job, op.index)]
            for m in ms:
                md.x[(op.job, op.index, m)] = md.col(0.0, 1.0, True)
            md.row(1.0, 1.0, [md.x[(op.job, op.index, m)] for m in ms], [1.0] * len(ms))

    def dur(op: Operation) -> tuple[list[int], list[float]]:
        """-P[o] = -sum_m p[o,m] x[o,m] 의 (열 번호, 계수) 목록.

        제약을 "s[b] - s[a] - P[a] >= 0" 꼴로 쓰기 때문에 계수에 음수를 붙여 둡니다.
        """
        ms = allowed[(op.job, op.index)]
        return [md.x[(op.job, op.index, m)] for m in ms], [-p(op, m) for m in ms]

    # ---- (M3) route 순서와 (M2) makespan ----
    for j in inst.jobs:
        for a, b in zip(j.ops, j.ops[1:]):
            # (M3) s[b] - s[a] - P[a] >= 0
            xi, xv = dur(a)
            md.row(0.0, INF, [md.s[(b.job, b.index)], md.s[(a.job, a.index)], *xi], [1.0, -1.0, *xv])
        # (M2) C - s[last] - P[last] >= 0
        last = j.ops[-1]
        xi, xv = dur(last)
        md.row(0.0, INF, [md.cmax, md.s[(last.job, last.index)], *xi], [1.0, -1.0, *xv])

    # ---- (M4), (M5) 같은 설비 위 겹침 금지 ----
    for g, ops in groups.items():
        machines = inst.machines[g]
        for a, b in combinations(ops, 2):
            if a.job == b.job:
                continue  # 같은 lot의 두 공정은 (M3)으로 이미 순서가 정해짐
            ka, kb = (a.job, a.index), (b.job, b.index)
            shared = [m for m in allowed[ka] if m in allowed[kb]]
            if not shared:
                continue  # 함께 쓸 수 있는 설비가 없으면 절대 겹치지 않음 (Top-K에서 자주 생김)
            sa, sb = md.s[ka], md.s[kb]
            ai, av = dur(a)
            bi, bv = dur(b)
            y = md.col(0.0, 1.0, True)  # y[a,b] = 1 이면 a가 먼저
            if len(machines) == 1:
                # 설비가 한 대뿐이면 두 공정은 항상 같은 설비: z = 1 로 둔 식
                z = -1
                # s[b] - s[a] - P[a] - M*y >= -M     <=>  s[b] >= s[a] + P[a] - M(1 - y)
                md.row(-big_m, INF, [sb, sa, *ai, y], [1.0, -1.0, *av, -big_m])
                # s[a] - s[b] - P[b] + M*y >= 0      <=>  s[a] >= s[b] + P[b] - M y
                md.row(0.0, INF, [sa, sb, *bi, y], [1.0, -1.0, *bv, big_m])
            else:
                z = md.col(0.0, 1.0, True)  # z[a,b] = 1 이면 같은 설비
                # (M4) z - x[a,m] - x[b,m] >= -1, 공유 설비마다
                for m in shared:
                    md.row(-1.0, INF, [z, md.x[(*ka, m)], md.x[(*kb, m)]], [1.0, -1.0, -1.0])
                # (M5a) s[b] - s[a] - P[a] - M*y - M*z >= -2M
                #       <=> s[b] >= s[a] + P[a] - M(1 - y) - M(1 - z)
                md.row(-2 * big_m, INF, [sb, sa, *ai, y, z], [1.0, -1.0, *av, -big_m, -big_m])
                # (M5b) s[a] - s[b] - P[b] + M*y - M*z >= -M
                #       <=> s[a] >= s[b] + P[b] - M y - M(1 - z)
                md.row(-big_m, INF, [sa, sb, *bi, y, z], [1.0, -1.0, *bv, big_m, -big_m])
            md.pairs[(ka, kb)] = (y, z)

    # 시작해를 열 값으로 펼침. Top-K처럼 시작해가 허용 설비 밖이면 None (솔버가 빈손으로 시작)
    if warm_start is not None:
        md.warm = _warm_vector(inst, warm_start, groups, md, symmetric=candidates is None)
    return md


def canonical_rename(inst: Instance, sched: Schedule, groups) -> dict[str, str]:
    """같은 속도 group의 설비 이름을 "처음 쓰인 순서"대로 다시 붙입니다.

    대칭 제거(k번째 공정은 설비 0..k만)를 만족하지 않는 시작해도, 이름만 바꾸면
    같은 makespan의 해가 되면서 조건을 만족합니다. k번째 공정까지 쓰인 설비는
    많아야 k+1대이기 때문입니다. 속도가 다른 group은 이름을 바꾸면 처리시간이
    달라지므로 그대로 둡니다.
    """
    by_op = {(a.job, a.op_index): a for a in sched.assignments}
    rename: dict[str, str] = {}
    for g, ops in groups.items():
        machines = inst.machines[g]
        if not inst.identical(g):
            rename.update({m: m for m in machines})
            continue
        mapping: dict[str, str] = {}
        for op in ops:  # group_ops 순서 = 대칭 제거의 k 순서
            orig = by_op[(op.job, op.index)].machine
            if orig not in mapping:
                mapping[orig] = machines[len(mapping)]
        rename.update(mapping)
    return rename


def _warm_vector(inst: Instance, sched: Schedule, groups, md: Model, symmetric: bool) -> list[float] | None:
    """스케줄을 모델의 열 값 벡터로 바꿉니다 (솔버의 첫 해).

    스케줄이 모델이 허용하지 않는 설비를 쓰면 None을 돌려주고, 그러면 솔버는
    시작해 없이 풉니다. y는 시작 시각 순서로, z는 같은 설비인지로 채웁니다.
    """
    by_op = {(a.job, a.op_index): a for a in sched.assignments}
    rename = canonical_rename(inst, sched, groups) if symmetric else {}
    col = [0.0] * len(md.lb)
    col[md.cmax] = sched.makespan
    for k, c in md.s.items():
        col[c] = by_op[k].start
        if (*k, rename.get(by_op[k].machine, by_op[k].machine)) not in md.x:
            return None
    for (job, idx, m), c in md.x.items():
        a = by_op[(job, idx)]
        col[c] = 1.0 if rename.get(a.machine, a.machine) == m else 0.0
    for (ka, kb), (y, z) in md.pairs.items():
        a, b = by_op[ka], by_op[kb]
        # 시작 시각이 같으면 (job, idx)로 순서를 정해 y가 항상 하나로 정해지게 함
        col[y] = 1.0 if (a.start, ka) < (b.start, kb) else 0.0
        if z >= 0:
            col[z] = 1.0 if a.machine == b.machine else 0.0
    return col


def schedule_from_sequence(inst: Instance, machine_of: dict, order_key: dict, method: str) -> Schedule:
    """설비 배정과 설비별 공정 순서만으로 정확한 시작 시각을 다시 계산합니다 (docs 5절).

    각 공정의 시작 = max(같은 설비 앞 공정의 종료, 같은 lot 앞 공정의 종료).
    솔버 해의 반올림 오차가 사라지고, 결과는 원래 해보다 길어지지 않습니다.

    machine_of: (job, idx) -> 설비
    order_key:  (job, idx) -> 정렬 키 (보통 솔버가 준 시작 시각). 설비마다 이 순서로 처리.
    """
    ops = {(op.job, op.index): op for j in inst.jobs for op in j.ops}
    # 설비별 대기열: 그 설비에 배정된 공정을 order_key 순으로
    queues: dict[str, list] = {}
    for k, m in machine_of.items():
        queues.setdefault(m, []).append(k)
    for m in queues:
        queues[m].sort(key=lambda k: order_key[k])
    pos = {m: 0 for m in queues}  # 설비별로 다음에 처리할 대기열 위치
    machine_free = {m: 0.0 for m in queues}  # 설비가 비는 시각
    next_op = {j.id: 0 for j in inst.jobs}  # lot별로 다음에 처리할 공정 번호
    job_free = {j.id: 0.0 for j in inst.jobs}  # lot의 앞 공정이 끝나는 시각
    out: list[Assignment] = []
    remaining = len(ops)
    # 설비들을 돌면서, 대기열 맨 앞 공정의 lot 앞 공정이 끝났으면 처리.
    # 한 바퀴 돌았는데 아무것도 못 했으면 순서가 서로를 기다리는 교착 상태(솔버 해가 틀린 경우).
    while remaining:
        progressed = False
        for m, seq in queues.items():
            while pos[m] < len(seq):
                job, idx = seq[pos[m]]
                if next_op[job] != idx:
                    break  # 같은 lot의 앞 공정을 아직 처리하지 않음: 기다림
                op = ops[(job, idx)]
                start = max(machine_free[m], job_free[job])
                end = start + inst.proc(op, m)
                out.append(Assignment(job, idx, m, start, end))
                machine_free[m] = job_free[job] = end
                next_op[job] += 1
                pos[m] += 1
                remaining -= 1
                progressed = True
        if not progressed:
            raise RuntimeError("machine sequences deadlock; the order is not consistent")
    return Schedule(inst.name, method, out)


def _result(inst, md, col, solver, status, bound, secs) -> SolveResult:
    """솔버의 열 값 col에서 SolveResult를 만듭니다 (MILP 솔버 공통)."""
    # x > 0.5 인 설비가 배정된 설비 (정수 변수지만 솔버 값은 0.9999 같은 실수일 수 있음)
    machine_of = {(job, idx): m for (job, idx, m), c in md.x.items() if col[c] > 0.5}
    # 설비 위 순서는 솔버의 시작 시각 순. 소수 6자리로 반올림해 작은 오차로 순서가 뒤집히지 않게 함
    order_key = {k: (round(col[c], 6), k) for k, c in md.s.items()}
    sched = schedule_from_sequence(inst, machine_of, order_key, solver)
    ms = sched.makespan
    # 하한은 솔버 하한과 간단한 하한 중 큰 값. 단, 다시 계산한 makespan보다 클 수는 없음
    bound = min(max(bound, md.simple_lb), ms)
    if bound >= ms - 1e-6:
        status = "optimal"  # 시간 제한에 걸렸어도 하한이 해와 같으면 최적이 증명된 것
    return SolveResult(
        schedule=sched,
        solver=solver,
        status=status,
        makespan=ms,
        bound=bound,
        gap_pct=100 * (ms - bound) / ms if ms else 0.0,
        seconds=secs,
        n_vars=len(md.lb),
        n_rows=len(md.rows),
    )


def solve_highs(inst: Instance, md: Model, time_limit: float = 60.0, threads: int = 1) -> SolveResult:
    """Model을 HiGHS로 풉니다. 결과 재현을 위해 random_seed를 고정합니다."""
    import highspy

    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    h.setOptionValue("time_limit", float(time_limit))
    h.setOptionValue("threads", int(threads))
    h.setOptionValue("random_seed", 0)
    inf = highspy.kHighsInf
    # 열: 목적계수는 C 열만 1 (min C), 나머지는 0
    for i, (lo, hi) in enumerate(zip(md.lb, md.ub)):
        h.addCol(1.0 if i == md.cmax else 0.0, lo, hi, 0, [], [])
        if md.integer[i]:
            h.changeColIntegrality(i, highspy.HighsVarType.kInteger)
    # 행: lo <= a·v <= hi
    for lo, hi, idx, val in md.rows:
        h.addRow(lo, inf if hi == INF else hi, len(idx), idx, val)
    # 시작해를 첫 해로 넣음
    if md.warm is not None:
        sol = highspy.HighsSolution()
        sol.col_value = md.warm
        h.setSolution(sol)

    t0 = time.perf_counter()
    h.run()
    secs = time.perf_counter() - t0
    info = h.getInfo()
    if info.primal_solution_status == 0:
        raise RuntimeError(f"HiGHS found no feasible solution: {h.modelStatusToString(h.getModelStatus())}")
    status = "optimal" if h.getModelStatus() == highspy.HighsModelStatus.kOptimal else "time_limit"
    # mip_dual_bound = 분기 한정에서 증명한 목적함수 하한
    return _result(inst, md, list(h.getSolution().col_value), "HiGHS", status, info.mip_dual_bound, secs)


def solve_ortools_mip(
    inst: Instance, md: Model, time_limit: float = 60.0, threads: int = 1, backend: str = "SCIP"
) -> SolveResult:
    """같은 Model을 OR-Tools의 MIP 인터페이스(pywraplp)로 풉니다. 기본 백엔드는 SCIP."""
    from ortools.linear_solver import pywraplp

    solver = pywraplp.Solver.CreateSolver(backend)
    if solver is None:
        raise RuntimeError(f"OR-Tools backend {backend} not available")
    solver.SetTimeLimit(int(time_limit * 1000))  # 밀리초 단위
    solver.SetNumThreads(int(threads))
    # 열 -> 정수 또는 연속 변수
    v = [
        solver.IntVar(lo, hi, "") if integer else solver.NumVar(lo, hi, "")
        for lo, hi, integer in zip(md.lb, md.ub, md.integer)
    ]
    # 행 -> 범위 제약 lo <= a·v <= hi
    for lo, hi, idx, val in md.rows:
        ct = solver.Constraint(lo, solver.infinity() if hi == INF else hi)
        for i, a in zip(idx, val):
            ct.SetCoefficient(v[i], a)
    solver.Minimize(v[md.cmax])
    if md.warm is not None:
        solver.SetHint(v, md.warm)  # 시작해 힌트

    t0 = time.perf_counter()
    code = solver.Solve()
    secs = time.perf_counter() - t0
    if code not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
        raise RuntimeError(f"OR-Tools {backend} found no feasible solution (code {code})")
    col = [var.solution_value() for var in v]
    status = "optimal" if code == pywraplp.Solver.OPTIMAL else "time_limit"
    bound = solver.Objective().BestBound()
    return _result(inst, md, col, f"OR-Tools {backend}", status, bound, secs)
