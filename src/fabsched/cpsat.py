"""OR-Tools CP-SAT model of the same FJSP (experiment 02).

CP-SAT is OR-Tools' constraint-programming solver. Instead of big-M
disjunctions it has native scheduling constraints: each operation gets one
optional interval per eligible machine, exactly one of them is present, and
each machine has a NoOverlap constraint. CP-SAT needs integer times, so
processing times are scaled (0.1 minute resolution by default). When
machines differ in speed, each optional interval has its own length.
"""

from __future__ import annotations

import time

from ortools.sat.python import cp_model

from .instance import Instance, makespan_lower_bound
from .milp import SolveResult, allowed_machines, canonical_rename, group_ops, schedule_from_sequence
from .schedule import Schedule


def solve_cpsat(
    inst: Instance,
    warm_start: Schedule | None = None,
    time_limit: float = 60.0,
    threads: int = 1,
    scale: int = 10,
    candidates: dict | None = None,
    constrain=None,
    deterministic_time: float | None = None,
) -> SolveResult:
    """``candidates`` limits machines per op as in ``build_model``.
    ``constrain(model, start, end, present, ticks)`` may add constraints
    (experiment 06 uses it to fix everything outside a neighbourhood)."""
    inst.require_plain("CP-SAT")
    def ticks(t: float) -> int:
        return int(round(t * scale))

    groups = group_ops(inst)
    allowed = allowed_machines(inst, groups, candidates)
    if warm_start:
        horizon = ticks(warm_start.makespan)
    else:
        horizon = sum(
            ticks(max(inst.proc(op, mm) for mm in inst.machines[op.toolgroup])) for j in inst.jobs for op in j.ops
        )
    m = cp_model.CpModel()

    start, end, present = {}, {}, {}
    machine_intervals: dict[str, list] = {}
    for g, ops in groups.items():
        for op in ops:
            key = (op.job, op.index)
            durs = {mach: ticks(inst.proc(op, mach)) for mach in allowed[key]}
            start[key] = m.NewIntVar(0, horizon - min(durs.values()), "")
            end[key] = m.NewIntVar(min(durs.values()), horizon, "")
            lits = []
            for mach, d in durs.items():
                lit = m.NewBoolVar("")
                # end == start + d is enforced only when this machine is chosen
                iv = m.NewOptionalIntervalVar(start[key], d, end[key], lit, "")
                machine_intervals.setdefault(mach, []).append(iv)
                present[(*key, mach)] = lit
                lits.append(lit)
            m.AddExactlyOne(lits)
    for ivs in machine_intervals.values():
        m.AddNoOverlap(ivs)

    cmax = m.NewIntVar(ticks(makespan_lower_bound(inst)) - 1, horizon, "cmax")
    for j in inst.jobs:
        for a, b in zip(j.ops, j.ops[1:]):
            m.Add(start[(b.job, b.index)] >= end[(a.job, a.index)])
        m.Add(cmax >= end[(j.ops[-1].job, j.ops[-1].index)])
    m.Minimize(cmax)

    if constrain is not None:
        constrain(m, start, end, present, ticks)

    if warm_start is not None:
        by_op = {(a.job, a.op_index): a for a in warm_start.assignments}
        rename = canonical_rename(inst, warm_start, groups) if candidates is None else {}
        for k, var in start.items():
            m.AddHint(var, ticks(by_op[k].start))
        for (job, idx, mach), lit in present.items():
            orig = by_op[(job, idx)].machine
            m.AddHint(lit, rename.get(orig, orig) == mach)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit)
    solver.parameters.num_workers = int(threads)
    solver.parameters.random_seed = 0
    if deterministic_time is not None:  # reproducible work limit (experiment 06)
        solver.parameters.max_deterministic_time = float(deterministic_time)
    t0 = time.perf_counter()
    code = solver.Solve(m)
    secs = time.perf_counter() - t0
    if code not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError(f"CP-SAT found no feasible solution ({solver.StatusName(code)})")

    machine_of = {(job, idx): mach for (job, idx, mach), lit in present.items() if solver.Value(lit)}
    order_key = {k: (solver.Value(v), k) for k, v in start.items()}
    sched = schedule_from_sequence(inst, machine_of, order_key, "OR-Tools CP-SAT")
    ms = sched.makespan
    # Bound is in rounded ticks; it is exact when times are multiples of 1/scale.
    bound = min(max(solver.BestObjectiveBound() / scale, makespan_lower_bound(inst)), ms)
    status = "optimal" if code == cp_model.OPTIMAL or bound >= ms - 1e-6 else "time_limit"
    return SolveResult(
        schedule=sched,
        solver="OR-Tools CP-SAT",
        status=status,
        makespan=ms,
        bound=bound,
        gap_pct=100 * (ms - bound) / ms if ms else 0.0,
        seconds=secs,
        n_vars=len(m.Proto().variables),
        n_rows=len(m.Proto().constraints),
    )
