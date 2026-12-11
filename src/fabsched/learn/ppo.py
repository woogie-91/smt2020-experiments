"""행동 집합 정책의 모방학습과 PPO (docs/formulations.md 8절).

rollout(정책으로 스케줄 하나를 끝까지 만드는 것)은 결정들을 ``Step`` 기록
(행동 특징, 고른 행동, 그 log 확률)과 에피소드 makespan으로 돌려줍니다.

모방학습 (P1)
    교사(정확한 솔버의 해)가 고른 행동 a*의 확률을 높입니다.
        L_IL(θ) = - 평균_s log π_θ(a* | s)        (cross-entropy)

PPO (P2)
    가치 신경망 대신 "그룹 기준선"을 쓰는 clipped surrogate 목적함수입니다.
    학습 인스턴스마다 현재 정책으로 ``group``번 rollout하고, 에피소드 e의 이점(advantage)은

        A_e = (그룹 평균 makespan - makespan_e) / 그룹 표준편차

    입니다. 에피소드 안의 모든 결정이 같은 A_e를 받습니다. 그러므로 보상은 마지막
    makespan 하나뿐이고, 같은 인스턴스에서 정책 자신의 평균과 비교하므로 크기가 다른
    인스턴스도 같은 척도가 됩니다.

        r(θ)  = π_θ(a | s) / π_old(a | s)
        L(θ)  = - 평균[ min( r A, clip(r, 1 - ε, 1 + ε) A ) ] - β 평균[ H(π_θ(· | s)) ]

    ε = clip(기본 0.2), β = entropy(기본 0.01, 탐색 유지용 엔트로피 보너스).
"""

from __future__ import annotations

import random
import statistics
from collections.abc import Callable
from dataclasses import dataclass

import torch

from .nets import pad


@dataclass
class Step:
    """결정 하나의 기록."""

    x: torch.Tensor  # (A, F) 행동 특징
    action: int  # 고른 행동 번호
    logp: float = 0.0  # 고를 때의 log π_old(a | s) (PPO 비율 계산용)
    label: int = -1  # 교사가 고른 행동 (모방학습용, -1 = 없음)

    @property
    def n_actions(self) -> int:
        """후보 행동 수. 1이면 고를 것이 없으므로 학습에서 뺍니다."""
        return self.x.shape[0]


