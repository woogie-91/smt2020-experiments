"""CP-SAT 대형 이웃 탐색(LNS)과, 어느 구간을 풀지 고르는 학습 정책 (실험 06).

LNS 한 단계는 현재 스케줄에서 시간 구간 [t0, t1] 하나를 "풀어 주고" 나머지는
고정한 채 CP-SAT로 다시 풉니다. 솔버 작업량은 작게 고정합니다 (deterministic_time).

    구간보다 먼저 시작한 공정    설비와 시작 시각을 그대로 고정
                                   (S_o = 현재 시작, b_{o,현재설비} = 1)
    구간 안에서 시작한 공정      자유 (가능한 설비 아무거나, 시각도 자유)
    구간 뒤에 시작한 공정        설비와 그 설비 위 순서는 고정, 시각만 움직일 수 있음
                                   (같은 설비의 연속한 x, y에 대해 S_y >= E_x)

새 makespan이 현재보다 길지 않으면 받아들입니다 (그래서 makespan은 줄기만 함).
현재 makespan 위에 고르게 놓인 후보 구간 W개 중 하나를 정책이 고릅니다.
구간 하나가 행동 하나이고, 특징은 7개입니다:

    0 구간 중심 위치 / makespan, 1 구간 안에서 시작하는 공정 비율,
    2 구간 안 설비 유휴 비율, 3 구간 안 공정 중 임계 공정(여유 0) 비율,
    4 지금까지 이 구간을 고른 횟수 / 전체 단계 수,
    5 이 구간을 마지막으로 골랐을 때의 개선율(%), 6 진행도 (단계 / 전체 단계)

수식은 docs/formulations.md의 LNS 절에 정리했습니다.
"""

from __future__ import annotations

import random

import torch

from fabsched.cpsat import solve_cpsat
from fabsched.learn.ppo import Step, act
from fabsched.schedule import Schedule

N_FEATURES = 7  # 구간 특징 수
EPS = 1e-6  # 시각 비교 허용 오차


def windows(makespan: float, w: int, width: float) -> list[tuple[float, float]]:
    """makespan 위에 길이 width x makespan인 구간 w개를 같은 간격으로 놓습니다.
    k번째 구간: [k(ms - span)/(w-1), k(ms - span)/(w-1) + span], 첫 구간은 0에서, 마지막은 ms에서 끝남."""
    span = width * makespan
    return [(k * (makespan - span) / (w - 1), k * (makespan - span) / (w - 1) + span) for k in range(w)]


def slack(inst, sched: Schedule) -> dict:
    """공정마다 여유(slack) = 늦은 시작 - 실제 시작. 설비 순서는 지금 스케줄 그대로 둡니다.

    늦은 시작 LS는 뒤에서부터 계산합니다:
        LF_o = min(makespan, LS_(lot의 다음 공정), LS_(같은 설비의 다음 공정))
        LS_o = LF_o - 처리시간_o
    여유가 0인 공정은 임계 경로 위에 있어, 미루면 makespan이 늘어납니다."""
    by_op = {(a.job, a.op_index): a for a in sched.assignments}
    per_m: dict[str, list] = {}
    for a in sched.assignments:
        per_m.setdefault(a.machine, []).append(a)
    m_next = {}  # (job, 공정) -> 같은 설비에서 바로 다음 공정
    for items in per_m.values():
        items.sort(key=lambda a: a.start)
        for x, y in zip(items, items[1:]):
            m_next[(x.job, x.op_index)] = (y.job, y.op_index)
    n_ops = {j.id: len(j.ops) for j in inst.jobs}
    ms = sched.makespan
    ls: dict = {}
    for a in sorted(sched.assignments, key=lambda a: -a.start):  # 늦게 시작하는 공정부터 (뒤 공정의 LS가 먼저 정해지도록)
        k = (a.job, a.op_index)
        lf = ms
        if a.op_index + 1 < n_ops[a.job]:
            lf = min(lf, ls[(a.job, a.op_index + 1)])
        if k in m_next:
            lf = min(lf, ls[m_next[k]])
        ls[k] = lf - (a.end - a.start)
    return {k: ls[k] - by_op[k].start for k in by_op}


