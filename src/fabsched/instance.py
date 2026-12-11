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
    proc_time: float  # minutes per lot (per batch for a batch operation)
    step_id: str = ""  # original route step label, kept for traceability
    # Batch operation: up to batch_max lots of the same product and step run
    # together on one machine, taking proc_time for the whole batch.
    # batch_min is the smallest batch the dispatcher starts while more lots
    # can still arrive. 1/1 means an ordinary single-lot operation.
    batch_min: int = 1
    batch_max: int = 1
    # Cascading tool: the machine takes the next lot after occupy_time,
    # while this lot finishes after proc_time. None = occupied for proc_time.
    occupy_time: float | None = None

    @property
    def is_batch(self) -> bool:
        return self.batch_max > 1

    @property
    def occupy(self) -> float:
        return self.proc_time if self.occupy_time is None else self.occupy_time


@dataclass(frozen=True)
class Downtime:
    """A recurring down event (PM or breakdown) on every machine of a tool group.

    Each machine has its own timeline. ``kind``:

    - "calendar" (time-based PM): due ``first`` minutes after time 0, then
      every ``every`` minutes after the previous nominal due time.
    - "failure" (breakdown): first failure after ``first`` minutes, then
      ``every`` minutes (time to failure) after each repair ends.
    - "wafers" (counter-based PM): due once the machine has processed
      ``first`` wafers, then every ``every`` wafers more.

    ``every_dist``/``first_dist`` are "constant" or "exponential" (mean = the
    value); the repair is "constant", "uniform" (mean +- offset) or
    "exponential", in minutes. A due event waits for the machine's current
    run to end (no preemption); several due events are done one after another."""

    name: str
    toolgroup: str
    kind: str  # "calendar", "failure" or "wafers"
    every: float
    first: float
    repair_mean: float  # minutes
    repair_offset: float = 0.0
    repair_dist: str = "constant"
    every_dist: str = "constant"
    first_dist: str = "constant"


