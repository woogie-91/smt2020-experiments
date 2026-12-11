"""Rule-selection policy for experiment 04.

At every decision with two or more candidate lots, the policy picks one of
the lot rules of the step-by-step builder; the rule picks the lot, and the
lot goes to the machine where it finishes earliest. Each rule is one action
row: which rule it is (one-hot), the shop state (shared context), and the
lot that rule would pick. When every rule picks the same lot there is
nothing to decide and no step is recorded.
"""

from __future__ import annotations

import random

import torch

from fabsched.instance import makespan_lower_bound
from fabsched.learn.ppo import Step, act
from fabsched.sim import LOT_RULES, SerialSim, _winq

RULE_NAMES = list(LOT_RULES)
N_FEATURES = len(RULE_NAMES) + 5 + 6


def rule_rows(sim: SerialSim, cands: list[int], lb: float, max_len: int) -> tuple[list[int], torch.Tensor]:
    t = sim.t_star()
    q = sim.queue_work(t)
    picks = [min(cands, key=lambda j, k=LOT_RULES[r]: k(sim, j, t, q)) for r in RULE_NAMES]
    mp = sim.mean_proc
    per_machine = [q[g] / len(ms) / mp for g, ms in sim.inst.machines.items()]
    ctx = [sim.done_ops / sim.total_ops, t / lb, len(cands) / sim.n,
           sum(per_machine) / len(per_machine), max(per_machine)]
    rows = []
    for i, j in enumerate(picks):
        op = sim.op(j)
        lot = [
            op.proc_time / mp,
            sim.suffix_work[j][sim.next_idx[j]] / sim.mean_job_work,
            (len(sim.jobs[j].ops) - sim.next_idx[j]) / max_len,
            _winq(sim, j, q) / mp,
            (t - sim.ready[j]) / mp,
            picks.count(j) / len(picks),
        ]
        onehot = [0.0] * len(RULE_NAMES)
        onehot[i] = 1.0
        rows.append(onehot + ctx + lot)
    return picks, torch.tensor(rows, dtype=torch.float32)


def rollout(inst, policy, mode: str, seed: int = 0):
    """mode: 'sample' / 'greedy' (policy), 'random' (uniform rule each step),
    or a rule name (that rule every step). Returns (steps, schedule, rule counts)."""
    sim = SerialSim(inst)
    lb = makespan_lower_bound(inst)
    max_len = max(len(j.ops) for j in inst.jobs)
    rng = random.Random(seed)
    steps: list[Step] = []
    counts = {r: 0 for r in RULE_NAMES}
    while not sim.done():
        cands = sim.candidates()
        if len(cands) == 1:
            j = cands[0]
        else:
            picks, x = rule_rows(sim, cands, lb, max_len)
            if len(set(picks)) == 1:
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
        sim.step(j, sim.best_machine(j))
    return steps, sim.schedule(f"rulesel:{mode}"), counts
