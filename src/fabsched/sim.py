"""공정을 하나씩 쌓아 스케줄을 만드는 빌더. 학습 실험(03~06)이 함께 씁니다.

``SerialSim``은 결정 하나에 공정 하나를 배정합니다.

    1. lot 하나를 고르고
    2. 그 lot의 다음 공정을 처리할 설비를 고르면
    3. 공정은 lot과 설비가 허락하는 가장 이른 시각에 시작합니다
       (설비의 마지막 작업 뒤에 붙이는 semi-active 스케줄).

``dispatch``의 이벤트 시뮬레이션과 달리, 아직 바쁜 설비도 고를 수 있습니다.
설비 속도가 다를 때 이것이 중요합니다. 느린 설비에서 바로 시작하는 것보다
빠른 설비를 조금 기다리는 편이 더 일찍 끝날 수 있기 때문입니다.

후보 lot은 non-delay 아이디어를 따릅니다. t*는 남은 공정 중 어떤 것이든 시작할 수
있는 가장 이른 시각이고, 후보는 t*에 시작할 수 있는 lot들입니다. 학습한 정책과
아래의 규칙은 이 후보 중에서 고릅니다.

수식으로 (o = lot j의 다음 공정)
    est(j, m) = max(ready[j], free[m])           시작 가능 시각
    eft(j, m) = est(j, m) + p[o, m]              종료 시각
    t* = min_j min_m est(j, m)
    후보 = { j : min_m est(j, m) <= t* }
"""

from __future__ import annotations

from collections.abc import Callable

from .instance import Instance, Operation
from .schedule import Assignment, Schedule

EPS = 1e-9


class SerialSim:
    """한 인스턴스의 스케줄을 공정 하나씩 쌓아 가는 상태 기계."""

    def __init__(self, inst: Instance):
        if inst.downtime:
            raise NotImplementedError("SerialSim does not model PM or breakdowns; use dispatch()")
        self.inst = inst
        self.jobs = inst.jobs
        self.n = len(inst.jobs)
        self.next_idx = [0] * self.n  # lot별 다음에 배정할 공정 번호
        self.ready = [j.release for j in inst.jobs]  # lot별로 다음 공정을 시작할 수 있는 시각
        self.free = {m: 0.0 for ms in inst.machines.values() for m in ms}  # 설비가 비는 시각
        self.machine_order = {m: i for ms in inst.machines.values() for i, m in enumerate(ms)}  # 동률 처리용
        # suffix_work[j][i] = lot j의 i번째 공정부터 끝까지 처리시간 합 (남은 작업량, MWKR 등에 사용)
        self.suffix_work = [
            [sum(op.proc_time for op in j.ops[i:]) for i in range(len(j.ops))] + [0.0] for j in inst.jobs
        ]
        self.total_ops = inst.n_ops
        self.done_ops = 0
        self.assignments: list[Assignment] = []
        # 학습 특징량을 정규화할 때 쓰는 평균값 (0으로 나누지 않게 하한을 둠)
        self.mean_proc = max(sum(op.proc_time for j in inst.jobs for op in j.ops) / max(self.total_ops, 1), 1e-9)
        self.mean_job_work = max(sum(j.total_work for j in inst.jobs) / max(self.n, 1), 1e-9)

    # --- 상태 조회 --------------------------------------------------------
    def done(self) -> bool:
        """모든 공정을 배정했으면 True."""
        return self.done_ops == self.total_ops

    def op(self, j: int) -> Operation | None:
        """lot j의 다음 공정 (끝났으면 None)."""
        ops = self.jobs[j].ops
        return ops[self.next_idx[j]] if self.next_idx[j] < len(ops) else None

    def machines(self, j: int) -> list[str]:
        """lot j의 다음 공정을 처리할 수 있는 설비들."""
        return self.inst.machines[self.op(j).toolgroup]

    def est(self, j: int, m: str) -> float:
        """lot j의 다음 공정을 설비 m에서 시작할 수 있는 시각 = max(lot 준비, 설비 비는 시각)."""
        return max(self.ready[j], self.free[m])

    def eft(self, j: int, m: str) -> float:
        """설비 m에서 했을 때 끝나는 시각."""
        return self.est(j, m) + self.inst.proc(self.op(j), m)

    def lot_est(self, j: int) -> float:
        """lot j가 어느 설비로든 시작할 수 있는 가장 이른 시각."""
        return min(self.est(j, m) for m in self.machines(j))

    def open_lots(self) -> list[int]:
        """아직 공정이 남은 lot들."""
        return [j for j in range(self.n) if self.next_idx[j] < len(self.jobs[j].ops)]

    def t_star(self) -> float:
        """t*: 남은 공정 중 가장 이른 시작 가능 시각."""
        return min(self.lot_est(j) for j in self.open_lots())

    def candidates(self) -> list[int]:
        """t*에 시작할 수 있는 lot들 (정책이 고를 행동 집합)."""
        lots = self.open_lots()
        est = {j: self.lot_est(j) for j in lots}
        t = min(est.values())
        return [j for j in lots if est[j] <= t + EPS]

    def queue_work(self, t: float) -> dict[str, float]:
        """group별 대기 작업량: 다음 공정이 그 group이고 t까지 준비된 lot들의 처리시간 합.
        WINQ(다음 group의 대기량) 계산에 씁니다."""
        q = {g: 0.0 for g in self.inst.machines}
        for j in self.open_lots():
            if self.ready[j] <= t + EPS:
                op = self.op(j)
                q[op.toolgroup] += op.proc_time
        return q

    def best_machine(self, j: int) -> str:
        """기본 설비 선택: 가장 빨리 끝나는 설비, 같으면 더 빨리 시작하는 설비, 그다음 설비 순서."""
        return min(self.machines(j), key=lambda m: (self.eft(j, m), self.est(j, m), self.machine_order[m]))

    # --- 행동 -------------------------------------------------------------
    def step(self, j: int, m: str) -> float:
        """lot j의 다음 공정을 설비 m에 배정하고 그 종료 시각을 돌려줍니다."""
        op = self.op(j)
        if m not in self.inst.machines[op.toolgroup]:
            raise ValueError(f"machine {m} cannot run job {j} op {op.index}")
        start = self.est(j, m)
        end = start + self.inst.proc(op, m)
        self.assignments.append(Assignment(j, op.index, m, start, end))
        self.ready[j] = end  # lot의 다음 공정은 이 공정이 끝난 뒤
        self.free[m] = start + self.inst.occupy(op, m)  # cascading 설비에서는 end보다 일찍 빔
        self.next_idx[j] += 1
        self.done_ops += 1
        return end

    def makespan(self) -> float:
        """지금까지 배정한 공정 중 가장 늦은 종료 시각."""
        return max((a.end for a in self.assignments), default=0.0)

    def schedule(self, method: str) -> Schedule:
        """지금까지의 배정을 Schedule로 꺼냅니다."""
        return Schedule(self.inst.name, method, list(self.assignments))


