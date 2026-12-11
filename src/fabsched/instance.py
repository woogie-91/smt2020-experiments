"""FJSP instance model shared by every experiment.

An instance is a set of lots (jobs). Each lot follows its product route: an
ordered list of operations. Each operation must run on one machine of its
tool group. By default every machine in a tool group is identical (same
processing time), which is the static core of the SMT2020 fab. An optional
per-machine time factor (``speed``) makes machines in a group unrelated in
speed, so choosing the machine matters (used from experiment 03 on).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Operation:
    job: int
    index: int  # position in the job's route (0-based)
    toolgroup: str
    proc_time: float  # minutes per lot
    step_id: str = ""  # original route step label, kept for traceability


@dataclass
class Job:
    id: int
    product: str
    ops: list[Operation]

    @property
    def total_work(self) -> float:
        return sum(op.proc_time for op in self.ops)


@dataclass
class Instance:
    name: str
    jobs: list[Job]
    machines: dict[str, list[str]]  # tool group -> machine ids
    meta: dict = field(default_factory=dict)
    # machine id -> time factor (processing time on that machine = proc_time * factor,
    # rounded to 0.1 minute). Missing machines have factor 1.0.
    speed: dict[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for job in self.jobs:
            for op in job.ops:
                if op.toolgroup not in self.machines:
                    raise ValueError(
                        f"job {job.id} op {op.index}: unknown tool group {op.toolgroup!r}"
                    )
                if not self.machines[op.toolgroup]:
                    raise ValueError(f"tool group {op.toolgroup!r} has no machines")
                if op.proc_time < 0:
                    raise ValueError(f"job {job.id} op {op.index}: negative processing time")

    def eligible(self, op: Operation) -> list[str]:
        return self.machines[op.toolgroup]

    def proc(self, op: Operation, machine: str) -> float:
        """Processing time of ``op`` on ``machine``."""
        f = self.speed.get(machine, 1.0)
        return op.proc_time if f == 1.0 else round(op.proc_time * f, 1)

    def min_proc(self, op: Operation) -> float:
        return min(self.proc(op, m) for m in self.machines[op.toolgroup])

    def identical(self, group: str) -> bool:
        """True if every machine of the group has the same speed."""
        return len({self.speed.get(m, 1.0) for m in self.machines[group]}) == 1

    @property
    def n_ops(self) -> int:
        return sum(len(j.ops) for j in self.jobs)

    @property
    def used_toolgroups(self) -> list[str]:
        return sorted({op.toolgroup for j in self.jobs for op in j.ops})

    def summary(self) -> dict:
        return {
            "name": self.name,
            "jobs": len(self.jobs),
            "operations": self.n_ops,
            "toolgroups_used": len(self.used_toolgroups),
            "machines_used": sum(len(self.machines[g]) for g in self.used_toolgroups),
        }

    def to_json(self, path: str | Path) -> None:
        data = {
            "name": self.name,
            "meta": self.meta,
            "machines": self.machines,
            "speed": self.speed,
            "jobs": [
                {"id": j.id, "product": j.product, "ops": [asdict(op) for op in j.ops]}
                for j in self.jobs
            ],
        }
        Path(path).write_text(json.dumps(data, indent=1, ensure_ascii=False))

    @classmethod
    def from_json(cls, path: str | Path) -> "Instance":
        data = json.loads(Path(path).read_text())
        jobs = [
            Job(j["id"], j["product"], [Operation(**op) for op in j["ops"]])
            for j in data["jobs"]
        ]
        return cls(data["name"], jobs, data["machines"], data.get("meta", {}), data.get("speed", {}))


def makespan_lower_bound(inst: Instance) -> float:
    """A simple valid lower bound on makespan.

    max of (a) the longest single lot's total work and (b) for each tool
    group, its total load divided by its machine count. Each operation counts
    with its fastest machine, so the bound stays valid when speeds differ.
    """
    job_bound = max((sum(inst.min_proc(op) for op in j.ops) for j in inst.jobs), default=0.0)
    load: dict[str, float] = {}
    for j in inst.jobs:
        for op in j.ops:
            load[op.toolgroup] = load.get(op.toolgroup, 0.0) + inst.min_proc(op)
    group_bound = max(
        (load[g] / len(inst.machines[g]) for g in load), default=0.0
    )
    return max(job_bound, group_bound)
