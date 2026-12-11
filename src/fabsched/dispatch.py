"""디스패칭 규칙 (실험 01).

non-delay 이벤트 기반 시뮬레이션입니다. 설비가 놀고 있고 그 tool group 앞에 lot이
기다리면, 규칙이 다음 lot을 고릅니다. group 안의 설비는 "그 lot을 가장 빨리
처리하는 놀고 있는 설비, 같으면 가장 오래 논 설비(그래도 같으면 번호가 작은 설비)"로
정하므로, 규칙은 *어떤 lot을 다음에 보낼지*만 결정합니다.

규칙은 우선순위 키 ``key(entry, ctx) -> tuple``이고, 키가 가장 작은 lot이 먼저 나갑니다.
단일 규칙은 lot의 속성 하나를 봅니다. 합성 규칙은 여러 속성과 fab 상태
(lot이 다음에 갈 곳에 작업이 얼마나 쌓였는지)를 함께 봅니다.

시뮬레이션 흐름
    1. 시각 t에 시작할 수 있는 것을 모두 배정 (놀고 있는 설비 x 대기 lot)
    2. 다음 이벤트 시각으로 이동: 공정 완료, lot 투입, 설비 정지·복구
    3. 그 시각의 이벤트를 처리 (완료된 lot은 다음 공정 대기열로) 후 1로

투입 시각이 있는 lot은 그 시각에 첫 대기열에 들어갑니다.

Cascading 설비 (``op.occupy_time`` < ``op.proc_time``): 설비는 ``occupy_time`` 뒤에
다음 lot을 받고, lot은 ``proc_time`` 뒤에 끝납니다.

PM과 고장 (``inst.downtime``): 도래한 이벤트는 설비가 놀고 있으면 바로, 아니면
지금 작업이 끝난 직후 설비를 멈춥니다(선점 없음). 수리 동안 멈춰 있다가 다시
lot을 받습니다. 정지 구간은 ``Schedule.downtime``으로 돌려줍니다.

배치 공정 (``op.batch_max > 1``, 예: SMT2020 확산로): 규칙이 맨 앞 lot을 고르고,
같은 배치 키(같은 제품, 같은 step)로 기다리는 lot 중 우선순위가 높은 것부터
``batch_max``개까지 채웁니다. 배치를 언제 시작할지는 ``batch_policy``가 정합니다.

- ``batch_min``보다 작은 배치는 그 키의 lot이 더 올 수 있는 동안 시작하지 않습니다.
  그 키의 남은 lot이 모두 기다리고 있으면 크기와 관계없이 시작합니다
  (아니면 그 lot들은 영원히 끝나지 않음).
- "min": ``batch_min``개 이상이면 바로 시작.
- "rate" (기본): s개가 기다리고 배치 시간이 P면, 지금 시작할 때 설비 시간 1분당
  s / P개를 처리합니다. 다음에 알려진 n번째 도착 시각 a_n까지 기다리면
  (s + n) / (P + a_n - t)개입니다 (기다리며 노는 시간 포함).
  어떤 n(최대 batch_max - s)이라도 처리율이 더 높으면 기다리고, 아니면 시작합니다.
  알려진 도착은 바로 앞 step을 처리 중인 lot과 투입 시각이 정해진 lot이므로,
  한 step 앞을 내다보는 셈입니다 (Fowler 등의 NACH와 같은 발상의 다음 도착 예측).
"""

from __future__ import annotations

import heapq
import itertools
import random
from collections.abc import Callable
from dataclasses import dataclass

from .instance import Instance, Operation
from .schedule import Assignment, Schedule


