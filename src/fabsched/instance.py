"""모든 실험이 함께 쓰는 FJSP 인스턴스 모델.

인스턴스는 lot(= job)의 집합입니다. lot은 자기 제품의 route, 즉 순서가 정해진
공정 목록을 따릅니다. 공정은 자기 tool group(같은 일을 하는 설비 묶음) 안의
설비 한 대에서 처리돼야 합니다.

기본은 group 안 설비가 모두 같은 처리시간을 갖는 것이고, 이것이 SMT2020 fab의
정적인 핵심입니다. 설비별 시간 계수(``speed``)를 주면 group 안 설비의 속도가
달라져 "어느 설비를 고르느냐"가 중요해집니다 (실험 03부터 사용).

SMT2020 시뮬레이션(실험 01)에서는 배치, 투입 시각, 납기, cascading 설비,
PM·고장까지 이 모델로 표현합니다. 정확한 솔버(MILP, CP-SAT)는 그중 일부를
표현하지 못하므로 ``require_plain``으로 거절합니다.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Operation:
    """lot route 위의 공정 하나."""

    job: int  # 소속 lot 번호
    index: int  # lot route 안에서의 위치 (0부터)
    toolgroup: str  # 처리할 수 있는 설비 묶음
    proc_time: float  # lot 하나당 처리시간(분). 배치 공정이면 배치 하나 전체의 시간
    step_id: str = ""  # 원본 route의 step 이름 (추적용)
    # 배치 공정: 같은 제품·같은 step의 lot을 batch_max개까지 한 설비에서 함께 처리하고,
    # 배치 전체가 proc_time 걸립니다. batch_min은 lot이 더 올 수 있을 때 디스패처가
    # 배치를 시작하는 최소 크기입니다. 1/1이면 보통의 단일 lot 공정.
    batch_min: int = 1
    batch_max: int = 1
    # Cascading 설비: 설비는 occupy_time 뒤에 다음 lot을 받을 수 있지만,
    # 이 lot은 proc_time 뒤에 끝납니다. None이면 proc_time 동안 설비를 점유.
    occupy_time: float | None = None

    @property
    def is_batch(self) -> bool:
        """여러 lot을 함께 처리할 수 있는 배치 공정인지."""
        return self.batch_max > 1

    @property
    def occupy(self) -> float:
        """설비를 점유하는 시간 (기본 속도 기준)."""
        return self.proc_time if self.occupy_time is None else self.occupy_time


@dataclass(frozen=True)
class Downtime:
    """tool group의 모든 설비에 반복해서 일어나는 정지 이벤트 (PM 또는 고장).

    설비마다 따로 시간축을 갖습니다. ``kind``:

    - "calendar" (시간 기준 PM): 시각 0에서 ``first``분 뒤 처음 도래하고,
      이후에는 직전 "예정" 도래 시각에서 ``every``분마다 도래.
    - "failure" (고장): ``first``분 뒤 처음 고장, 이후에는 수리가 끝날 때마다
      ``every``분(고장까지 시간) 뒤 다시 고장.
    - "wafers" (카운터 기준 PM): 설비가 웨이퍼를 ``first``장 처리하면 도래,
      이후 ``every``장마다 도래.

    ``every_dist``/``first_dist``는 "constant" 또는 "exponential"(평균 = 그 값),
    수리 시간은 "constant", "uniform"(평균 ± offset), "exponential" 중 하나이며 단위는 분.
    도래한 이벤트는 설비의 현재 작업이 끝날 때까지 기다리고(선점 없음),
    여러 이벤트가 겹쳐 도래하면 차례로 수행합니다."""

    name: str
    toolgroup: str
    kind: str  # "calendar", "failure", "wafers"
    every: float  # 주기 (분 또는 웨이퍼 수)
    first: float  # 첫 도래 (분 또는 웨이퍼 수)
    repair_mean: float  # 수리(정지) 시간 평균, 분
    repair_offset: float = 0.0
    repair_dist: str = "constant"
    every_dist: str = "constant"
    first_dist: str = "constant"


@dataclass
class Job:
    """lot 하나: 제품, route(공정 목록), 투입 시각, 납기, 우선순위."""

    id: int
    product: str
    ops: list[Operation]
    release: float = 0.0  # 첫 공정을 시작할 수 있는 가장 이른 시각 (분)
    due: float | None = None  # 납기 (분). None = 납기 없음
    priority: int = 0  # 클수록 급함 (SMT2020: regular 10, hot 20, super hot 30)
    lot_type: str = ""

    @property
    def total_work(self) -> float:
        """route 전체 처리시간 합 (기본 속도 기준). MWKR 같은 규칙이 씁니다."""
        return sum(op.proc_time for op in self.ops)


@dataclass
class Instance:
    """스케줄링 문제 하나: lot 목록 + tool group별 설비 목록 (+ 선택 항목)."""

    name: str
    jobs: list[Job]
    machines: dict[str, list[str]]  # tool group -> 설비 id 목록
    meta: dict = field(default_factory=dict)
    # 설비 id -> 시간 계수. 그 설비의 처리시간 = proc_time * 계수 (0.1분 단위로 반올림).
    # 없는 설비는 계수 1.0.
    speed: dict[str, float] = field(default_factory=dict)
    # PM과 고장. ``dispatch``가 ``downtime_seed``로 만든 난수열로 시뮬레이션합니다.
    # 설비·이벤트마다 난수열이 따로라서 어떤 규칙을 쓰든 같은 난수를 봅니다 (공정한 비교).
    # 카운터 PM은 lot 하나를 ``wafers_per_lot``장으로 셉니다.
    downtime: list[Downtime] = field(default_factory=list)
    downtime_seed: int = 0
    wafers_per_lot: int = 25

    def __post_init__(self) -> None:
        """만들 때 입력이 앞뒤가 맞는지 확인합니다 (모르는 group, 음수 시간, 배치 크기 등)."""
        for job in self.jobs:
            for op in job.ops:
                if op.toolgroup not in self.machines:
                    raise ValueError(
                        f"job {job.id} op {op.index}: unknown tool group {op.toolgroup!r}"
                    )
                if not self.machines[op.toolgroup]:
                    raise ValueError(f"tool group {op.toolgroup!r} has no machines")
                if op.proc_time < 0:
                    raise ValueError(f"job {job.id} op {op.index}: negative processing time")
                if not 1 <= op.batch_min <= op.batch_max:
                    raise ValueError(f"job {job.id} op {op.index}: need 1 <= batch_min <= batch_max")
                if op.occupy_time is not None and not 0 <= op.occupy_time <= op.proc_time:
                    raise ValueError(f"job {job.id} op {op.index}: need 0 <= occupy_time <= proc_time")
        for d in self.downtime:
            if d.toolgroup not in self.machines:
                raise ValueError(f"downtime {d.name}: unknown tool group {d.toolgroup!r}")
            if d.kind not in ("calendar", "failure", "wafers") or d.every <= 0 or d.first < 0 or d.repair_mean < 0:
                raise ValueError(f"downtime {d.name}: bad kind or values")

    def batch_key(self, job: int, op: Operation) -> tuple[str, str, str]:
        """같은 키를 가진 lot끼리만 한 배치가 될 수 있습니다
        (SMT2020 기준: 같은 제품, 같은 step)."""
        return (self.jobs[job].product, op.step_id or str(op.index), op.toolgroup)

    def eligible(self, op: Operation) -> list[str]:
        """공정을 처리할 수 있는 설비 목록 (= tool group의 설비 전체)."""
        return self.machines[op.toolgroup]

    def proc(self, op: Operation, machine: str) -> float:
        """``op``를 ``machine``에서 처리하는 시간 p[o,m]. 수식에서 쓰는 처리시간이 이것입니다."""
        f = self.speed.get(machine, 1.0)
        return op.proc_time if f == 1.0 else round(op.proc_time * f, 1)

    def occupy(self, op: Operation, machine: str) -> float:
        """``op``가 ``machine``을 붙잡는 시간 (cascading 설비에서는 ``proc``보다 짧음)."""
        if op.occupy_time is None:
            return self.proc(op, machine)
        f = self.speed.get(machine, 1.0)
        return op.occupy_time if f == 1.0 else round(op.occupy_time * f, 1)

    def min_proc(self, op: Operation) -> float:
        """가장 빠른 설비에서의 처리시간 (하한 계산용)."""
        return min(self.proc(op, m) for m in self.machines[op.toolgroup])

    def min_occupy(self, op: Operation) -> float:
        """가장 빠른 설비에서의 점유시간 (하한 계산용)."""
        return min(self.occupy(op, m) for m in self.machines[op.toolgroup])

    def identical(self, group: str) -> bool:
        """group의 모든 설비 속도가 같으면 True. MILP·CP-SAT의 대칭 제거 조건입니다."""
        return len({self.speed.get(m, 1.0) for m in self.machines[group]}) == 1

    def require_plain(self, method: str) -> None:
        """``method``가 표현하지 못하는 요소가 있으면 예외를 냅니다.

        배치, 투입 시각, cascading 설비, PM·고장은 ``dispatch``(그리고 투입 시각은
        ``SerialSim``)만 다룹니다. 정확한 솔버에 이런 인스턴스를 넣으면 틀린 "최적"을
        내게 되므로 처음부터 막습니다."""
        if any(op.is_batch for j in self.jobs for op in j.ops):
            raise NotImplementedError(f"{method} does not model batch operations; build with batching=False")
        if any(j.release > 0 for j in self.jobs):
            raise NotImplementedError(f"{method} does not model release times; build with releases=False")
        if any(op.occupy_time is not None and op.occupy_time != op.proc_time for j in self.jobs for op in j.ops):
            raise NotImplementedError(f"{method} does not model cascading tools; build with cascading=False")
        if self.downtime:
            raise NotImplementedError(f"{method} does not model PM or breakdowns; build with downtime=None")
        # 납기와 우선순위는 실행 가능성을 바꾸지 않으므로 허용합니다
        # (makespan 솔버는 그냥 무시합니다).

    @property
    def n_ops(self) -> int:
        """전체 공정 수 (문제 크기의 기준)."""
        return sum(len(j.ops) for j in self.jobs)

    @property
    def used_toolgroups(self) -> list[str]:
        """lot들이 실제로 쓰는 tool group 목록."""
        return sorted({op.toolgroup for j in self.jobs for op in j.ops})

    def summary(self) -> dict:
        """결과 표에 넣을 인스턴스 크기 요약."""
        return {
            "name": self.name,
            "jobs": len(self.jobs),
            "operations": self.n_ops,
            "toolgroups_used": len(self.used_toolgroups),
            "machines_used": sum(len(self.machines[g]) for g in self.used_toolgroups),
        }

    def to_json(self, path: str | Path) -> None:
        """인스턴스를 JSON 파일로 저장 (벤치마크 고정용)."""
        data = {
            "name": self.name,
            "meta": self.meta,
            "machines": self.machines,
            "speed": self.speed,
            "downtime": [asdict(d) for d in self.downtime],
            "downtime_seed": self.downtime_seed,
            "wafers_per_lot": self.wafers_per_lot,
            "jobs": [
                {
                    "id": j.id, "product": j.product, "release": j.release, "due": j.due,
                    "priority": j.priority, "lot_type": j.lot_type, "ops": [asdict(op) for op in j.ops],
                }
                for j in self.jobs
            ],
        }
        Path(path).write_text(json.dumps(data, indent=1, ensure_ascii=False))

    @classmethod
    def from_json(cls, path: str | Path) -> "Instance":
        """``to_json``으로 저장한 파일을 읽습니다. 예전 파일에 없는 항목은 기본값으로 채웁니다."""
        data = json.loads(Path(path).read_text())
        jobs = [
            Job(
                j["id"], j["product"], [Operation(**op) for op in j["ops"]], j.get("release", 0.0),
                j.get("due"), j.get("priority", 0), j.get("lot_type", ""),
            )
            for j in data["jobs"]
        ]
        return cls(
            data["name"], jobs, data["machines"], data.get("meta", {}), data.get("speed", {}),
            [Downtime(**d) for d in data.get("downtime", [])], data.get("downtime_seed", 0),
            data.get("wafers_per_lot", 25),
        )


def makespan_lower_bound(inst: Instance) -> float:
    """간단하지만 항상 성립하는 makespan 하한 LB (docs/formulations.md 4절).

    LB = max(job 하한, group 하한)

    - job 하한: lot 하나의 투입 시각 + route 처리시간 합. lot 안 공정은 겹칠 수 없으므로
      어떤 스케줄도 이보다 빨리 끝나지 못합니다.
    - group 하한: group의 첫 투입 시각 + (group 전체 작업량 / 설비 수).
      설비들이 쉬지 않고 똑같이 나눠 일해도 이만큼은 걸립니다.

    공정마다 가장 빠른 설비의 시간을 쓰므로 설비 속도가 달라도 성립합니다.
    배치 공정은 꽉 찬 배치를 가정해 lot당 시간을 1/batch_max로 세고,
    cascading 공정은 설비 점유시간으로 셉니다.
    """
    # job 하한: max_j ( r_j + sum_o min_m p[o,m] )
    job_bound = max((j.release + sum(inst.min_proc(op) for op in j.ops) for j in inst.jobs), default=0.0)
    load: dict[str, float] = {}  # group -> 작업량 합
    first: dict[str, float] = {}  # group -> 그 group을 쓰는 lot 중 가장 이른 투입 시각
    for j in inst.jobs:
        for op in j.ops:
            load[op.toolgroup] = load.get(op.toolgroup, 0.0) + inst.min_occupy(op) / op.batch_max
            first[op.toolgroup] = min(first.get(op.toolgroup, j.release), j.release)
    # group 하한: max_g ( first_g + load_g / |M_g| )
    group_bound = max(
        (first[g] + load[g] / len(inst.machines[g]) for g in load), default=0.0
    )
    return max(job_bound, group_bound)
