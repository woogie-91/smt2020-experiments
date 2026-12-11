"""학습 코드 테스트: SerialSim, 모방학습, PPO가 아주 쉬운 문제에서 기대대로 움직이는지."""

import pytest
import torch

from fabsched import make_toyfab, makespan_lower_bound
from fabsched.learn.nets import SetScorer
from fabsched.learn.ppo import Step, imitate, ppo, set_logp
from fabsched.sim import LOT_RULES, SerialSim, run_rule


@pytest.mark.parametrize("rule", list(LOT_RULES))
def test_serial_rules_give_feasible_schedules(rule):
    """SerialSim의 lot 규칙들이 제약을 지키는 스케줄을 만드는지."""
    inst = make_toyfab(n_lots=6, route_len=8, seed=2, hetero=True)
    s = run_rule(inst, rule)
    s.validate(inst)
    assert s.makespan >= makespan_lower_bound(inst) - 1e-6


def test_serial_sim_may_wait_for_a_faster_machine():
    """바쁜 설비를 골라 기다리게 해도 SerialSim이 유효한 스케줄을 만드는지 (빠른 설비를 기다리는 선택 허용)."""
    inst = make_toyfab(n_lots=4, route_len=5, seed=3, hetero=True)
    sim = SerialSim(inst)
    while not sim.done():
        j = sim.candidates()[0]
        sim.step(j, sim.machines(j)[-1])  # 바쁘든 아니든 항상 마지막 설비
    sim.schedule("last").validate(inst)


def test_imitation_learns_a_simple_label():
    """모방학습이 간단한 정답(첫 특징이 가장 큰 행동)을 배우는지."""
    torch.manual_seed(0)
    # 정답 = 첫 번째 특징이 가장 큰 행동.
    steps = []
    for _ in range(200):
        x = torch.randn(3, 2)
        steps.append(Step(x, 0, 0.0, int(x[:, 0].argmax())))
    net = SetScorer(2, hidden=16)
    hist = imitate(net, steps, epochs=40, lr=1e-2, log=lambda m: None)
    assert hist[-1] < hist[0]
    lp, _ = set_logp(net, steps, torch.tensor([s.label for s in steps]))
    assert lp.exp().mean() > 0.8


def test_ppo_prefers_the_action_with_the_better_outcome():
    """PPO가 makespan이 짧은 쪽 행동의 확률을 높이는지."""
    torch.manual_seed(0)
    x = torch.tensor([[1.0, 0.0], [0.0, 1.0]])

    def rollout(inst, policy, mode):
        with torch.no_grad():
            p = torch.softmax(policy(x[None])[0], -1)
        a = int(torch.multinomial(p, 1))
        return [Step(x, a, float(torch.log(p[a])))], 10.0 if a == 0 else 12.0  # 행동 0이 makespan이 더 짧음

    net = SetScorer(2, hidden=8)
    ppo(net, rollout, ["dummy"], iters=30, batch_instances=1, group=8, lr=1e-2, log=lambda m: None)
    with torch.no_grad():
        assert torch.softmax(net(x[None])[0], -1)[0] > 0.8
