"""Exact makespan MILP for the FJSP (experiment 02).

The model is built once in a solver-neutral form (columns and rows), then
solved by HiGHS (highspy) or by OR-Tools' MIP interface (pywraplp, SCIP by
default), so both solvers get exactly the same formulation.

Variables
    s[o]      start time of operation o
    x[o,m]    1 if o runs on machine m of its tool group
    z[a,b]    1 if a and b share a machine (same tool group, different lots)
    y[a,b]    1 if a goes before b when they share a machine
    C         makespan (objective)

Constraints
    sum_m x[o,m] = 1                                  every op gets one machine
    s[o_next] >= s[o] + p[o]                          route order inside a lot
    z[a,b] >= x[a,m] + x[b,m] - 1        for all m    shared-machine indicator
    s[b] >= s[a] + p[a] - M(1 - y[a,b]) - M(1 - z[a,b])
    s[a] >= s[b] + p[b] - M y[a,b]      - M(1 - z[a,b])
    C >= s[last op] + p[last op],  C >= simple lower bound

p[o] is the processing time on the chosen machine, sum_m p[o,m] x[o,m], so
machines in a group may differ in speed. When a group's machines are
identical, many solutions are copies with machines renamed. Symmetry
breaking: in a fixed order of the group's operations, the k-th operation
may only use machines 0..k. ``candidates`` (experiment 03) instead limits
each operation to a short list of machines picked by a policy.

M is the makespan of a warm-start schedule (the best dispatching rule),
which is also given to the solver as its starting incumbent.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from itertools import combinations

from .instance import Instance, Operation, makespan_lower_bound
from .schedule import Assignment, Schedule

INF = float("inf")


@dataclass
class SolveResult:
    schedule: Schedule
    solver: str
    status: str  # "optimal" or "time_limit"
    makespan: float
    bound: float  # best proven lower bound on makespan
    gap_pct: float  # (makespan - bound) / makespan
    seconds: float
    n_vars: int
    n_rows: int


@dataclass
class Model:
    lb: list[float] = field(default_factory=list)
    ub: list[float] = field(default_factory=list)
    integer: list[bool] = field(default_factory=list)
    rows: list[tuple[float, float, list[int], list[float]]] = field(default_factory=list)
    cmax: int = -1
    s: dict = field(default_factory=dict)  # (job, idx) -> col
    x: dict = field(default_factory=dict)  # (job, idx, machine) -> col
    pairs: dict = field(default_factory=dict)  # (ka, kb) -> (y col, z col or -1)
    simple_lb: float = 0.0
    warm: list[float] | None = None

    def col(self, lb: float, ub: float, integer: bool) -> int:
        self.lb.append(lb)
        self.ub.append(ub)
        self.integer.append(integer)
        return len(self.lb) - 1

    def row(self, lo: float, hi: float, idx: list[int], val: list[float]) -> None:
        self.rows.append((lo, hi, idx, val))


def group_ops(inst: Instance) -> dict[str, list[Operation]]:
    groups: dict[str, list[Operation]] = {}
    for j in inst.jobs:
        for op in j.ops:
            groups.setdefault(op.toolgroup, []).append(op)
    for ops in groups.values():
        ops.sort(key=lambda o: (o.job, o.index))
    return groups


def allowed_machines(inst: Instance, groups, candidates: dict | None = None) -> dict:
    """Machines each operation may use in the model.

    Identical groups get symmetry breaking (the k-th op of the group may only
    use machines 0..k) unless ``candidates`` restricts the choice instead.
    ``candidates`` maps (job, op index) to a list of machines (the Top-K
    reduction of experiment 03); ops not in it keep every machine."""
    allowed = {}
    for g, ops in groups.items():
        machines = inst.machines[g]
        sym = candidates is None and inst.identical(g)
        for k, op in enumerate(ops):
            key = (op.job, op.index)
            if sym:
                allowed[key] = machines[: k + 1]
            elif candidates is not None and key in candidates:
                allowed[key] = [m for m in machines if m in candidates[key]]
            else:
                allowed[key] = list(machines)
    return allowed


def build_model(
    inst: Instance, warm_start: Schedule | None = None, candidates: dict | None = None
) -> Model:
    inst.require_plain("the MILP")
    groups = group_ops(inst)
    allowed = allowed_machines(inst, groups, candidates)
    md = Model(simple_lb=makespan_lower_bound(inst))
    big_m = (
        warm_start.makespan
        if warm_start
        else sum(max(inst.proc(op, m) for m in inst.machines[op.toolgroup]) for j in inst.jobs for op in j.ops)
    )

    def p(op: Operation, m: str) -> float:
        return inst.proc(op, m)

    md.cmax = md.col(md.simple_lb, big_m, False)
    for j in inst.jobs:
        for op in j.ops:
            pmin = min(p(op, m) for m in allowed[(op.job, op.index)])
            md.s[(op.job, op.index)] = md.col(0.0, big_m - pmin, False)

    for g, ops in groups.items():
        for op in ops:
            ms = allowed[(op.job, op.index)]
            for m in ms:
                md.x[(op.job, op.index, m)] = md.col(0.0, 1.0, True)
            md.row(1.0, 1.0, [md.x[(op.job, op.index, m)] for m in ms], [1.0] * len(ms))

    def dur(op: Operation) -> tuple[list[int], list[float]]:
        """Columns and coefficients of -p(op) as a sum over its machines."""
        ms = allowed[(op.job, op.index)]
        return [md.x[(op.job, op.index, m)] for m in ms], [-p(op, m) for m in ms]

    for j in inst.jobs:
        for a, b in zip(j.ops, j.ops[1:]):
            xi, xv = dur(a)
            md.row(0.0, INF, [md.s[(b.job, b.index)], md.s[(a.job, a.index)], *xi], [1.0, -1.0, *xv])
        last = j.ops[-1]
        xi, xv = dur(last)
        md.row(0.0, INF, [md.cmax, md.s[(last.job, last.index)], *xi], [1.0, -1.0, *xv])

    for g, ops in groups.items():
        machines = inst.machines[g]
        for a, b in combinations(ops, 2):
            if a.job == b.job:
                continue  # same lot: already ordered by the route
            ka, kb = (a.job, a.index), (b.job, b.index)
            shared = [m for m in allowed[ka] if m in allowed[kb]]
            if not shared:
                continue
            sa, sb = md.s[ka], md.s[kb]
            ai, av = dur(a)
            bi, bv = dur(b)
            y = md.col(0.0, 1.0, True)
            if len(machines) == 1:  # always on the same machine: no z needed
                z = -1
                md.row(-big_m, INF, [sb, sa, *ai, y], [1.0, -1.0, *av, -big_m])
                md.row(0.0, INF, [sa, sb, *bi, y], [1.0, -1.0, *bv, big_m])
            else:
                z = md.col(0.0, 1.0, True)
                for m in shared:
                    md.row(-1.0, INF, [z, md.x[(*ka, m)], md.x[(*kb, m)]], [1.0, -1.0, -1.0])
                md.row(-2 * big_m, INF, [sb, sa, *ai, y, z], [1.0, -1.0, *av, -big_m, -big_m])
                md.row(-big_m, INF, [sa, sb, *bi, y, z], [1.0, -1.0, *bv, big_m, -big_m])
            md.pairs[(ka, kb)] = (y, z)

    if warm_start is not None:
        md.warm = _warm_vector(inst, warm_start, groups, md, symmetric=candidates is None)
    return md


def canonical_rename(inst: Instance, sched: Schedule, groups) -> dict[str, str]:
    """Rename machines of identical groups in first-use order, so a schedule
    obeys the symmetry breaking. Other groups keep their machine names."""
    by_op = {(a.job, a.op_index): a for a in sched.assignments}
    rename: dict[str, str] = {}
    for g, ops in groups.items():
        machines = inst.machines[g]
        if not inst.identical(g):
            rename.update({m: m for m in machines})
            continue
        mapping: dict[str, str] = {}
        for op in ops:
            orig = by_op[(op.job, op.index)].machine
            if orig not in mapping:
                mapping[orig] = machines[len(mapping)]
        rename.update(mapping)
    return rename


def _warm_vector(inst: Instance, sched: Schedule, groups, md: Model, symmetric: bool) -> list[float] | None:
    """Map a schedule onto the columns. Returns None if the schedule uses a
    machine the model does not allow (then the solver starts cold)."""
    by_op = {(a.job, a.op_index): a for a in sched.assignments}
    rename = canonical_rename(inst, sched, groups) if symmetric else {}
    col = [0.0] * len(md.lb)
    col[md.cmax] = sched.makespan
    for k, c in md.s.items():
        col[c] = by_op[k].start
        if (*k, rename.get(by_op[k].machine, by_op[k].machine)) not in md.x:
            return None
    for (job, idx, m), c in md.x.items():
        a = by_op[(job, idx)]
        col[c] = 1.0 if rename.get(a.machine, a.machine) == m else 0.0
    for (ka, kb), (y, z) in md.pairs.items():
        a, b = by_op[ka], by_op[kb]
        col[y] = 1.0 if (a.start, ka) < (b.start, kb) else 0.0
        if z >= 0:
            col[z] = 1.0 if a.machine == b.machine else 0.0
    return col


def schedule_from_sequence(inst: Instance, machine_of: dict, order_key: dict, method: str) -> Schedule:
    """Rebuild exact start times from a machine assignment and a per-machine
    order (each op as early as possible). This removes solver round-off, and
    the result is never longer than the solution it came from."""
    ops = {(op.job, op.index): op for j in inst.jobs for op in j.ops}
    queues: dict[str, list] = {}
    for k, m in machine_of.items():
        queues.setdefault(m, []).append(k)
    for m in queues:
        queues[m].sort(key=lambda k: order_key[k])
    pos = {m: 0 for m in queues}
    machine_free = {m: 0.0 for m in queues}
    next_op = {j.id: 0 for j in inst.jobs}
    job_free = {j.id: 0.0 for j in inst.jobs}
    out: list[Assignment] = []
    remaining = len(ops)
    while remaining:
        progressed = False
        for m, seq in queues.items():
            while pos[m] < len(seq):
                job, idx = seq[pos[m]]
                if next_op[job] != idx:
                    break  # waits for its predecessor in the lot
                op = ops[(job, idx)]
                start = max(machine_free[m], job_free[job])
                end = start + inst.proc(op, m)
                out.append(Assignment(job, idx, m, start, end))
                machine_free[m] = job_free[job] = end
                next_op[job] += 1
                pos[m] += 1
                remaining -= 1
                progressed = True
        if not progressed:
            raise RuntimeError("machine sequences deadlock; the order is not consistent")
    return Schedule(inst.name, method, out)


def _result(inst, md, col, solver, status, bound, secs) -> SolveResult:
    machine_of = {(job, idx): m for (job, idx, m), c in md.x.items() if col[c] > 0.5}
    order_key = {k: (round(col[c], 6), k) for k, c in md.s.items()}
    sched = schedule_from_sequence(inst, machine_of, order_key, solver)
    ms = sched.makespan
    bound = min(max(bound, md.simple_lb), ms)
    if bound >= ms - 1e-6:
        status = "optimal"
    return SolveResult(
        schedule=sched,
        solver=solver,
        status=status,
        makespan=ms,
        bound=bound,
        gap_pct=100 * (ms - bound) / ms if ms else 0.0,
        seconds=secs,
        n_vars=len(md.lb),
        n_rows=len(md.rows),
    )


def solve_highs(inst: Instance, md: Model, time_limit: float = 60.0, threads: int = 1) -> SolveResult:
    import highspy

    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    h.setOptionValue("time_limit", float(time_limit))
    h.setOptionValue("threads", int(threads))
    h.setOptionValue("random_seed", 0)
    inf = highspy.kHighsInf
    for i, (lo, hi) in enumerate(zip(md.lb, md.ub)):
        h.addCol(1.0 if i == md.cmax else 0.0, lo, hi, 0, [], [])
        if md.integer[i]:
            h.changeColIntegrality(i, highspy.HighsVarType.kInteger)
    for lo, hi, idx, val in md.rows:
        h.addRow(lo, inf if hi == INF else hi, len(idx), idx, val)
    if md.warm is not None:
        sol = highspy.HighsSolution()
        sol.col_value = md.warm
        h.setSolution(sol)

    t0 = time.perf_counter()
    h.run()
    secs = time.perf_counter() - t0
    info = h.getInfo()
    if info.primal_solution_status == 0:
        raise RuntimeError(f"HiGHS found no feasible solution: {h.modelStatusToString(h.getModelStatus())}")
    status = "optimal" if h.getModelStatus() == highspy.HighsModelStatus.kOptimal else "time_limit"
    return _result(inst, md, list(h.getSolution().col_value), "HiGHS", status, info.mip_dual_bound, secs)


def solve_ortools_mip(
    inst: Instance, md: Model, time_limit: float = 60.0, threads: int = 1, backend: str = "SCIP"
) -> SolveResult:
    from ortools.linear_solver import pywraplp

    solver = pywraplp.Solver.CreateSolver(backend)
    if solver is None:
        raise RuntimeError(f"OR-Tools backend {backend} not available")
    solver.SetTimeLimit(int(time_limit * 1000))
    solver.SetNumThreads(int(threads))
    v = [
        solver.IntVar(lo, hi, "") if integer else solver.NumVar(lo, hi, "")
        for lo, hi, integer in zip(md.lb, md.ub, md.integer)
    ]
    for lo, hi, idx, val in md.rows:
        ct = solver.Constraint(lo, solver.infinity() if hi == INF else hi)
        for i, a in zip(idx, val):
            ct.SetCoefficient(v[i], a)
    solver.Minimize(v[md.cmax])
    if md.warm is not None:
        solver.SetHint(v, md.warm)

    t0 = time.perf_counter()
    code = solver.Solve()
    secs = time.perf_counter() - t0
    if code not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
        raise RuntimeError(f"OR-Tools {backend} found no feasible solution (code {code})")
    col = [var.solution_value() for var in v]
    status = "optimal" if code == pywraplp.Solver.OPTIMAL else "time_limit"
    bound = solver.Objective().BestBound()
    return _result(inst, md, col, f"OR-Tools {backend}", status, bound, secs)
