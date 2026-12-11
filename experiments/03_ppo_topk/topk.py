"""Machine-choice policy for experiment 03.

The schedule is built with ``SerialSim``: a fixed lot rule picks which lot
goes next, and the policy picks the machine for its next operation. Each
eligible machine is one action row with these features:

    speed factor of the machine for this op (processing time / nominal)
    how long after t* the op could start on it        (/ mean processing time)
    how much later it would finish than the earliest finish  (")
    how much longer the op takes on it than on the fastest   (")
    1 if it gives the earliest finish, 1 if it is the fastest
    group size, queue work per machine at the group, the lot's remaining
    work, and the share of lots that are candidates now (shared context)

Ops of single-machine groups have no choice and are not decisions.
"""

from __future__ import annotations

import torch

from fabsched.learn.ppo import Step, act
from fabsched.sim import SerialSim, pick_lot

N_FEATURES = 10


def machine_features(sim: SerialSim, j: int, t: float, q: dict, n_cands: int) -> tuple[list[str], torch.Tensor]:
    op = sim.op(j)
    ms = sim.machines(j)
    mp = sim.mean_proc
    est = [sim.est(j, m) for m in ms]
    p = [sim.inst.proc(op, m) for m in ms]
    eft = [e + pp for e, pp in zip(est, p)]
    e_min, p_min = min(eft), min(p)
    g = op.toolgroup
    ctx = [
        len(ms) / 4,
        q[g] / len(ms) / mp,
        sim.suffix_work[j][sim.next_idx[j]] / sim.mean_job_work,
        n_cands / sim.n,
    ]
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
    """Build one schedule.

    mode: 'sample' / 'greedy' (policy picks), 'teacher' (teacher's machine is
    taken and recorded as the label), 'dagger' (policy picks greedily, the
    teacher's machine is recorded as the label), 'eft' (earliest finish, no
    policy). With ``topk`` > 0 also returns the policy's top-k machines per
    decision (the candidate lists for the reduced MILP).
    """
    sim = SerialSim(inst)
    steps: list[Step] = []
    cands_out: dict = {}
    while not sim.done():
        cands = sim.candidates()
        j = pick_lot(sim, lot_rule, cands)
        ms = sim.machines(j)
        if len(ms) == 1 or mode == "eft":
            sim.step(j, ms[0] if len(ms) == 1 else sim.best_machine(j))
            continue
        t = sim.t_star()
        ms, x = machine_features(sim, j, t, sim.queue_work(t), len(cands))
        key = (j, sim.next_idx[j])
        label = ms.index(teacher[key]) if teacher is not None else -1
        if mode == "teacher":
            a, lp = label, 0.0
        else:
            a, lp = act(policy, x, "sample" if mode == "sample" else "greedy")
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