@dataclass
class QueueEntry:
    """설비 대기열에 있는 lot 하나. 규칙이 보는 속성을 미리 계산해 둡니다."""

    job: int
    op: Operation
    arrival: float  # lot이 이 tool group 대기열에 도착한 시각
    remaining_work: float  # 이 공정 + 이후 모든 공정의 처리시간 합
    remaining_ops: int  # 남은 공정 수 (이 공정 포함)
    next_proc_time: float  # 다음 공정 처리시간 (마지막 공정이면 0)
    next_toolgroup: str | None  # 다음 공정의 tool group
    tiebreak: float = 0.0  # RANDOM 규칙용 난수
    batch_key: tuple | None = None  # 배치 공정일 때만 설정
    due: float = float("inf")  # lot 납기 (inf = 없음)
    priority: int = 0  # lot 우선순위, 클수록 급함


@dataclass
class Context:
    """배정 시점에 규칙이 읽을 수 있는 fab 상태."""

    t: float  # 현재 시각
    queue_work: dict[str, float]  # tool group별 대기 중인 처리시간 합
    n_machines: dict[str, int]  # tool group별 설비 수
    mean_proc_time: float  # 인스턴스 상수: 합성 규칙에서 속성의 단위를 맞추는 데 사용
    mean_job_work: float

    def winq(self, entry: QueueEntry) -> float:
        """WINQ (Work In Next Queue): 다음 tool group의 대기 작업량 / 그 group 설비 수."""
        g = entry.next_toolgroup
        if g is None:
            return 0.0
        return self.queue_work[g] / self.n_machines[g]


PriorityKey = Callable[[QueueEntry, Context], tuple]  # 작을수록 먼저

# 모든 규칙의 마지막 동률 처리는 lot 번호라서 규칙이 항상 결정적(같은 입력 -> 같은 결과)입니다.
# 큰 값을 먼저 보내는 규칙(LPT, MWKR 등)은 부호를 뒤집어 "작을수록 먼저"로 통일합니다.
SINGLE_RULES: dict[str, PriorityKey] = {
    "FIFO": lambda e, c: (e.arrival, e.job),  # 먼저 도착한 lot
    "SPT": lambda e, c: (e.op.proc_time, e.arrival, e.job),  # 처리시간 짧은 것
    "LPT": lambda e, c: (-e.op.proc_time, e.arrival, e.job),  # 처리시간 긴 것
    "MWKR": lambda e, c: (-e.remaining_work, e.arrival, e.job),  # 남은 작업 많은 것
    "LWKR": lambda e, c: (e.remaining_work, e.arrival, e.job),  # 남은 작업 적은 것
    "MOR": lambda e, c: (-e.remaining_ops, e.arrival, e.job),  # 남은 공정 수 많은 것
    "RANDOM": lambda e, c: (e.tiebreak, e.job),  # 무작위 (비교 기준선)
    # 납기 빠른 것 (납기 없는 lot은 맨 뒤, 그다음 FIFO)
    "EDD": lambda e, c: (e.due, e.arrival, e.job),
}


def _critical_ratio(e: QueueEntry, c: Context) -> float:
    """임계 비율 CR = 납기까지 남은 시간 / 남은 작업량.
    1보다 작으면 쉬지 않고 처리해도 늦습니다. 이미 늦은 lot은 늦은 정도 순으로 맨 앞에 둡니다
    (1e9를 빼서 늦지 않은 lot보다 항상 작게)."""
    left = e.due - c.t
    return left / max(e.remaining_work, 1e-9) if left > 0 else left - 1e9

