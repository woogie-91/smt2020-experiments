"""정확해 솔버(HiGHS, SCIP MILP와 CP-SAT) 테스트: 최적값을 손으로 알 수 있는 작은 인스턴스로 확인."""

import pytest

from fabsched import RULES, dispatch, make_toyfab
from fabsched.cpsat import solve_cpsat
from fabsched.instance import Instance, Job, Operation
from fabsched.milp import build_model, solve_highs, solve_ortools_mip


def flow_shop() -> Instance:
    """lot 2개, A(3분) 다음 B(2분), 각 설비 1대: 최적값 3 + 3 + 2 = 8."""
    jobs = [Job(j, "P", [Operation(j, 0, "A", 3.0), Operation(j, 1, "B", 2.0)]) for j in range(2)]
    return Instance("flow", jobs, {"A": ["A#0"], "B": ["B#0"]})


def best_rule(inst):
    """모든 규칙 중 makespan이 가장 짧은 스케줄 (솔버의 warm start용)."""
    return min((dispatch(inst, r) for r in RULES if r != "RANDOM"), key=lambda s: s.makespan)


@pytest.mark.parametrize("solver", ["highs", "scip", "cpsat"])
def test_known_optimum(solver):
    """솔버마다 최적값 8을 찾고 최적임을 증명하는지."""
    inst = flow_shop()
    if solver == "cpsat":
        res = solve_cpsat(inst, None, time_limit=10)
    else:
        md = build_model(inst, None)
        res = (solve_highs if solver == "highs" else solve_ortools_mip)(inst, md, 10)
    res.schedule.validate(inst)
    assert res.makespan == pytest.approx(8.0)
    assert res.status == "optimal"


def test_solvers_agree_and_never_lose_to_warm_start():
    """세 솔버가 같은 최적값을 내고, warm start보다 나빠지지 않는지."""
    inst = make_toyfab(n_lots=5, n_products=3, route_len=6, seed=7)
    warm = best_rule(inst)
    md = build_model(inst, warm)
    results = [solve_highs(inst, md, 20), solve_ortools_mip(inst, md, 20), solve_cpsat(inst, warm, 20)]
    for r in results:
        r.schedule.validate(inst)
        assert r.makespan <= warm.makespan + 1e-6
        assert r.bound <= r.makespan + 1e-6
    optimal = [r.makespan for r in results if r.status == "optimal"]
    assert optimal and max(optimal) - min(optimal) < 1e-6


def two_speed() -> Instance:
    """tool group 하나에 빠른 설비(x0.5)와 느린 설비(x1.5), 4분짜리 lot 3개.
    빠른 설비가 2개(2 + 2), 느린 설비가 1개(6)를 처리: 최적값 6."""
    jobs = [Job(j, "P", [Operation(j, 0, "A", 4.0)]) for j in range(3)]
    return Instance("speed", jobs, {"A": ["A#0", "A#1"]}, speed={"A#0": 0.5, "A#1": 1.5})


@pytest.mark.parametrize("solver", ["highs", "scip", "cpsat"])
def test_known_optimum_with_machine_speeds(solver):
    """설비 속도가 달라도 솔버가 최적값 6을 찾는지."""
    inst = two_speed()
    if solver == "cpsat":
        res = solve_cpsat(inst, None, time_limit=10)
    else:
        md = build_model(inst, None)
        res = (solve_highs if solver == "highs" else solve_ortools_mip)(inst, md, 10)
    res.schedule.validate(inst)
    assert res.makespan == pytest.approx(6.0)


def test_hetero_solvers_agree_and_candidates_restrict():
    """속도가 다른 인스턴스에서 솔버들이 일치하고, 후보 설비 제한(Top-K)이 지켜지는지."""
    inst = make_toyfab(n_lots=5, n_products=3, route_len=6, seed=7, hetero=True)
    assert inst.speed and not all(inst.identical(g) for g in inst.used_toolgroups)
    warm = best_rule(inst)
    warm.validate(inst)
    md = build_model(inst, warm)
    results = [solve_highs(inst, md, 20), solve_ortools_mip(inst, md, 20), solve_cpsat(inst, warm, 20)]
    for r in results:
        r.schedule.validate(inst)
        assert r.makespan <= warm.makespan + 1e-6
    optimal = [r.makespan for r in results if r.status == "optimal"]
    assert optimal and max(optimal) - min(optimal) < 1e-6
    # Top-1 후보 = warm start가 쓴 설비만: 줄인 모델에서도 warm start가 가능한 해로 남음.
    cand = {(a.job, a.op_index): [a.machine] for a in warm.assignments}
    md1 = build_model(inst, warm, candidates=cand)
    assert md1.warm is not None and len(md1.lb) < len(md.lb)
    r1 = solve_highs(inst, md1, 20)
    r1.schedule.validate(inst)
    assert all(a.machine == cand[(a.job, a.op_index)][0] for a in r1.schedule.assignments)
    assert min(optimal) - 1e-6 <= r1.makespan <= warm.makespan + 1e-6
