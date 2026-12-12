"""실험 03의 설비 선택 정책.

스케줄은 ``SerialSim``으로 만듭니다. 고정된 lot 규칙이 다음 lot을 고르고,
정책은 그 lot의 다음 공정을 처리할 설비를 고릅니다. 쓸 수 있는 설비 하나가
행동 한 줄이고 특징은 다음 10개입니다 (시간 특징은 평균 처리시간으로 나눔).

    설비별 (6개)
      그 설비의 속도 계수 (처리시간 / 기준 처리시간)
      그 설비에서 시작할 수 있는 시각 - t*
      그 설비에서의 종료 시각 - 가장 이른 종료 시각
      그 설비에서의 처리시간 - 가장 빠른 설비의 처리시간
      가장 빨리 끝나는 설비면 1, 가장 빠른 설비면 1
    공통 상황 (4개, 모든 줄에 복사)
      group 설비 수 / 4, group의 설비당 대기 작업량, lot의 남은 작업량,
      지금 후보인 lot의 비율

설비가 한 대뿐인 group의 공정은 고를 것이 없으므로 결정으로 세지 않습니다.

Top-K 축소 (docs/formulations.md 6절): 정책이 결정마다 점수 상위 K개 설비만
남기면, MILP·CP-SAT은 그 후보 안에서만 설비를 고르므로 문제가 작아집니다.
"""

from __future__ import annotations

import torch

from fabsched.learn.ppo import Step, act
from fabsched.sim import SerialSim, pick_lot

N_FEATURES = 10  # 행동(설비) 한 줄의 특징 수


def machine_features(sim: SerialSim, j: int, t: float, q: dict, n_cands: int) -> tuple[list[str], torch.Tensor]:
    """lot j의 다음 공정에 쓸 수 있는 설비 목록과 그 특징 텐서 (설비 수, 10)."""
    op = sim.op(j)
    ms = sim.machines(j)
    mp = sim.mean_proc  # 평균 처리시간 (정규화 단위)
    est = [sim.est(j, m) for m in ms]  # 설비별 시작 가능 시각
    p = [sim.inst.proc(op, m) for m in ms]  # 설비별 처리시간
    eft = [e + pp for e, pp in zip(est, p)]  # 설비별 종료 시각
    e_min, p_min = min(eft), min(p)
    g = op.toolgroup
    # 공통 상황 특징 (모든 행동 줄에 같은 값)
    ctx = [
        len(ms) / 4,
        q[g] / len(ms) / mp,
        sim.suffix_work[j][sim.next_idx[j]] / sim.mean_job_work,
        n_cands / sim.n,
    ]
    # 설비별 특징 + 공통 특징
    rows = [
        [
            p[i] / max(op.proc_time, 1e-9),
            (est[i] - t) / mp,
            (eft[i] - e_min) / mp,
            (p[i] - p_min) / mp,
            float(eft[i] <= e_min + 1e-9),
            float(p[i] <= p_min + 1e-9),
            *ctx,
        ]
        for i in range(len(ms))
    ]
    return ms, torch.tensor(rows, dtype=torch.float32)


def rollout(inst, policy, mode: str, lot_rule: str, teacher: dict | None = None, topk: int = 0):
    """스케줄 하나를 만듭니다.

    mode
      'sample' / 'greedy': 정책이 설비를 고름 (확률대로 / 최대 확률)
      'teacher': 교사의 설비를 쓰고 라벨로도 기록 (모방학습 데이터)
      'dagger': 정책이 greedy로 고르고, 교사의 설비를 라벨로 기록
                (정책이 실제로 가는 상태에서 교사 답을 모음, DAgger)
      'eft': 가장 빨리 끝나는 설비 (정책 없는 규칙기반 비교용)
    ``topk`` > 0이면 결정마다 정책 점수 상위 k개 설비도 돌려줍니다
    (축소 MILP의 후보 목록).
    """
    sim = SerialSim(inst)
    steps: list[Step] = []
    cands_out: dict = {}
    while not sim.done():
        cands = sim.candidates()
        j = pick_lot(sim, lot_rule, cands)  # 고정 lot 규칙이 다음 lot 선택
        ms = sim.machines(j)
        # 고를 것이 없거나 eft 모드면 정책 없이 진행
        if len(ms) == 1 or mode == "eft":
            sim.step(j, ms[0] if len(ms) == 1 else sim.best_machine(j))
            continue
        t = sim.t_star()
        ms, x = machine_features(sim, j, t, sim.queue_work(t), len(cands))
        key = (j, sim.next_idx[j])
        label = ms.index(teacher[key]) if teacher is not None else -1  # 교사가 고른 설비의 행동 번호
        if mode == "teacher":
            a, lp = label, 0.0
        else:
            a, lp = act(policy, x, "sample" if mode == "sample" else "greedy")
        # 점수 순으로 상위 k개 설비를 Top-K 후보로 기록
        if topk:
            with torch.no_grad():
                order = torch.argsort(policy(x[None])[0], descending=True).tolist()
            cands_out[key] = [ms[i] for i in order[:topk]]
        steps.append(Step(x, a, lp, label))
        sim.step(j, ms[a])
    sched = sim.schedule(f"policy:{mode}")
    if topk:
        return steps, sched, cands_out
    return steps, sched
