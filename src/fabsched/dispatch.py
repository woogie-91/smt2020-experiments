"""Dispatching rules (experiment 01).

A non-delay, event-driven simulation: whenever a machine is idle and lots
are waiting at its tool group, the rule picks the next lot. Machine choice
inside the tool group is the idle machine that runs the lot fastest, then
the one idle longest (lowest index on ties), so the rule only decides
*which lot goes next*.

A rule is a priority key ``key(entry, ctx) -> tuple``; the lowest key is
dispatched first. Single rules look at one attribute of the lot. Composite
rules combine several attributes, including the state of the shop (how much
work is queued where the lot goes next).
"""

from __future__ import annotations

import heapq
import random
from collections.abc import Callable
from dataclasses import dataclass

from .instance import Instance, Operation
from .schedule import Assignment, Schedule


@dataclass
class QueueEntry:
    job: int
    op: Operation
    arrival: float  # time the lot reached the tool group queue
    remaining_work: float  # this op + all later ops of the lot
    remaining_ops: int
    next_proc_time: float  # processing time of the lot's next op (0 if last)
    next_toolgroup: str | None  # tool group of the lot's next op
    tiebreak: float = 0.0  # used by RANDOM


@dataclass
class Context:
    """Shop state a rule can read at dispatch time."""

    t: float
    queue_work: dict[str, float]  # total processing time waiting per tool group
    n_machines: dict[str, int]
    mean_proc_time: float  # instance constants, used to normalize composites
    mean_job_work: float

    def winq(self, entry: QueueEntry) -> float:
        """Work In Next Queue, per machine of the next tool group."""
        g = entry.next_toolgroup
        if g is None:
            return 0.0
        return self.queue_work[g] / self.n_machines[g]


PriorityKey = Callable[[QueueEntry, Context], tuple]

# Job id is the last tie-breaker everywhere, so every rule is deterministic.
SINGLE_RULES: dict[str, PriorityKey] = {
    "FIFO": lambda e, c: (e.arrival, e.job),
    "SPT": lambda e, c: (e.op.proc_time, e.arrival, e.job),
    "LPT": lambda e, c: (-e.op.proc_time, e.arrival, e.job),
    "MWKR": lambda e, c: (-e.remaining_work, e.arrival, e.job),
    "LWKR": lambda e, c: (e.remaining_work, e.arrival, e.job),
    "MOR": lambda e, c: (-e.remaining_ops, e.arrival, e.job),
    "RANDOM": lambda e, c: (e.tiebreak, e.job),
}

COMPOSITE_RULES: dict[str, PriorityKey] = {
    # Short op relative to the lot's remaining work (SPT and MWKR together).
    "PT/TWKR": lambda e, c: (e.op.proc_time / max(e.remaining_work, 1e-9), e.arrival, e.job),
    # Most work remaining after this op, so a long current op does not count.
    "MWKR-PT": lambda e, c: (-(e.remaining_work - e.op.proc_time), e.arrival, e.job),
    # SPT that avoids feeding a congested next tool group.
    "PT+WINQ": lambda e, c: (e.op.proc_time + c.winq(e), e.arrival, e.job),
    # Holthaus & Rajendran (2000): also counts the next op's processing time.
    "2PT+WINQ+NPT": lambda e, c: (2 * e.op.proc_time + c.winq(e) + e.next_proc_time, e.arrival, e.job),
    # Lexicographic: MWKR first, SPT breaks ties.
    "MWKR>SPT": lambda e, c: (-e.remaining_work, e.op.proc_time, e.job),
}

RULES: dict[str, PriorityKey] = {**SINGLE_RULES, **COMPOSITE_RULES}


def weighted_rule(w_pt: float, w_wkr: float, w_winq: float, w_npt: float = 0.0) -> PriorityKey:
    """Linear composite on normalized attributes (weights tuned in
    experiments/01_dispatching_rules/tune.py). Lower score goes first:
    short op (+w_pt), much work left (-w_wkr), quiet next queue (+w_winq),
    short next op (+w_npt)."""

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
    m = sum(values) / len(values) if values else 0.0
    return m if m > 0 else 1.0


def dispatch(inst: Instance, rule: str, seed: int = 0, key: PriorityKey | None = None) -> Schedule:
    """Simulate ``rule`` (a name in RULES), or a custom ``key`` labelled ``rule``."""
    if key is None:
        if rule not in RULES:
            raise ValueError(f"unknown rule {rule!r}; choose from {sorted(RULES)}")
        key = RULES[rule]
    rng = random.Random(seed)

    jobs = {j.id: j for j in inst.jobs}
    suffix_work = {
        j.id: [sum(op.proc_time for op in j.ops[i:]) for i in range(len(j.ops))]
        for j in inst.jobs
    }
    queues: dict[str, list[QueueEntry]] = {g: [] for g in inst.machines}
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
            )
        )
        ctx.queue_work[op.toolgroup] += op.proc_time

    for job in inst.jobs:
        if job.ops:
            enqueue(job.id, 0, 0.0)

    events: list[tuple[float, int, int, str, str]] = []  # (end, job, op, group, machine)
    assignments: list[Assignment] = []
    t = 0.0
    while True:
        ctx.t = t
        # Dispatch everything that can start at time t.
        for group, queue in queues.items():
            idle = idle_since[group]
            while queue and idle:
                entry = min(queue, key=lambda e: key(e, ctx))
                queue.remove(entry)
                ctx.queue_work[group] -= entry.op.proc_time
                machine = min(
                    idle, key=lambda m: (inst.proc(entry.op, m), idle[m], machine_order[m])
                )
                del idle[machine]
                end = t + inst.proc(entry.op, machine)
                assignments.append(Assignment(entry.job, entry.op.index, machine, t, end))
                heapq.heappush(events, (end, entry.job, entry.op.index, group, machine))
        if not events:
            break
        # Advance to the next completion and release everything finishing then.
        t = events[0][0]
        while events and events[0][0] == t:
            _, job_id, op_index, group, machine = heapq.heappop(events)
            idle_since[group][machine] = t
            if op_index + 1 < len(jobs[job_id].ops):
                enqueue(job_id, op_index + 1, t)

    if any(queues.values()):
        raise RuntimeError("simulation ended with lots still waiting")
    return Schedule(inst.name, f"dispatch:{rule}", assignments)
