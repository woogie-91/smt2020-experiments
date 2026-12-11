"""실험 04의 규칙 선택 정책.

후보 lot이 둘 이상인 결정마다, 정책은 빌더의 lot 규칙(10개) 중 하나를 고릅니다.
그 규칙이 lot을 고르고, lot은 가장 빨리 끝나는 설비로 갑니다.
규칙 하나가 행동 한 줄이고, 특징은 다음 21개입니다.

    어떤 규칙인지 (one-hot, 10개)
    fab 상태 (공통 5개): 진행률, t* / 하한, 후보 lot 비율, 설비당 대기량의 평균과 최대
    그 규칙이 고를 lot (6개): 처리시간, 남은 작업량, 남은 공정 수, WINQ,
        기다린 시간, 그 lot을 고르는 규칙의 비율

모든 규칙이 같은 lot을 고르면 결정할 것이 없으므로 기록하지 않습니다.
"""

from __future__ import annotations

import random

import torch

from fabsched.instance import makespan_lower_bound
from fabsched.learn.ppo import Step, act
from fabsched.sim import LOT_RULES, SerialSim, _winq

RULE_NAMES = list(LOT_RULES)  # 행동 후보: 빌더 규칙 10개
N_FEATURES = len(RULE_NAMES) + 5 + 6  # one-hot + 공통 상태 + lot 특징


def rule_rows(sim: SerialSim, cands: list[int], lb: float, max_len: int) -> tuple[list[int], torch.Tensor]:
    """규칙마다 고를 lot과 특징 텐서 (규칙 수, N_FEATURES). lb = makespan 하한 (시각 정규화용)."""
    t = sim.t_star()
    q = sim.queue_work(t)
    picks = [min(cands, key=lambda j, k=LOT_RULES[r]: k(sim, j, t, q)) for r in RULE_NAMES]  # 규칙별로 고를 lot
    mp = sim.mean_proc
    per_machine = [q[g] / len(ms) / mp for g, ms in sim.inst.machines.items()]  # group별 설비당 대기량
    # 공통 상태 특징
    ctx = [sim.done_ops / sim.total_ops, t / lb, len(cands) / sim.n,
           sum(per_machine) / len(per_machine), max(per_machine)]
    rows = []
    for i, j in enumerate(picks):
        op = sim.op(j)
        # 그 규칙이 고를 lot의 특징
        lot = [
            op.proc_time / mp,
            sim.suffix_work[j][sim.next_idx[j]] / sim.mean_job_work,
            (len(sim.jobs[j].ops) - sim.next_idx[j]) / max_len,
            _winq(sim, j, q) / mp,
            (t - sim.ready[j]) / mp,
            picks.count(j) / len(picks),  # 이 lot을 고르는 규칙의 비율 (규칙들의 합의 정도)
        ]
        onehot = [0.0] * len(RULE_NAMES)
        onehot[i] = 1.0
        rows.append(onehot + ctx + lot)
    return picks, torch.tensor(rows, dtype=torch.float32)


def rollout(inst, policy, mode: str, seed: int = 0):
    """스케줄 하나를 만듭니다. (결정 목록, 스케줄, 규칙 사용 횟수)를 돌려줍니다.

    mode: 'sample' / 'greedy' (정책이 규칙 선택), 'random' (결정마다 규칙을 무작위로),
    또는 규칙 이름 (매번 그 규칙, 고정 규칙 비교용)."""
    sim = SerialSim(inst)
    lb = makespan_lower_bound(inst)
    max_len = max(len(j.ops) for j in inst.jobs)
    rng = random.Random(seed)
    steps: list[Step] = []
    counts = {r: 0 for r in RULE_NAMES}
    while not sim.done():
        cands = sim.candidates()
        if len(cands) == 1:  # 후보가 하나면 고를 것이 없음
            j = cands[0]
        else:
            picks, x = rule_rows(sim, cands, lb, max_len)
            if len(set(picks)) == 1:  # 모든 규칙이 같은 lot을 고름: 결정 아님
                j = picks[0]
            else:
                if mode in ("sample", "greedy"):
                    a, lp = act(policy, x, mode)
                    steps.append(Step(x, a, lp))
                elif mode == "random":
                    a = rng.randrange(len(RULE_NAMES))
                else:
                    a = RULE_NAMES.index(mode)
                counts[RULE_NAMES[a]] += 1
                j = picks[a]
        sim.step(j, sim.best_machine(j))  # 설비는 가장 빨리 끝나는 설비
    return steps, sim.schedule(f"rulesel:{mode}"), counts