def set_logp(policy, steps: list, actions: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """각 결정에서 ``actions``의 log 확률과 정책 엔트로피 H = -Σ p log p
    (행동 집합 정책용). 다른 형태의 정책(실험 04, 05)은 자기 함수를 넘깁니다."""
    x, mask = pad([s.x for s in steps])
    logp = torch.log_softmax(policy(x, mask), -1)
    ent = -(logp.exp() * logp.masked_fill(~mask, 0.0)).sum(-1)  # 패딩 자리는 0으로 (-inf * 0 방지)
    return logp.gather(1, actions[:, None]).squeeze(1), ent  # 고른 행동의 log 확률만 꺼냄


Rollout = Callable[..., tuple[list[Step], float]]  # rollout(inst, policy, mode) -> (steps, makespan)


def imitate(policy, steps: list, epochs: int = 30, lr: float = 1e-3, batch: int = 256, seed: int = 0,
            log: Callable[[str], None] = print, logp_fn=set_logp) -> list[float]:
    """교사 라벨에 대한 cross-entropy 학습 (P1). epoch별 손실 목록을 돌려줍니다."""
    torch.manual_seed(seed)
    rng = random.Random(seed)
    data = [s for s in steps if s.label >= 0 and s.n_actions > 1]  # 라벨이 있고 고를 것이 있는 결정만
    opt = torch.optim.Adam(policy.parameters(), lr=lr)
    history = []
    for ep in range(epochs):
        rng.shuffle(data)
        total, loss_sum = 0, 0.0
        for i in range(0, len(data), batch):
            chunk = data[i : i + batch]
            logp, _ = logp_fn(policy, chunk, torch.tensor([s.label for s in chunk]))
            loss = -logp.mean()  # L_IL = -평균 log π(a* | s)
            opt.zero_grad()
            loss.backward()
            opt.step()
            loss_sum += loss.item() * len(chunk)
            total += len(chunk)
        history.append(loss_sum / total)
        if ep % 10 == 0 or ep == epochs - 1:
            log(f"  imitation epoch {ep:3d} loss {loss_sum / total:.4f}")
    return history


def ppo(policy, rollout: Rollout, instances: list, iters: int = 30, batch_instances: int = 8, group: int = 8,
        epochs: int = 4, clip: float = 0.2, lr: float = 3e-4, entropy: float = 0.01, minibatch: int = 512,
        seed: int = 0, log: Callable[[str], None] = print, evaluate: Callable[[], float] | None = None,
        eval_every: int = 5, logp_fn=set_logp) -> list[dict]:
    """PPO 학습 (P2). 반복마다 기록 하나를 돌려줍니다 (그룹 평균/최선 비율, 검증 점수).

    instances: 학습 인스턴스, rollout(inst, policy, mode): 에피소드 하나 실행.
    batch_instances: 반복마다 뽑는 인스턴스 수, group: 인스턴스당 rollout 수.
    evaluate: 검증 점수 함수 (작을수록 좋음). 주면 가장 좋았던 가중치를 마지막에 되돌립니다."""
    torch.manual_seed(seed)
    rng = random.Random(seed)
    opt = torch.optim.Adam(policy.parameters(), lr=lr)
    history = []
    best_state, best_eval = None, float("inf")
    if evaluate is not None:
        # 학습 전 정책(보통 모방학습 결과)도 후보: PPO가 나빠지기만 하면 그대로 돌려줌
        best_eval = evaluate()
        best_state = {k: v.clone() for k, v in policy.state_dict().items()}
        log(f"  ppo start eval {best_eval:.4f}")
    for it in range(iters):
        # 1. 데이터 수집: 인스턴스마다 group번 샘플링 rollout하고 그룹 기준 이점 계산
        batch = rng.sample(instances, min(batch_instances, len(instances)))
        data, advs, ratios = [], [], []
        with torch.no_grad():
            for inst in batch:
                eps = [rollout(inst, policy, "sample") for _ in range(group)]
                ms = [m for _, m in eps]
                mean, sd = statistics.mean(ms), statistics.pstdev(ms)
                ratios.append(mean / min(ms))  # 그룹 평균 / 그룹 최선 (탐색 폭의 지표)
                if sd < 1e-9:
                    continue  # 모든 rollout이 같음: 이 인스턴스에서는 배울 신호가 없음
                for steps, m in eps:
                    for s in steps:
                        if s.n_actions > 1:
                            data.append(s)
                            advs.append((mean - m) / sd)  # A_e: 평균보다 짧으면 양수
        rec = {"iter": it, "mean_over_best_in_group": statistics.mean(ratios), "decisions": len(data)}
        if data:
            # 2. 정책 갱신: 모은 데이터로 epochs번, 미니배치마다 clipped 손실을 내림
            a_all = torch.tensor([s.action for s in data])
            lp_all = torch.tensor([s.logp for s in data])
            adv_all = torch.tensor(advs, dtype=torch.float32)
            n = len(data)
            for _ in range(epochs):
                perm = torch.randperm(n)
                for i in range(0, n, minibatch):
                    idx = perm[i : i + minibatch]
                    new_lp, ent = logp_fn(policy, [data[k] for k in idx.tolist()], a_all[idx])
                    ratio = torch.exp(new_lp - lp_all[idx])  # r = π_θ / π_old
                    adv = adv_all[idx]
                    loss_pi = -torch.min(ratio * adv, ratio.clamp(1 - clip, 1 + clip) * adv).mean()  # clipped 목적
                    loss = loss_pi - entropy * ent.mean()  # 엔트로피 보너스
                    opt.zero_grad()
                    loss.backward()
                    torch.nn.utils.clip_grad_norm_(policy.parameters(), 1.0)  # 기울기 크기 제한 (학습 안정화)
                    opt.step()
        # 3. 주기적으로 검증하고 가장 좋은 가중치를 기억
        if evaluate is not None and ((it + 1) % eval_every == 0 or it == iters - 1):
            score = evaluate()
            rec["eval"] = score
            if score < best_eval:
                best_eval = score
                best_state = {k: v.clone() for k, v in policy.state_dict().items()}
            log(f"  ppo iter {it:3d} group mean/best {rec['mean_over_best_in_group']:.4f} eval {score:.4f}")
        history.append(rec)
    if best_state is not None:
        policy.load_state_dict(best_state)  # 검증 점수가 가장 좋았던 가중치로 되돌림
    return history


def act(policy, x: torch.Tensor, mode: str) -> tuple[int, float]:
    """특징 줄들에서 행동 하나를 고릅니다. mode: 'sample'(확률대로 뽑기, 학습용)
    또는 'greedy'(확률 최대, 평가용). (행동, log 확률)을 돌려줍니다."""
    logits = policy(x[None])[0]
    logp = torch.log_softmax(logits, -1)
    if mode == "sample":
        a = int(torch.multinomial(logp.exp(), 1).item())
    else:
        a = int(torch.argmax(logits).item())
    return a, float(logp[a].item())
