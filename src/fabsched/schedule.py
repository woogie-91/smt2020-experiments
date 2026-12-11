"""스케줄 표현과 실행 가능성 검사기. 모든 방법(규칙, 솔버, 학습)이 같은 형식을 씁니다.

스케줄은 "공정마다 어느 설비에서 언제 시작해 언제 끝났는가"의 목록입니다.
``Schedule.validate``가 FJSP 제약을 하나도 어기지 않는지 확인하므로, 실험마다
새로 만든 방법이 틀린 해를 내면 여기서 바로 걸립니다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .instance import Instance

EPS = 1e-6  # 부동소수 비교 허용 오차


@dataclass(frozen=True)
class Assignment:
    """공정 하나의 배정: lot ``job``의 ``op_index``번째 공정을 ``machine``에서 [start, end)."""

    job: int
    op_index: int
    machine: str
    start: float
    end: float
    batch: int = -1  # 같은 batch 번호(>= 0)를 가진 배정들은 한 배치로 함께 처리됨. -1 = 배치 아님


@dataclass
class Schedule:
    """한 인스턴스에 대한 전체 스케줄."""

    instance_name: str
    method: str  # 이 스케줄을 만든 방법 이름 (결과 표에 표시)
    assignments: list[Assignment]
    # 설비가 멈춘 구간 (설비, 시작, 끝, 이벤트 이름): PM과 고장. 디스패칭 시뮬레이션만 채웁니다.
    downtime: list[tuple[str, float, float, str]] = field(default_factory=list)

    @property
    def makespan(self) -> float:
        """가장 늦게 끝나는 공정의 종료 시각."""
        return max((a.end for a in self.assignments), default=0.0)

    def validate(self, inst: Instance) -> None:
        """스케줄이 FJSP 제약을 하나라도 어기면 ValueError를 냅니다.

        검사 항목
          1. 모든 공정이 정확히 한 번씩 배정됨
          2. 공정은 자기 tool group의 설비에서, 그 설비의 처리시간만큼 실행됨
          3. lot 안 공정 순서: 앞 공정이 끝나야 다음 공정 시작 (첫 공정은 투입 시각 이후)
          4. 배치: 같은 설비·시각, batch_max 이하, 같은 제품·같은 step
          5. 설비 위에서 점유 구간끼리, 그리고 설비 정지 구간과 겹치지 않음
        """
        # 1. 누락, 중복, 모르는 공정
        by_op = {(a.job, a.op_index): a for a in self.assignments}
        expected = {(j.id, op.index) for j in inst.jobs for op in j.ops}
        missing = expected - by_op.keys()
        if missing:
            raise ValueError(f"{len(missing)} operations not scheduled, e.g. {sorted(missing)[:3]}")
        extra = by_op.keys() - expected
        if extra:
            raise ValueError(f"unknown operations scheduled: {sorted(extra)[:3]}")
        if len(by_op) != len(self.assignments):
            raise ValueError("an operation is scheduled more than once")

        # 2, 3. 설비 자격, 처리시간, lot 안 순서
        for job in inst.jobs:
            prev_end = job.release  # 첫 공정은 lot 투입 시각 전에 시작할 수 없음
            for op in job.ops:
                a = by_op[(job.id, op.index)]
                if a.machine not in inst.eligible(op):
                    raise ValueError(f"job {job.id} op {op.index} on ineligible machine {a.machine}")
                if abs((a.end - a.start) - inst.proc(op, a.machine)) > EPS:
                    raise ValueError(f"job {job.id} op {op.index} has wrong duration")
                if a.start < prev_end - EPS:
                    raise ValueError(f"job {job.id} op {op.index} starts before its predecessor ends")
                prev_end = a.end

        # 4. 배치는 설비 점유 한 번: 같은 설비·시작·끝, lot 수 batch_max 이하, 같은 배치 키
        ops = {(j.id, op.index): op for j in inst.jobs for op in j.ops}
        batches: dict[int, list[Assignment]] = {}
        for a in self.assignments:
            if a.batch >= 0:
                batches.setdefault(a.batch, []).append(a)
        for b, members in batches.items():
            first = members[0]
            if any((a.machine, a.start, a.end) != (first.machine, first.start, first.end) for a in members):
                raise ValueError(f"batch {b}: members differ in machine or time")
            op0 = ops[(first.job, first.op_index)]
            if len(members) > op0.batch_max:
                raise ValueError(f"batch {b}: {len(members)} lots exceed batch_max {op0.batch_max}")
            key = inst.batch_key(first.job, op0)
            if any(inst.batch_key(a.job, ops[(a.job, a.op_index)]) != key for a in members):
                raise ValueError(f"batch {b}: lots of different product or step")

        # 5. 설비 점유 구간은 [start, start + occupy). cascading 설비에서는
        #    lot의 [start, end)보다 짧습니다 (설비는 먼저 비고 lot은 나중에 끝남).
        per_machine: dict[str, list[tuple[float, float, Assignment]]] = {}
        seen_batches: set[int] = set()
        for a in self.assignments:
            if a.batch >= 0:
                if a.batch in seen_batches:
                    continue  # 배치는 구성원이 여럿이어도 점유는 한 번만 셈
                seen_batches.add(a.batch)
            busy_until = a.start + inst.occupy(ops[(a.job, a.op_index)], a.machine)
            per_machine.setdefault(a.machine, []).append((a.start, busy_until, a))
        # 설비가 멈춘 동안(PM, 고장)에는 어떤 lot도 처리할 수 없음
        for down in self.downtime:
            per_machine.setdefault(down[0], []).append((down[1], down[2], down))
        # 시작 시각 순으로 정렬해 이웃한 두 구간만 비교하면 겹침을 모두 찾을 수 있음
        for m, items in per_machine.items():
            items.sort(key=lambda x: x[0])
            for (_, x_end, x), (y_start, _, y) in zip(items, items[1:]):
                if y_start < x_end - EPS:
                    raise ValueError(f"machine {m} overlap: {x} and {y}")