def window_features(inst, sched, wins, picked, last_gain, step, n_steps) -> torch.Tensor:
    """후보 구간마다 특징 7개를 담은 (W, 7) 텐서. 번호별 의미는 모듈 설명 참고."""
    ms = sched.makespan
    sl = slack(inst, sched)  # 공정별 여유
    n = len(sched.assignments)
    machines = [m for ms_ in inst.machines.values() for m in ms_]
    rows = []
    for i, (t0, t1) in enumerate(wins):
        inside = [a for a in sched.assignments if t0 <= a.start <= t1]  # 구간 안에서 시작하는 공정
        busy = sum(max(0.0, min(a.end, t1) - max(a.start, t0)) for a in sched.assignments)  # 구간과 겹치는 설비 가동 시간 합
        idle = 1.0 - busy / (len(machines) * max(t1 - t0, EPS))  # 유휴 비율 = 1 - 가동 / (설비 수 x 구간 길이)
        crit = sum(sl[(a.job, a.op_index)] < EPS for a in inside) / max(len(inside), 1)  # 임계 공정(여유 0) 비율
        rows.append([(t0 + t1) / 2 / ms, len(inside) / n, idle, crit, picked[i] / max(n_steps, 1),
                     last_gain[i], step / n_steps])
    return torch.tensor(rows, dtype=torch.float32)


def free_window(inst, sched: Schedule, t0: float, t1: float):
    """구간 [t0, t1]만 풀어 주는 CP-SAT 추가 제약(constrain 콜백)을 만듭니다.
    solve_cpsat가 모델을 만든 뒤 (모델, 시작 변수, 끝 변수, 설비 선택 변수, 시각->tick 함수)로 호출합니다."""
    by_op = {(a.job, a.op_index): a for a in sched.assignments}
  # (job, 공정) -> 현재 배정
    def constrain(m, start, end, present, ticks):
        after: dict[str, list] = {}  # 설비 -> 구간 뒤 공정들
        for k, a in by_op.items():
            # 구간 전: 설비 고정 b = 1, 시작 시각 고정
            if a.start < t0 - EPS:
                m.Add(present[(*k, a.machine)] == 1)
                m.Add(start[k] == ticks(a.start))
            # 구간 뒤: 설비만 고정 (시각은 아래 순서 제약 안에서 자유)
            elif a.start > t1 + EPS:
                m.Add(present[(*k, a.machine)] == 1)
                after.setdefault(a.machine, []).append(a)
        # 구간 뒤 공정들은 같은 설비에서 지금 순서를 지킴: S_y >= E_x
        for items in after.values():
            items.sort(key=lambda a: a.start)
            for x, y in zip(items, items[1:]):
                m.Add(start[(y.job, y.op_index)] >= end[(x.job, x.op_index)])

    return constrain


def lns(inst, start: Schedule, policy, mode: str, n_steps: int = 20, w: int = 8, width: float = 0.25,
        work: float = 0.5, seed: int = 0):
    """LNS를 n_steps 단계 돌립니다.

    mode: 'sample' / 'greedy' (정책이 구간을 고름), 'random' (무작위), 'sweep' (차례대로).
    work: 한 단계에 CP-SAT가 쓸 결정적 작업량 (deterministic_time, 실행 환경과 무관한 단위).
    반환값: (정책 결정 목록, 최종 스케줄, 단계별 makespan 기록)."""
    rng = random.Random(seed)
    cur = start
    picked = [0] * w  # 구간별 선택 횟수
    last_gain = [0.0] * w  # 구간별 마지막 개선율(%)
    steps: list[Step] = []
    trace = [cur.makespan]
    # 모든 공정에 group의 모든 설비를 허용합니다. 이러면 대칭 깨기(설비 이름 정규화)가
    # 꺼져서, 스케줄 일부를 고정해도 현재 설비 이름이 그대로 유효합니다.
    all_machines = {(op.job, op.index): inst.machines[op.toolgroup] for j in inst.jobs for op in j.ops}
    for k in range(n_steps):
        wins = windows(cur.makespan, w, width)  # 현재 makespan 기준으로 후보 구간을 다시 놓음
        if mode in ("sample", "greedy"):
            x = window_features(inst, cur, wins, picked, last_gain, k, n_steps)
            a, lp = act(policy, x, mode)  # 정책이 구간 하나를 고름 (PPO용으로 log 확률도 기록)
            steps.append(Step(x, a, lp))
        elif mode == "random":
            a = rng.randrange(w)
        else:
            a = k % w
        t0, t1 = wins[a]  # 고른 구간
        res = solve_cpsat(inst, cur, time_limit=30.0, threads=1, candidates=all_machines,  # 현재 스케줄을 힌트로 줌
                          constrain=free_window(inst, cur, t0, t1), deterministic_time=work)
        gain = (cur.makespan - res.makespan) / cur.makespan  # 개선율 (양수면 좋아짐)
        picked[a] += 1
        last_gain[a] = 100 * gain
        if res.makespan <= cur.makespan + EPS:  # 길어지지 않으면 받아들임
            cur = res.schedule
        trace.append(cur.makespan)
    cur.method = f"lns:{mode}"
    return steps, cur, trace