# 빌더용 lot 규칙: key(sim, job, t*, queue_work)가 가장 작은 lot을 고릅니다.
# 키의 뒷부분 (ready[j], j)는 동률일 때 먼저 준비된 lot, 그다음 번호순으로 정하기 위함.
LotKey = Callable[[SerialSim, int, float, dict], tuple]


def _winq(sim: SerialSim, j: int, q: dict) -> float:
    """WINQ: lot j의 "다음다음" 공정이 갈 group의 대기 작업량을 설비 수로 나눈 값."""
    ops = sim.jobs[j].ops
    k = sim.next_idx[j] + 1
    if k >= len(ops):
        return 0.0
    g = ops[k].toolgroup
    return q[g] / len(sim.inst.machines[g])


def _next_pt(sim: SerialSim, j: int) -> float:
    """NPT: lot j의 그다음 공정 처리시간 (없으면 0)."""
    ops = sim.jobs[j].ops
    k = sim.next_idx[j] + 1
    return ops[k].proc_time if k < len(ops) else 0.0


# 큰 값을 먼저 고르는 규칙(LPT, MWKR 등)은 부호를 뒤집어 "작을수록 먼저"로 통일
LOT_RULES: dict[str, LotKey] = {
    "FIFO": lambda s, j, t, q: (s.ready[j], j),  # 먼저 준비된 lot
    "SPT": lambda s, j, t, q: (s.op(j).proc_time, s.ready[j], j),  # 처리시간 짧은 것
    "LPT": lambda s, j, t, q: (-s.op(j).proc_time, s.ready[j], j),  # 처리시간 긴 것
    "MWKR": lambda s, j, t, q: (-s.suffix_work[j][s.next_idx[j]], s.ready[j], j),  # 남은 작업 많은 것
    "LWKR": lambda s, j, t, q: (s.suffix_work[j][s.next_idx[j]], s.ready[j], j),  # 남은 작업 적은 것
    "MOR": lambda s, j, t, q: (-(len(s.jobs[j].ops) - s.next_idx[j]), s.ready[j], j),  # 남은 공정 수 많은 것
    # 합성 규칙
    "PT/TWKR": lambda s, j, t, q: (s.op(j).proc_time / max(s.suffix_work[j][s.next_idx[j]], 1e-9), s.ready[j], j),
    "MWKR-PT": lambda s, j, t, q: (-(s.suffix_work[j][s.next_idx[j]] - s.op(j).proc_time), s.ready[j], j),
    "PT+WINQ": lambda s, j, t, q: (s.op(j).proc_time + _winq(s, j, q), s.ready[j], j),
    "2PT+WINQ+NPT": lambda s, j, t, q: (2 * s.op(j).proc_time + _winq(s, j, q) + _next_pt(s, j), s.ready[j], j),
}


def pick_lot(sim: SerialSim, rule: str, cands: list[int] | None = None) -> int:
    """후보 lot 중 규칙 ``rule``이 고르는 lot."""
    cands = cands if cands is not None else sim.candidates()
    t = sim.t_star()
    q = sim.queue_work(t)
    key = LOT_RULES[rule]
    return min(cands, key=lambda j: key(sim, j, t, q))


def run_rule(inst: Instance, rule: str, machine_policy: Callable[[SerialSim, int], str] | None = None) -> Schedule:
    """lot 규칙과 "가장 빨리 끝나는 설비"(또는 ``machine_policy``)로 스케줄 전체를 만듭니다."""
    sim = SerialSim(inst)
    while not sim.done():
        j = pick_lot(sim, rule)
        m = machine_policy(sim, j) if machine_policy else sim.best_machine(j)
        sim.step(j, m)
    return sim.schedule(f"serial:{rule}")
