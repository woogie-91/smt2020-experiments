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

Lots with a release time enter their first queue at that time.

Cascading tools (``op.occupy_time`` < ``op.proc_time``): the machine takes
its next lot after ``occupy_time`` while the lot finishes after
``proc_time``.

PM and breakdowns (``inst.downtime``): a due event takes the machine down
when it is idle, or right after its current run (no preemption); the
repair keeps it down, then it takes lots again. Down periods are returned
in ``Schedule.downtime``.

Batch operations (``op.batch_max > 1``, e.g. SMT2020 diffusion furnaces):
the rule picks the leading lot, and the batch is filled with the
highest-priority waiting lots of the same batch key (same product and step),
up to ``batch_max``. When a batch may start is set by ``batch_policy``:

- A batch smaller than ``batch_min`` never starts while more lots of that
  key can still arrive. Once every remaining lot of the key is waiting, it
  starts at whatever size it has (otherwise those lots would never finish).
- "min": a batch of at least ``batch_min`` lots starts at once.
- "rate" (default): with s lots waiting and batch time P, starting now gives
  s / P lots per minute of machine time. Waiting for the n-th next known
  arrival at time a_n gives (s + n) / (P + a_n - t), the idle wait included.
  The batch waits if any n (up to batch_max - s) gives a higher rate, and
  starts otherwise. Known arrivals are lots now running the step just before
  the batch step and lots whose release time is set, so it looks one step
  ahead (a next-arrival look-ahead, in the spirit of Fowler et al.'s NACH).
"""

from __future__ import annotations

import heapq
import itertools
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
    batch_key: tuple | None = None  # set for batch operations only
    due: float = float("inf")  # lot due date (inf = none)
    priority: int = 0  # lot priority, higher = more urgent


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
    # Earliest due date (lots without a due date go last, then FIFO).
    "EDD": lambda e, c: (e.due, e.arrival, e.job),
}


def _critical_ratio(e: QueueEntry, c: Context) -> float:
    """Time left to the due date / work left; below 1 the lot is late at
    raw processing speed. Already-late lots rank by how late they are."""
    left = e.due - c.t
    return left / max(e.remaining_work, 1e-9) if left > 0 else left - 1e9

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
    # Slack: time to due date minus work left (least slack first).
    "SLACK": lambda e, c: (e.due - c.t - e.remaining_work, e.arrival, e.job),
    # Critical ratio: time to due date / work left (smallest first).
    "CR": lambda e, c: (_critical_ratio(e, c), e.arrival, e.job),
    # Due date first, then most work left after this op (for ties in EDD).
    "EDD>MWKR": lambda e, c: (e.due, -(e.remaining_work - e.op.proc_time), e.job),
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


BATCH_POLICIES = ("rate", "min")


def dispatch(
    inst: Instance,
    rule: str,
    seed: int = 0,
    key: PriorityKey | None = None,
    batch_policy: str = "rate",
    priority_first: bool = False,
) -> Schedule:
    """Simulate ``rule`` (a name in RULES), or a custom ``key`` labelled ``rule``.

    ``priority_first`` dispatches higher-priority lots first and uses the
    rule within a priority class (SMT2020 ranks "Highest Lotpriority" first
    on every tool group).

    ``batch_policy`` decides when a batch of at least ``batch_min`` lots
    starts: "min" starts it at once; "rate" waits if a known upcoming arrival
    would raise lots processed per minute of machine time, counting the idle
    wait (see the module docstring)."""
    if batch_policy not in BATCH_POLICIES:
        raise ValueError(f"unknown batch_policy {batch_policy!r}; choose from {BATCH_POLICIES}")
    if key is None:
        if rule not in RULES:
            raise ValueError(f"unknown rule {rule!r}; choose from {sorted(RULES)}")
        key = RULES[rule]
    if priority_first:
        base = key
        key = lambda e, c: (-e.priority, *base(e, c))  # noqa: E731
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
                batch_key=inst.batch_key(job_id, op) if op.is_batch else None,
                due=job.due if job.due is not None else float("inf"),
                priority=job.priority,
            )
        )
        # Machine time the lot will take: a batch op adds its per-lot share of
        # a full batch, a cascading op only the time it occupies the machine.
        ctx.queue_work[op.toolgroup] += op.occupy / op.batch_max

    # Lots that have not yet started each batch step, per batch key.
    pending: dict[tuple, int] = {}
    batch_op: dict[tuple, Operation] = {}
    for job in inst.jobs:
        for op in job.ops:
            if op.is_batch:
                k = inst.batch_key(job.id, op)
                pending[k] = pending.get(k, 0) + 1
                batch_op[k] = op

    def next_key(job_id: int, op_index: int) -> tuple | None:
        """Batch key of the op after ``op_index`` (-1 = before the first op)."""
        ops = jobs[job_id].ops
        if op_index + 1 >= len(ops) or not ops[op_index + 1].is_batch:
            return None
        return inst.batch_key(job_id, ops[op_index + 1])

    # Known arrival times at each batch step: lots running their previous step
    # (or waiting for release, when the batch step is their first op).
    incoming: dict[tuple, list[float]] = {}

    # (end, job, op, group, machine, [(job, op) of every lot in the run]);
    # a release is (release, job, -1, None, None, [(job, -1)]). On a cascading
    # tool a run gives two events: machine free (no lots) and lots done (no machine).
    events: list[tuple[float, int, int, str | None, str | None, list[tuple[int, int]]]] = []

    def push(event: tuple) -> None:
        heapq.heappush(events, event)
        for job_id, op_index in event[5]:
            k = next_key(job_id, op_index)
            if k is not None:
                incoming.setdefault(k, []).append(event[0])

    for job in inst.jobs:
        if not job.ops:
            continue
        if job.release > 0:
            push((job.release, job.id, -1, None, None, [(job.id, -1)]))
        else:
            enqueue(job.id, 0, 0.0)

    def batch_go(k: tuple, waiting_now: int, t: float) -> bool:
        """Start a batch of key ``k`` now with the lots waiting, or wait?"""
        op = batch_op[k]
        if waiting_now >= op.batch_max or waiting_now == pending[k]:
            return True  # full, or no more lots will ever come
        if waiting_now < op.batch_min:
            return False
        if batch_policy == "min":
            return True
        # "rate": compare lots per minute of machine time, now vs after
        # waiting (machine idle) for each of the next known arrivals.
        p = inst.min_proc(op)
        rate_now = waiting_now / p
        arrivals = sorted(a for a in incoming.get(k, []) if a >= t)[: op.batch_max - waiting_now]
        return all((waiting_now + n) / (p + a - t) <= rate_now + 1e-12 for n, a in enumerate(arrivals, 1))

    # --- PM and breakdowns (inst.downtime) ---------------------------------
    # (time, seq, "due" or "up", machine, downtime index). Each machine and
    # event has its own random stream, so the draws do not depend on the rule.
    down_events: list[tuple[float, int, str, str, int]] = []
    down_seq = itertools.count()
    group_of = {m: g for g, ms in inst.machines.items() for m in ms}
    streams: dict[tuple[str, int], random.Random] = {}
    pending_down: dict[str, list[int]] = {}  # due events waiting for the machine
    wafers_done: dict[tuple[str, int], float] = {}
    wafers_next: dict[tuple[str, int], float] = {}
    wafer_downs: dict[str, list[int]] = {}
    downtime_log: list[tuple[str, float, float, str]] = []

    def draw(dist: str, mean: float, offset: float, r: random.Random) -> float:
        if dist == "constant":
            return mean
        if dist == "exponential":
            return r.expovariate(1 / mean) if mean > 0 else 0.0
        if dist == "uniform":
            return r.uniform(mean - offset, mean + offset)
        raise ValueError(f"unknown distribution {dist!r}")

    for di, d in enumerate(inst.downtime):
        for m in inst.machines[d.toolgroup]:
            r = streams[(m, di)] = random.Random(f"{inst.downtime_seed}|{m}|{d.name}")
            first = draw(d.first_dist, d.first, 0.0, r)
            if d.kind == "wafers":
                wafers_done[(m, di)] = 0.0
                wafers_next[(m, di)] = first
            else:
                heapq.heappush(down_events, (first, next(down_seq), "due", m, di))
        if d.kind == "wafers":
            wafer_downs.setdefault(d.toolgroup, []).append(di)

    def go_down(m: str, di: int, t: float) -> None:
        d = inst.downtime[di]
        up = t + max(0.0, draw(d.repair_dist, d.repair_mean, d.repair_offset, streams[(m, di)]))
        idle_since[group_of[m]].pop(m, None)
        downtime_log.append((m, t, up, d.name))
        heapq.heappush(down_events, (up, next(down_seq), "up", m, di))

    def machine_free(group: str, m: str, t: float) -> None:
        """The machine ends a run or a repair: do a due PM/breakdown, or idle."""
        if pending_down.get(m):
            go_down(m, pending_down[m].pop(0), t)
        else:
            idle_since[group][m] = t

    def handle_down_event(kind: str, m: str, di: int, t: float) -> None:
        d = inst.downtime[di]
        r = streams[(m, di)]
        if kind == "up":
            if d.kind == "failure":  # next failure counts from the end of the repair
                heapq.heappush(down_events, (t + draw(d.every_dist, d.every, 0.0, r), next(down_seq), "due", m, di))
            machine_free(group_of[m], m, t)
            return
        if d.kind == "calendar":  # next PM counts from this nominal due time
            heapq.heappush(down_events, (t + draw(d.every_dist, d.every, 0.0, r), next(down_seq), "due", m, di))
        if m in idle_since[group_of[m]]:
            go_down(m, di, t)
        else:  # busy or already down: right after the current run or repair
            pending_down.setdefault(m, []).append(di)

    def count_wafers(group: str, m: str, n_lots: int) -> None:
        for di in wafer_downs.get(group, ()):
            k = (m, di)
            wafers_done[k] += n_lots * inst.wafers_per_lot
            if wafers_done[k] >= wafers_next[k]:
                pending_down.setdefault(m, []).append(di)  # done when this run ends
                while wafers_next[k] <= wafers_done[k]:
                    wafers_next[k] += inst.downtime[di].every

    # Events due at time 0 take their machines down before the first dispatch.
    while down_events and down_events[0][0] <= 0:
        _, _, kind, machine, di = heapq.heappop(down_events)
        handle_down_event(kind, machine, di, 0.0)

    assignments: list[Assignment] = []
    next_batch_id = 0
    t = 0.0
    while True:
        ctx.t = t
        # Dispatch everything that can start at time t.
        for group, queue in queues.items():
            idle = idle_since[group]
            while queue and idle:
                waiting: dict[tuple, int] = {}
                for e in queue:
                    if e.batch_key is not None:
                        waiting[e.batch_key] = waiting.get(e.batch_key, 0) + 1
                go = {k: batch_go(k, n, t) for k, n in waiting.items()}
                startable = [e for e in queue if e.batch_key is None or go[e.batch_key]]
                if not startable:
                    break  # only batches still waiting for more lots
                entry = min(startable, key=lambda e: key(e, ctx))
                if entry.batch_key is None:
                    run = [entry]
                    batch_id = -1
                else:
                    same = [e for e in queue if e.batch_key == entry.batch_key]
                    run = sorted(same, key=lambda e: key(e, ctx))[: entry.op.batch_max]
                    pending[entry.batch_key] -= len(run)
                    batch_id = next_batch_id
                    next_batch_id += 1
                for e in run:
                    queue.remove(e)
                    ctx.queue_work[group] -= e.op.occupy / e.op.batch_max
                machine = min(
                    idle, key=lambda m: (inst.proc(entry.op, m), idle[m], machine_order[m])
                )
                del idle[machine]
                if wafer_downs:
                    count_wafers(group, machine, len(run))
                end = t + inst.proc(entry.op, machine)
                free_at = t + inst.occupy(entry.op, machine)
                for e in run:
                    assignments.append(Assignment(e.job, e.op.index, machine, t, end, batch_id))
                members = [(e.job, e.op.index) for e in run]
                if free_at == end:
                    push((end, entry.job, entry.op.index, group, machine, members))
                else:  # cascading tool: machine free before the lot is done
                    push((free_at, entry.job, entry.op.index, group, machine, []))
                    push((end, entry.job, entry.op.index, None, None, members))
        waiting_lots = any(queues.values())
        if not events and (not waiting_lots or not down_events):
            break  # all done (PM/breakdowns alone do not keep the simulation going)
        # Advance to the next completion, release or down event and handle
        # everything then: lot events first, then machine down/up events.
        t = min(events[0][0] if events else float("inf"), down_events[0][0] if down_events else float("inf"))
        while events and events[0][0] == t:
            _, _, _, group, machine, members = heapq.heappop(events)
            if machine is not None:
                machine_free(group, machine, t)
            for job_id, op_index in members:
                k = next_key(job_id, op_index)
                if k is not None:
                    incoming[k].remove(t)
                if op_index + 1 < len(jobs[job_id].ops):
                    enqueue(job_id, op_index + 1, t)
        while down_events and down_events[0][0] == t:
            _, _, kind, machine, di = heapq.heappop(down_events)
            handle_down_event(kind, machine, di, t)

    if any(queues.values()):
        raise RuntimeError("simulation ended with lots still waiting")
    # Keep the down periods that began before the last lot finished.
    last = max((a.end for a in assignments), default=0.0)
    downtime = [x for x in downtime_log if x[1] < last]
    return Schedule(inst.name, f"dispatch:{rule}", assignments, downtime)
