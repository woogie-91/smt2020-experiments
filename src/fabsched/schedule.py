"""Schedule representation and a feasibility checker used by every method."""

from __future__ import annotations

from dataclasses import dataclass, field

from .instance import Instance

EPS = 1e-6


@dataclass(frozen=True)
class Assignment:
    job: int
    op_index: int
    machine: str
    start: float
    end: float
    batch: int = -1  # assignments with the same batch id >= 0 run together


@dataclass
class Schedule:
    instance_name: str
    method: str
    assignments: list[Assignment]
    # Machine down periods (machine, start, end, event name): PM and breakdowns.
    downtime: list[tuple[str, float, float, str]] = field(default_factory=list)

    @property
    def makespan(self) -> float:
        return max((a.end for a in self.assignments), default=0.0)

    def validate(self, inst: Instance) -> None:
        """Raise ValueError if the schedule breaks any FJSP constraint."""
        by_op = {(a.job, a.op_index): a for a in self.assignments}
        expected = {(j.id, op.index) for j in inst.jobs for op in j.ops}
        missing = expected - by_op.keys()
        if missing:
            raise ValueError(f"{len(missing)} operations not scheduled, e.g. {sorted(missing)[:3]}")
        extra = by_op.keys() - expected
        if extra:
            raise ValueError(f"unknown operations scheduled: {sorted(extra)[:3]}")
        if len(by_op) != len(self.assignments):
            raise ValueError("an operation is scheduled more than once")

        for job in inst.jobs:
            prev_end = job.release  # the first op may not start before the lot is released
            for op in job.ops:
                a = by_op[(job.id, op.index)]
                if a.machine not in inst.eligible(op):
                    raise ValueError(f"job {job.id} op {op.index} on ineligible machine {a.machine}")
                if abs((a.end - a.start) - inst.proc(op, a.machine)) > EPS:
                    raise ValueError(f"job {job.id} op {op.index} has wrong duration")
                if a.start < prev_end - EPS:
                    raise ValueError(f"job {job.id} op {op.index} starts before its predecessor ends")
                prev_end = a.end

        # A batch is one machine occupation: same machine, start and end, at
        # most batch_max lots, all with the same batch key.
        ops = {(j.id, op.index): op for j in inst.jobs for op in j.ops}
        batches: dict[int, list[Assignment]] = {}
        for a in self.assignments:
            if a.batch >= 0:
                batches.setdefault(a.batch, []).append(a)
        for b, members in batches.items():
            first = members[0]
            if any((a.machine, a.start, a.end) != (first.machine, first.start, first.end) for a in members):
                raise ValueError(f"batch {b}: members differ in machine or time")
            op0 = ops[(first.job, first.op_index)]
            if len(members) > op0.batch_max:
                raise ValueError(f"batch {b}: {len(members)} lots exceed batch_max {op0.batch_max}")
            key = inst.batch_key(first.job, op0)
            if any(inst.batch_key(a.job, ops[(a.job, a.op_index)]) != key for a in members):
                raise ValueError(f"batch {b}: lots of different product or step")

        # Machine occupation: [start, start + occupy), which is shorter than
        # the lot's [start, end) on a cascading tool.
        per_machine: dict[str, list[tuple[float, float, Assignment]]] = {}
        seen_batches: set[int] = set()
        for a in self.assignments:
            if a.batch >= 0:
                if a.batch in seen_batches:
                    continue
                seen_batches.add(a.batch)
            busy_until = a.start + inst.occupy(ops[(a.job, a.op_index)], a.machine)
            per_machine.setdefault(a.machine, []).append((a.start, busy_until, a))
        # No lot may run on a machine while it is down.
        for down in self.downtime:
            per_machine.setdefault(down[0], []).append((down[1], down[2], down))
        for m, items in per_machine.items():
            items.sort(key=lambda x: x[0])
            for (_, x_end, x), (y_start, _, y) in zip(items, items[1:]):
                if y_start < x_end - EPS:
                    raise ValueError(f"machine {m} overlap: {x} and {y}")
