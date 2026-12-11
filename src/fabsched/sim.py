"""Step-by-step schedule builder shared by the learning experiments (03-06).

``SerialSim`` builds a schedule one decision at a time: pick a lot, pick a
machine for its next operation, and the operation starts as early as the lot
and the machine allow (a semi-active schedule, appended at the end of the
machine's sequence). Unlike the event simulation in ``dispatch``, a machine
that is still busy may be chosen, which matters when machines differ in
speed: waiting for a fast machine can beat starting on a slow one.

Candidate lots follow the non-delay idea: t* is the earliest time any
remaining operation could start, and the candidates are the lots that could
start at t*. Learned policies (and the rules below) choose among them.
"""

from __future__ import annotations

from collections.abc import Callable

from .instance import Instance, Operation
from .schedule import Assignment, Schedule

EPS = 1e-9


class SerialSim:
    def __init__(self, inst: Instance):
        if inst.downtime:
            raise NotImplementedError("SerialSim does not model PM or breakdowns; use dispatch()")
        self.inst = inst
        self.jobs = inst.jobs
        self.n = len(inst.jobs)
        self.next_idx = [0] * self.n
        self.ready = [j.release for j in inst.jobs]
        self.free = {m: 0.0 for ms in inst.machines.values() for m in ms}
        self.machine_order = {m: i for ms in inst.machines.values() for i, m in enumerate(ms)}
        self.suffix_work = [
            [sum(op.proc_time for op in j.ops[i:]) for i in range(len(j.ops))] + [0.0] for j in inst.jobs
        ]
        self.total_ops = inst.n_ops
        self.done_ops = 0
        self.assignments: list[Assignment] = []
        self.mean_proc = max(sum(op.proc_time for j in inst.jobs for op in j.ops) / max(self.total_ops, 1), 1e-9)
        self.mean_job_work = max(sum(j.total_work for j in inst.jobs) / max(self.n, 1), 1e-9)

    # --- state -------------------------------------------------------------
    def done(self) -> bool:
        return self.done_ops == self.total_ops

    def op(self, j: int) -> Operation | None:
        ops = self.jobs[j].ops
        return ops[self.next_idx[j]] if self.next_idx[j] < len(ops) else None

    def machines(self, j: int) -> list[str]:
        return self.inst.machines[self.op(j).toolgroup]

    def est(self, j: int, m: str) -> float:
        return max(self.ready[j], self.free[m])

    def eft(self, j: int, m: str) -> float:
        return self.est(j, m) + self.inst.proc(self.op(j), m)

    def lot_est(self, j: int) -> float:
        return min(self.est(j, m) for m in self.machines(j))

    def open_lots(self) -> list[int]:
        return [j for j in range(self.n) if self.next_idx[j] < len(self.jobs[j].ops)]

    def t_star(self) -> float:
        return min(self.lot_est(j) for j in self.open_lots())

    def candidates(self) -> list[int]:
        lots = self.open_lots()
        est = {j: self.lot_est(j) for j in lots}
        t = min(est.values())
        return [j for j in lots if est[j] <= t + EPS]

    def queue_work(self, t: float) -> dict[str, float]:
        """Nominal work of lots whose next op is at each group and ready by t."""
        q = {g: 0.0 for g in self.inst.machines}
        for j in self.open_lots():
            if self.ready[j] <= t + EPS:
                op = self.op(j)
                q[op.toolgroup] += op.proc_time
        return q

    def best_machine(self, j: int) -> str:
        """Earliest finish, then earliest start, then machine order."""
        return min(self.machines(j), key=lambda m: (self.eft(j, m), self.est(j, m), self.machine_order[m]))

    # --- action ------------------------------------------------------------
    def step(self, j: int, m: str) -> float:
        op = self.op(j)
        if m not in self.inst.machines[op.toolgroup]:
            raise ValueError(f"machine {m} cannot run job {j} op {op.index}")
        start = self.est(j, m)
        end = start + self.inst.proc(op, m)
        self.assignments.append(Assignment(j, op.index, m, start, end))
        self.ready[j] = end
        self.free[m] = start + self.inst.occupy(op, m)  # earlier than end on a cascading tool
        self.next_idx[j] += 1
        self.done_ops += 1
        return end

    def makespan(self) -> float:
        return max((a.end for a in self.assignments), default=0.0)

    def schedule(self, method: str) -> Schedule:
        return Schedule(self.inst.name, method, list(self.assignments))


# Lot rules for the serial builder: key(sim, job, t*, queue_work), lowest first.
LotKey = Callable[[SerialSim, int, float, dict], tuple]


def _winq(sim: SerialSim, j: int, q: dict) -> float:
    ops = sim.jobs[j].ops
    k = sim.next_idx[j] + 1
    if k >= len(ops):
        return 0.0
    g = ops[k].toolgroup
    return q[g] / len(sim.inst.machines[g])


def _next_pt(sim: SerialSim, j: int) -> float:
    ops = sim.jobs[j].ops
    k = sim.next_idx[j] + 1
    return ops[k].proc_time if k < len(ops) else 0.0


LOT_RULES: dict[str, LotKey] = {
    "FIFO": lambda s, j, t, q: (s.ready[j], j),
    "SPT": lambda s, j, t, q: (s.op(j).proc_time, s.ready[j], j),
    "LPT": lambda s, j, t, q: (-s.op(j).proc_time, s.ready[j], j),
    "MWKR": lambda s, j, t, q: (-s.suffix_work[j][s.next_idx[j]], s.ready[j], j),
    "LWKR": lambda s, j, t, q: (s.suffix_work[j][s.next_idx[j]], s.ready[j], j),
    "MOR": lambda s, j, t, q: (-(len(s.jobs[j].ops) - s.next_idx[j]), s.ready[j], j),
    "PT/TWKR": lambda s, j, t, q: (s.op(j).proc_time / max(s.suffix_work[j][s.next_idx[j]], 1e-9), s.ready[j], j),
    "MWKR-PT": lambda s, j, t, q: (-(s.suffix_work[j][s.next_idx[j]] - s.op(j).proc_time), s.ready[j], j),
    "PT+WINQ": lambda s, j, t, q: (s.op(j).proc_time + _winq(s, j, q), s.ready[j], j),
    "2PT+WINQ+NPT": lambda s, j, t, q: (2 * s.op(j).proc_time + _winq(s, j, q) + _next_pt(s, j), s.ready[j], j),
}


def pick_lot(sim: SerialSim, rule: str, cands: list[int] | None = None) -> int:
    cands = cands if cands is not None else sim.candidates()
    t = sim.t_star()
    q = sim.queue_work(t)
    key = LOT_RULES[rule]
    return min(cands, key=lambda j: key(sim, j, t, q))


def run_rule(inst: Instance, rule: str, machine_policy: Callable[[SerialSim, int], str] | None = None) -> Schedule:
    """Build a whole schedule with a lot rule and earliest-finish machines
    (or ``machine_policy``)."""
    sim = SerialSim(inst)
    while not sim.done():
        j = pick_lot(sim, rule)
        m = machine_policy(sim, j) if machine_policy else sim.best_machine(j)
        sim.step(j, m)
    return sim.schedule(f"serial:{rule}")
