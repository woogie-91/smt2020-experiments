"""Large neighbourhood search with CP-SAT, guided by a learned policy (exp 06).

Each LNS step frees a time window of the current schedule and lets CP-SAT
re-solve it, with a small fixed amount of solver work:

    ops that start before the window   keep their machine and start time
    ops that start inside the window   are free (any eligible machine, any time)
    ops that start after the window    keep their machine and their order on
                                       that machine, but may move in time

The new schedule is kept if its makespan is not longer. The policy picks
which of W candidate windows (spread over the current horizon) to free.
Each window is one action row:

    window position, share of all ops inside it, idle machine time inside
    it, share of its ops that are critical (zero slack), how often it was
    picked so far, the gain the last time it was picked, and progress.
"""

from __future__ import annotations

import random

import torch

from fabsched.cpsat import solve_cpsat
from fabsched.learn.ppo import Step, act
from fabsched.schedule import Schedule

N_FEATURES = 7
EPS = 1e-6


def windows(makespan: float, w: int, width: float) -> list[tuple[float, float]]:
    span = width * makespan
    return [(k * (makespan - span) / (w - 1), k * (makespan - span) / (w - 1) + span) for k in range(w)]


def slack(inst, sched: Schedule) -> dict:
    """Latest start minus start for every op, given the machine sequences."""
    by_op = {(a.job, a.op_index): a for a in sched.assignments}
    per_m: dict[str, list] = {}
    for a in sched.assignments:
        per_m.setdefault(a.machine, []).append(a)
    m_next = {}
    for items in per_m.values():
        items.sort(key=lambda a: a.start)
        for x, y in zip(items, items[1:]):
            m_next[(x.job, x.op_index)] = (y.job, y.op_index)
    n_ops = {j.id: len(j.ops) for j in inst.jobs}
    ms = sched.makespan
    ls: dict = {}
    for a in sorted(sched.assignments, key=lambda a: -a.start):
        k = (a.job, a.op_index)
        lf = ms
        if a.op_index + 1 < n_ops[a.job]:
            lf = min(lf, ls[(a.job, a.op_index + 1)])
        if k in m_next:
            lf = min(lf, ls[m_next[k]])
        ls[k] = lf - (a.end - a.start)
    return {k: ls[k] - by_op[k].start for k in by_op}


def window_features(inst, sched, wins, picked, last_gain, step, n_steps) -> torch.Tensor:
    ms = sched.makespan
    sl = slack(inst, sched)
    n = len(sched.assignments)
    machines = [m for ms_ in inst.machines.values() for m in ms_]
    rows = []
    for i, (t0, t1) in enumerate(wins):
        inside = [a for a in sched.assignments if t0 <= a.start <= t1]
        busy = sum(max(0.0, min(a.end, t1) - max(a.start, t0)) for a in sched.assignments)
        idle = 1.0 - busy / (len(machines) * max(t1 - t0, EPS))
        crit = sum(sl[(a.job, a.op_index)] < EPS for a in inside) / max(len(inside), 1)
        rows.append([(t0 + t1) / 2 / ms, len(inside) / n, idle, crit, picked[i] / max(n_steps, 1),
                     last_gain[i], step / n_steps])
    return torch.tensor(rows, dtype=torch.float32)


def free_window(inst, sched: Schedule, t0: float, t1: float):
    by_op = {(a.job, a.op_index): a for a in sched.assignments}

    def constrain(m, start, end, present, ticks):
        after: dict[str, list] = {}
        for k, a in by_op.items():
            if a.start < t0 - EPS:
                m.Add(present[(*k, a.machine)] == 1)
                m.Add(start[k] == ticks(a.start))
            elif a.start > t1 + EPS:
                m.Add(present[(*k, a.machine)] == 1)
                after.setdefault(a.machine, []).append(a)
        for items in after.values():
            items.sort(key=lambda a: a.start)
            for x, y in zip(items, items[1:]):
                m.Add(start[(y.job, y.op_index)] >= end[(x.job, x.op_index)])

    return constrain


def lns(inst, start: Schedule, policy, mode: str, n_steps: int = 20, w: int = 8, width: float = 0.25,
        work: float = 0.5, seed: int = 0):
    """mode: 'sample' / 'greedy' (policy picks the window), 'random', 'sweep'
    (windows in turn). Returns (steps, best schedule, makespan after each step)."""
    rng = random.Random(seed)
    cur = start
    picked = [0] * w
    last_gain = [0.0] * w
    steps: list[Step] = []
    trace = [cur.makespan]
    # Every machine allowed for every op: this turns off symmetry breaking, so
    # the current machine names stay valid when parts of the schedule are fixed.
    all_machines = {(op.job, op.index): inst.machines[op.toolgroup] for j in inst.jobs for op in j.ops}
    for k in range(n_steps):
        wins = windows(cur.makespan, w, width)
        if mode in ("sample", "greedy"):
            x = window_features(inst, cur, wins, picked, last_gain, k, n_steps)
            a, lp = act(policy, x, mode)
            steps.append(Step(x, a, lp))
        elif mode == "random":
            a = rng.randrange(w)
        else:
            a = k % w
        t0, t1 = wins[a]
        res = solve_cpsat(inst, cur, time_limit=30.0, threads=1, candidates=all_machines,
                          constrain=free_window(inst, cur, t0, t1), deterministic_time=work)
        gain = (cur.makespan - res.makespan) / cur.makespan
        picked[a] += 1
        last_gain[a] = 100 * gain
        if res.makespan <= cur.makespan + EPS:
            cur = res.schedule
        trace.append(cur.makespan)
    cur.method = f"lns:{mode}"
    return steps, cur, trace
