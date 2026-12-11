import pytest
import torch

from fabsched import make_toyfab, makespan_lower_bound
from fabsched.learn.nets import SetScorer
from fabsched.learn.ppo import Step, imitate, ppo, set_logp
from fabsched.sim import LOT_RULES, SerialSim, run_rule


@pytest.mark.parametrize("rule", list(LOT_RULES))
def test_serial_rules_give_feasible_schedules(rule):
    inst = make_toyfab(n_lots=6, route_len=8, seed=2, hetero=True)
    s = run_rule(inst, rule)
    s.validate(inst)
    assert s.makespan >= makespan_lower_bound(inst) - 1e-6


def test_serial_sim_may_wait_for_a_faster_machine():
    inst = make_toyfab(n_lots=4, route_len=5, seed=3, hetero=True)
    sim = SerialSim(inst)
    while not sim.done():
        j = sim.candidates()[0]
        sim.step(j, sim.machines(j)[-1])  # always the last machine, busy or not
    sim.schedule("last").validate(inst)


def test_imitation_learns_a_simple_label():
    torch.manual_seed(0)
    # Label = the action with the largest first feature.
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
    torch.manual_seed(0)
    x = torch.tensor([[1.0, 0.0], [0.0, 1.0]])

    def rollout(inst, policy, mode):
        with torch.no_grad():
            p = torch.softmax(policy(x[None])[0], -1)
        a = int(torch.multinomial(p, 1))
        return [Step(x, a, float(torch.log(p[a])))], 10.0 if a == 0 else 12.0  # action 0 is shorter

    net = SetScorer(2, hidden=8)
    ppo(net, rollout, ["dummy"], iters=30, batch_instances=1, group=8, lr=1e-2, log=lambda m: None)
    with torch.no_grad():
        assert torch.softmax(net(x[None])[0], -1)[0] > 0.8