COMPOSITE_RULES: dict[str, PriorityKey] = {
    # 남은 작업 대비 짧은 공정 (SPT와 MWKR을 함께): PT / TWKR
    "PT/TWKR": lambda e, c: (e.op.proc_time / max(e.remaining_work, 1e-9), e.arrival, e.job),
    # 이 공정을 뺀 남은 작업이 많은 것 (지금 공정이 길다고 앞세우지 않음)
    "MWKR-PT": lambda e, c: (-(e.remaining_work - e.op.proc_time), e.arrival, e.job),
    # 다음 group이 붐비는 lot은 뒤로 미루는 SPT: PT + WINQ
    "PT+WINQ": lambda e, c: (e.op.proc_time + c.winq(e), e.arrival, e.job),
    # Holthaus & Rajendran (2000): 다음 공정 처리시간까지 더함. 2PT + WINQ + NPT
    "2PT+WINQ+NPT": lambda e, c: (2 * e.op.proc_time + c.winq(e) + e.next_proc_time, e.arrival, e.job),
    # 사전식: MWKR 먼저, 같으면 SPT
    "MWKR>SPT": lambda e, c: (-e.remaining_work, e.op.proc_time, e.job),
    # 여유시간 SLACK = 납기 - 현재 - 남은 작업 (여유 적은 것 먼저)
    "SLACK": lambda e, c: (e.due - c.t - e.remaining_work, e.arrival, e.job),
    # 임계 비율 CR (작은 것 먼저)
    "CR": lambda e, c: (_critical_ratio(e, c), e.arrival, e.job),
    # 납기 먼저, 같으면 이 공정을 뺀 남은 작업 많은 것 (EDD 동률 처리)
    "EDD>MWKR": lambda e, c: (e.due, -(e.remaining_work - e.op.proc_time), e.job),
}

RULES: dict[str, PriorityKey] = {**SINGLE_RULES, **COMPOSITE_RULES}  # 이름 -> 규칙 전체


def weighted_rule(w_pt: float, w_wkr: float, w_winq: float, w_npt: float = 0.0) -> PriorityKey:
    """정규화한 속성의 선형 합성 규칙 (가중치는
    experiments/01_dispatching_rules/tune.py에서 튜닝). 점수가 낮을수록 먼저:

        score = w_pt  * PT   / 평균 PT        (짧은 공정 우대)
              - w_wkr * WKR  / 평균 lot 작업량  (남은 작업 많은 lot 우대)
              + w_winq * WINQ / 평균 PT        (다음 대기열이 한가한 lot 우대)
              + w_npt * NPT  / 평균 PT        (다음 공정이 짧은 lot 우대)
    """

    def key(e: QueueEntry, c: Context) -> tuple:
        score = (
            w_pt * e.op.proc_time / c.mean_proc_time
            - w_wkr * e.remaining_work / c.mean_job_work
            + w_winq * c.winq(e) / c.mean_proc_time
            + w_npt * e.next_proc_time / c.mean_proc_time
        )
        return (score, e.arrival, e.job)

    return key


def _mean(values: list[float]) -> float:
    """평균. 비었거나 0이면 1을 돌려줘 정규화에서 0으로 나누지 않게 함."""
    m = sum(values) / len(values) if values else 0.0
    return m if m > 0 else 1.0


BATCH_POLICIES = ("rate", "min")  # 배치 시작 시점 정책 (모듈 설명 참고)


