"""Schedule representation and a feasibility checker used by every method."""

from __future__ import annotations

from dataclasses import dataclass

from .instance import Instance

EPS = 1e-6


@dataclass(frozen=True)
class Assignment:
    job: int
    op_index: int
    machine: str
    start: float
    end: float


@dataclass
class Schedule:
    instance_name: str
    method: str
    assignments: list[Assignment]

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
            prev_end = 0.0
            for op in job.ops:
                a = by_op[(job.id, op.index)]
                if a.machine not in inst.eligible(op):
                    raise ValueError(f"job {job.id} op {op.index} on ineligible machine {a.machine}")
                if abs((a.end - a.start) - inst.proc(op, a.machine)) > EPS:
                    raise ValueError(f"job {job.id} op {op.index} has wrong duration")
                if a.start < prev_end - EPS:
                    raise ValueError(f"job {job.id} op {op.index} starts before its predecessor ends")
                prev_end = a.end

        per_machine: dict[str, list[Assignment]] = {}
        for a in self.assignments:
            per_machine.setdefault(a.machine, []).append(a)
        for m, items in per_machine.items():
            items.sort(key=lambda a: a.start)
            for x, y in zip(items, items[1:]):
                if y.start < x.end - EPS:
                    raise ValueError(f"machine {m} overlap: {x} and {y}")