@dataclass
class Job:
    id: int
    product: str
    ops: list[Operation]
    release: float = 0.0  # earliest start of the first operation (minutes)
    due: float | None = None  # due date (minutes); None = no due date
    priority: int = 0  # higher = more urgent (SMT2020: regular 10, hot 20, super hot 30)
    lot_type: str = ""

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
    # PM and breakdowns, simulated by ``dispatch`` with random streams seeded
    # by ``downtime_seed`` (one stream per machine and event, so every rule
    # sees the same draws). Counter PMs count ``wafers_per_lot`` per lot.
    downtime: list[Downtime] = field(default_factory=list)
    downtime_seed: int = 0
    wafers_per_lot: int = 25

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
                if not 1 <= op.batch_min <= op.batch_max:
                    raise ValueError(f"job {job.id} op {op.index}: need 1 <= batch_min <= batch_max")
                if op.occupy_time is not None and not 0 <= op.occupy_time <= op.proc_time:
                    raise ValueError(f"job {job.id} op {op.index}: need 0 <= occupy_time <= proc_time")
        for d in self.downtime:
            if d.toolgroup not in self.machines:
                raise ValueError(f"downtime {d.name}: unknown tool group {d.toolgroup!r}")
            if d.kind not in ("calendar", "failure", "wafers") or d.every <= 0 or d.first < 0 or d.repair_mean < 0:
                raise ValueError(f"downtime {d.name}: bad kind or values")

    def batch_key(self, job: int, op: Operation) -> tuple[str, str, str]:
        """Lots may share a batch only with the same key (SMT2020 criterion:
        same product and same step)."""
        return (self.jobs[job].product, op.step_id or str(op.index), op.toolgroup)

    def eligible(self, op: Operation) -> list[str]:
        return self.machines[op.toolgroup]

    def proc(self, op: Operation, machine: str) -> float:
        """Processing time of ``op`` on ``machine``."""
        f = self.speed.get(machine, 1.0)
        return op.proc_time if f == 1.0 else round(op.proc_time * f, 1)

    def occupy(self, op: Operation, machine: str) -> float:
        """Time ``op`` blocks ``machine`` (shorter than ``proc`` on cascading tools)."""
        if op.occupy_time is None:
            return self.proc(op, machine)
        f = self.speed.get(machine, 1.0)
        return op.occupy_time if f == 1.0 else round(op.occupy_time * f, 1)

    def min_proc(self, op: Operation) -> float:
        return min(self.proc(op, m) for m in self.machines[op.toolgroup])

    def min_occupy(self, op: Operation) -> float:
        return min(self.occupy(op, m) for m in self.machines[op.toolgroup])

    def identical(self, group: str) -> bool:
        """True if every machine of the group has the same speed."""
        return len({self.speed.get(m, 1.0) for m in self.machines[group]}) == 1

    def require_plain(self, method: str) -> None:
        """Raise if the instance has batch steps or release times, which
        ``method`` does not model (only ``dispatch`` and ``SerialSim``'s
        release times do)."""
        if any(op.is_batch for j in self.jobs for op in j.ops):
            raise NotImplementedError(f"{method} does not model batch operations; build with batching=False")
        if any(j.release > 0 for j in self.jobs):
            raise NotImplementedError(f"{method} does not model release times; build with releases=False")
        if any(op.occupy_time is not None and op.occupy_time != op.proc_time for j in self.jobs for op in j.ops):
            raise NotImplementedError(f"{method} does not model cascading tools; build with cascading=False")
        if self.downtime:
            raise NotImplementedError(f"{method} does not model PM or breakdowns; build with downtime=None")
        # Due dates and priorities do not change feasibility, so they are allowed
        # (a makespan solver simply ignores them).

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
            "downtime": [asdict(d) for d in self.downtime],
            "downtime_seed": self.downtime_seed,
            "wafers_per_lot": self.wafers_per_lot,
            "jobs": [
                {
                    "id": j.id, "product": j.product, "release": j.release, "due": j.due,
                    "priority": j.priority, "lot_type": j.lot_type, "ops": [asdict(op) for op in j.ops],
                }
                for j in self.jobs
            ],
        }
        Path(path).write_text(json.dumps(data, indent=1, ensure_ascii=False))

    @classmethod
    def from_json(cls, path: str | Path) -> "Instance":
        data = json.loads(Path(path).read_text())
        jobs = [
            Job(
                j["id"], j["product"], [Operation(**op) for op in j["ops"]], j.get("release", 0.0),
                j.get("due"), j.get("priority", 0), j.get("lot_type", ""),
            )
            for j in data["jobs"]
        ]
        return cls(
            data["name"], jobs, data["machines"], data.get("meta", {}), data.get("speed", {}),
            [Downtime(**d) for d in data.get("downtime", [])], data.get("downtime_seed", 0),
            data.get("wafers_per_lot", 25),
        )


def makespan_lower_bound(inst: Instance) -> float:
    """A simple valid lower bound on makespan.

    max of (a) the longest single lot's total work and (b) for each tool
    group, its total load divided by its machine count. Each operation counts
    with its fastest machine, so the bound stays valid when speeds differ.
    A batch operation counts 1/batch_max of its time per lot (a full batch);
    a cascading operation counts the time it occupies the machine.
    With release times, a lot's bound starts at its release, and a tool group
    cannot start work before the earliest release of the lots that use it.
    """
    job_bound = max((j.release + sum(inst.min_proc(op) for op in j.ops) for j in inst.jobs), default=0.0)
    load: dict[str, float] = {}
    first: dict[str, float] = {}
    for j in inst.jobs:
        for op in j.ops:
            load[op.toolgroup] = load.get(op.toolgroup, 0.0) + inst.min_occupy(op) / op.batch_max
            first[op.toolgroup] = min(first.get(op.toolgroup, j.release), j.release)
    group_bound = max(
        (first[g] + load[g] / len(inst.machines[g]) for g in load), default=0.0
    )
    return max(job_bound, group_bound)