def dispatch(
    inst: Instance,
    rule: str,
    seed: int = 0,
    key: PriorityKey | None = None,
    batch_policy: str = "rate",
    priority_first: bool = False,
) -> Schedule:
    """규칙 ``rule``(RULES의 이름) 또는 사용자 키 ``key``(이름표 ``rule``)로 시뮬레이션합니다.

    ``priority_first``: 우선순위가 높은 lot을 먼저 보내고, 같은 우선순위 안에서 규칙을 씁니다
    (SMT2020은 모든 tool group에서 "Highest Lotpriority"를 먼저 적용).

    ``batch_policy``: ``batch_min``개 이상 모인 배치를 언제 시작할지. "min"은 바로 시작,
    "rate"는 알려진 다음 도착을 기다리는 편이 설비 시간 1분당 처리량을 높이면 기다림
    (노는 시간 포함, 모듈 설명 참고)."""
    if batch_policy not in BATCH_POLICIES:
        raise ValueError(f"unknown batch_policy {batch_policy!r}; choose from {BATCH_POLICIES}")
    if key is None:
        if rule not in RULES:
            raise ValueError(f"unknown rule {rule!r}; choose from {sorted(RULES)}")
        key = RULES[rule]
    if priority_first:
        # 키 맨 앞에 -우선순위를 붙여, 우선순위가 같을 때만 원래 규칙이 순서를 정함
        base = key
        key = lambda e, c: (-e.priority, *base(e, c))  # noqa: E731
    rng = random.Random(seed)

    # ---- 준비: 대기열, 놀고 있는 설비, 규칙이 읽을 상태 ----
    jobs = {j.id: j for j in inst.jobs}
    # suffix_work[job][i] = i번째 공정부터 끝까지 처리시간 합
    suffix_work = {
        j.id: [sum(op.proc_time for op in j.ops[i:]) for i in range(len(j.ops))]
        for j in inst.jobs
    }
    queues: dict[str, list[QueueEntry]] = {g: [] for g in inst.machines}  # group별 대기열
    # idle_since[group][설비] = 그 설비가 놀기 시작한 시각. 바쁘거나 멈춘 설비는 여기서 빠짐
    idle_since: dict[str, dict[str, float]] = {
        g: {m: 0.0 for m in ms} for g, ms in inst.machines.items()
    }
    machine_order = {m: i for ms in inst.machines.values() for i, m in enumerate(ms)}
    ctx = Context(
        t=0.0,
        queue_work={g: 0.0 for g in inst.machines},
        n_machines={g: len(ms) for g, ms in inst.machines.items()},
        mean_proc_time=_mean([op.proc_time for j in inst.jobs for op in j.ops]),
        mean_job_work=_mean([j.total_work for j in inst.jobs]),
    )

    def enqueue(job_id: int, op_index: int, t: float) -> None:
        """lot의 op_index번째 공정을 시각 t에 그 group 대기열에 넣습니다."""
        job = jobs[job_id]
        op = job.ops[op_index]
        nxt = job.ops[op_index + 1] if op_index + 1 < len(job.ops) else None
        queues[op.toolgroup].append(
            QueueEntry(
                job=job_id,
                op=op,
                arrival=t,
                remaining_work=suffix_work[job_id][op_index],
                remaining_ops=len(job.ops) - op_index,
                next_proc_time=nxt.proc_time if nxt else 0.0,
                next_toolgroup=nxt.toolgroup if nxt else None,
                tiebreak=rng.random(),
                batch_key=inst.batch_key(job_id, op) if op.is_batch else None,
                due=job.due if job.due is not None else float("inf"),
                priority=job.priority,
            )
        )
        # lot이 쓸 설비 시간: 배치 공정은 꽉 찬 배치에서의 lot 한 개 몫,
        # cascading 공정은 설비를 점유하는 시간만 셈
        ctx.queue_work[op.toolgroup] += op.occupy / op.batch_max

    # ---- 배치 준비 ----
    # 배치 키별로 아직 그 배치 step을 시작하지 않은 lot 수 (0이 되면 더 올 lot이 없음)
    pending: dict[tuple, int] = {}
    batch_op: dict[tuple, Operation] = {}  # 배치 키 -> 그 공정 (batch_min/max, 처리시간 조회용)
    for job in inst.jobs:
        for op in job.ops:
            if op.is_batch:
                k = inst.batch_key(job.id, op)
                pending[k] = pending.get(k, 0) + 1
                batch_op[k] = op

    def next_key(job_id: int, op_index: int) -> tuple | None:
        """``op_index`` 다음 공정의 배치 키 (-1 = 첫 공정 전). 배치 공정이 아니면 None."""
        ops = jobs[job_id].ops
        if op_index + 1 >= len(ops) or not ops[op_index + 1].is_batch:
            return None
        return inst.batch_key(job_id, ops[op_index + 1])

    # 배치 step별로 알려진 도착 시각: 바로 앞 step을 처리 중인 lot
    # (배치 step이 첫 공정이면 투입을 기다리는 lot). "rate" 정책이 이것을 봅니다.
    incoming: dict[tuple, list[float]] = {}

    # 이벤트 힙 원소: (시각, job, 공정, group, 설비, [이번 처리에 포함된 lot들의 (job, 공정)])
    # 투입 이벤트는 (투입 시각, job, -1, None, None, [(job, -1)]).
    # cascading 설비의 처리는 이벤트 두 개: 설비가 비는 이벤트(lot 없음)와 lot 완료 이벤트(설비 없음).
    events: list[tuple[float, int, int, str | None, str | None, list[tuple[int, int]]]] = []

    def push(event: tuple) -> None:
        """이벤트를 힙에 넣고, lot의 다음 공정이 배치 step이면 그 도착 시각을 기록."""
        heapq.heappush(events, event)
        for job_id, op_index in event[5]:
            k = next_key(job_id, op_index)
            if k is not None:
                incoming.setdefault(k, []).append(event[0])

    # 시각 0에 시작할 수 있는 lot은 바로 대기열로, 투입 시각이 있으면 투입 이벤트로
    for job in inst.jobs:
        if not job.ops:
            continue
        if job.release > 0:
            push((job.release, job.id, -1, None, None, [(job.id, -1)]))
        else:
            enqueue(job.id, 0, 0.0)

    def batch_go(k: tuple, waiting_now: int, t: float) -> bool:
        """배치 키 ``k``를 지금 기다리는 lot으로 시작할지(True), 더 기다릴지(False)."""
        op = batch_op[k]
        if waiting_now >= op.batch_max or waiting_now == pending[k]:
            return True  # 꽉 찼거나, 더 올 lot이 없음
        if waiting_now < op.batch_min:
            return False
        if batch_policy == "min":
            return True
        # "rate": 설비 시간 1분당 처리 lot 수를 비교. 지금 시작 vs 다음 n번째 도착까지
        # (설비가 놀면서) 기다린 뒤 시작. 어떤 n도 지금보다 낫지 않으면 시작.
        #   rate_now = s / P,   rate_n = (s + n) / (P + a_n - t)
        p = inst.min_proc(op)
        rate_now = waiting_now / p
        arrivals = sorted(a for a in incoming.get(k, []) if a >= t)[: op.batch_max - waiting_now]
        return all((waiting_now + n) / (p + a - t) <= rate_now + 1e-12 for n, a in enumerate(arrivals, 1))

    # ---- PM과 고장 (inst.downtime) ----
    # 정지 이벤트 힙 원소: (시각, 순번, "due"(도래) 또는 "up"(복구), 설비, downtime 번호).
    # 설비·이벤트마다 난수열이 따로 있어서, 난수가 규칙에 따라 달라지지 않습니다 (규칙 간 공정한 비교).
    down_events: list[tuple[float, int, str, str, int]] = []
    down_seq = itertools.count()
    group_of = {m: g for g, ms in inst.machines.items() for m in ms}
    streams: dict[tuple[str, int], random.Random] = {}
    pending_down: dict[str, list[int]] = {}  # 도래했지만 설비가 바빠 기다리는 이벤트
    wafers_done: dict[tuple[str, int], float] = {}  # 카운터 PM: 지금까지 처리한 웨이퍼 수
    wafers_next: dict[tuple[str, int], float] = {}  # 카운터 PM: 다음 도래 웨이퍼 수
    wafer_downs: dict[str, list[int]] = {}  # group -> 카운터 PM 번호들
    downtime_log: list[tuple[str, float, float, str]] = []  # (설비, 시작, 끝, 이름)

    def draw(dist: str, mean: float, offset: float, r: random.Random) -> float:
        """분포에서 시간 하나를 뽑음 (constant, exponential, uniform)."""
        if dist == "constant":
            return mean
        if dist == "exponential":
            return r.expovariate(1 / mean) if mean > 0 else 0.0
        if dist == "uniform":
            return r.uniform(mean - offset, mean + offset)
        raise ValueError(f"unknown distribution {dist!r}")

    # 설비마다 첫 도래를 정함. 카운터 PM은 웨이퍼 수로, 나머지는 시각으로
    for di, d in enumerate(inst.downtime):
        for m in inst.machines[d.toolgroup]:
            r = streams[(m, di)] = random.Random(f"{inst.downtime_seed}|{m}|{d.name}")
            first = draw(d.first_dist, d.first, 0.0, r)
            if d.kind == "wafers":
                wafers_done[(m, di)] = 0.0
                wafers_next[(m, di)] = first
            else:
                heapq.heappush(down_events, (first, next(down_seq), "due", m, di))
        if d.kind == "wafers":
            wafer_downs.setdefault(d.toolgroup, []).append(di)

    def go_down(m: str, di: int, t: float) -> None:
        """설비 m을 시각 t부터 수리 시간 동안 멈춤 (놀고 있는 설비 목록에서 빼고 복구 이벤트 예약)."""
        d = inst.downtime[di]
        up = t + max(0.0, draw(d.repair_dist, d.repair_mean, d.repair_offset, streams[(m, di)]))
        idle_since[group_of[m]].pop(m, None)
        downtime_log.append((m, t, up, d.name))
        heapq.heappush(down_events, (up, next(down_seq), "up", m, di))

    def machine_free(group: str, m: str, t: float) -> None:
        """설비가 작업이나 수리를 마침: 밀린 PM·고장이 있으면 바로 하고, 없으면 놀기 시작."""
        if pending_down.get(m):
            go_down(m, pending_down[m].pop(0), t)
        else:
            idle_since[group][m] = t

    def handle_down_event(kind: str, m: str, di: int, t: float) -> None:
        """정지 이벤트 하나 처리. "up"이면 복구, "due"면 도래."""
        d = inst.downtime[di]
        r = streams[(m, di)]
        if kind == "up":
            if d.kind == "failure":  # 다음 고장까지 시간은 수리가 끝난 시점부터 셈
                heapq.heappush(down_events, (t + draw(d.every_dist, d.every, 0.0, r), next(down_seq), "due", m, di))
            machine_free(group_of[m], m, t)
            return
        if d.kind == "calendar":  # 다음 PM은 이번 "예정" 도래 시각부터 셈 (밀려도 주기 유지)
            heapq.heappush(down_events, (t + draw(d.every_dist, d.every, 0.0, r), next(down_seq), "due", m, di))
        if m in idle_since[group_of[m]]:
            go_down(m, di, t)
        else:  # 바쁘거나 이미 멈춘 설비: 지금 작업이나 수리가 끝난 직후
            pending_down.setdefault(m, []).append(di)

    def count_wafers(group: str, m: str, n_lots: int) -> None:
        """카운터 PM: 설비가 처리한 웨이퍼 수를 늘리고, 도래하면 지금 작업 뒤로 예약."""
        for di in wafer_downs.get(group, ()):
            k = (m, di)
            wafers_done[k] += n_lots * inst.wafers_per_lot
            if wafers_done[k] >= wafers_next[k]:
                pending_down.setdefault(m, []).append(di)  # 이번 작업이 끝나면 수행
                while wafers_next[k] <= wafers_done[k]:
                    wafers_next[k] += inst.downtime[di].every

    # 시각 0에 도래하는 이벤트는 첫 배정 전에 설비를 멈춤
    while down_events and down_events[0][0] <= 0:
        _, _, kind, machine, di = heapq.heappop(down_events)
        handle_down_event(kind, machine, di, 0.0)

    # ---- 메인 루프 ----
    assignments: list[Assignment] = []
    next_batch_id = 0
    t = 0.0
    while True:
        ctx.t = t
        # 1. 시각 t에 시작할 수 있는 것을 모두 배정
        for group, queue in queues.items():
            idle = idle_since[group]
            while queue and idle:  # 대기 lot과 놀고 있는 설비가 모두 있는 동안
                # 배치 키별 대기 lot 수와, 그 배치를 지금 시작해도 되는지
                waiting: dict[tuple, int] = {}
                for e in queue:
                    if e.batch_key is not None:
                        waiting[e.batch_key] = waiting.get(e.batch_key, 0) + 1
                go = {k: batch_go(k, n, t) for k, n in waiting.items()}
                startable = [e for e in queue if e.batch_key is None or go[e.batch_key]]  # 지금 보낼 수 있는 lot
                if not startable:
                    break  # 더 모이기를 기다리는 배치만 남음
                entry = min(startable, key=lambda e: key(e, ctx))  # 규칙이 고른 lot
                if entry.batch_key is None:
                    run = [entry]
                    batch_id = -1
                else:
                    # 배치: 같은 키의 대기 lot을 규칙 순으로 batch_max개까지
                    same = [e for e in queue if e.batch_key == entry.batch_key]
                    run = sorted(same, key=lambda e: key(e, ctx))[: entry.op.batch_max]
                    pending[entry.batch_key] -= len(run)
                    batch_id = next_batch_id
                    next_batch_id += 1
                for e in run:
                    queue.remove(e)
                    ctx.queue_work[group] -= e.op.occupy / e.op.batch_max
                # 설비: 이 lot을 가장 빨리 처리하는 놀고 있는 설비, 같으면 가장 오래 논 설비
                machine = min(
                    idle, key=lambda m: (inst.proc(entry.op, m), idle[m], machine_order[m])
                )
                del idle[machine]
                if wafer_downs:
                    count_wafers(group, machine, len(run))
                end = t + inst.proc(entry.op, machine)
                free_at = t + inst.occupy(entry.op, machine)  # 설비가 비는 시각 (cascading이면 end보다 이른 시각)
                for e in run:
                    assignments.append(Assignment(e.job, e.op.index, machine, t, end, batch_id))
                members = [(e.job, e.op.index) for e in run]
                if free_at == end:
                    push((end, entry.job, entry.op.index, group, machine, members))
                else:  # cascading 설비: lot이 끝나기 전에 설비가 빔
                    push((free_at, entry.job, entry.op.index, group, machine, []))
                    push((end, entry.job, entry.op.index, None, None, members))
        waiting_lots = any(queues.values())
        if not events and (not waiting_lots or not down_events):
            break  # 모두 끝남 (PM·고장 이벤트만으로는 시뮬레이션을 이어가지 않음)
        # 2. 다음 완료, 투입, 정지 이벤트 시각으로 이동해 그 시각의 일을 모두 처리.
        #    lot 이벤트를 먼저, 그다음 설비 정지·복구 이벤트.
        t = min(events[0][0] if events else float("inf"), down_events[0][0] if down_events else float("inf"))
        while events and events[0][0] == t:
            _, _, _, group, machine, members = heapq.heappop(events)
            # 설비가 비면 놀기 시작(또는 밀린 PM), 끝난 lot은 다음 공정 대기열로
            if machine is not None:
                machine_free(group, machine, t)
            for job_id, op_index in members:
                k = next_key(job_id, op_index)
                if k is not None:
                    incoming[k].remove(t)
                if op_index + 1 < len(jobs[job_id].ops):
                    enqueue(job_id, op_index + 1, t)
        while down_events and down_events[0][0] == t:
            _, _, kind, machine, di = heapq.heappop(down_events)
            handle_down_event(kind, machine, di, t)

    if any(queues.values()):
        raise RuntimeError("simulation ended with lots still waiting")
    # 마지막 lot이 끝나기 전에 시작한 정지 구간만 남김
    last = max((a.end for a in assignments), default=0.0)
    downtime = [x for x in downtime_log if x[1] < last]
    return Schedule(inst.name, f"dispatch:{rule}", assignments, downtime)
