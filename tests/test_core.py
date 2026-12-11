"""핵심 기능 테스트: 규칙 시뮬레이션, 스케줄 검사, SMT2020 변환, batch, 투입 시각, 납기,
cascading, PM/고장, 표본 공정."""

import pandas as pd
import pytest

from fabsched import RULES, dispatch, make_toyfab, makespan_lower_bound
from fabsched.instance import Downtime, Instance, Job, Operation
from fabsched.schedule import Assignment, Schedule
from fabsched.smt2020 import (
    build_instance,
    convert_downtime,
    convert_raw,
    convert_releases,
    load_config,
    load_processed,
    release_times,
    save_processed,
)


def tiny() -> Instance:
    """lot 2개 x 공정 2개, 설비 1대인 tool group 하나. makespan은 총 작업량과 같아야 함."""
    jobs = [Job(j, "P", [Operation(j, 0, "A", 3.0), Operation(j, 1, "A", 2.0)]) for j in range(2)]
    return Instance("tiny", jobs, {"A": ["A#0"]})


@pytest.mark.parametrize("rule", list(RULES))
def test_every_rule_gives_feasible_schedule(rule):
    """모든 규칙이 제약을 지키는 스케줄을 만드는지."""
    inst = make_toyfab(n_lots=8, route_len=10, seed=1)
    s = dispatch(inst, rule, seed=3)
    s.validate(inst)
    assert s.makespan >= makespan_lower_bound(inst) - 1e-6


def test_single_machine_makespan_is_total_work():
    """설비가 1대뿐이면 makespan = 총 처리시간 (어느 규칙이든)."""
    inst = tiny()
    assert dispatch(inst, "FIFO").makespan == pytest.approx(10.0)


def test_validate_catches_overlap():
    """같은 설비에서 시간이 겹치는 스케줄을 validate가 잡아내는지."""
    inst = tiny()
    bad = Schedule(
        "tiny",
        "manual",
        [
            Assignment(0, 0, "A#0", 0, 3),
            Assignment(0, 1, "A#0", 3, 5),
            Assignment(1, 0, "A#0", 4, 7),  # job 0의 공정 1과 겹침
            Assignment(1, 1, "A#0", 7, 9),
        ],
    )
    with pytest.raises(ValueError, match="overlap"):
        bad.validate(inst)


def test_validate_catches_precedence():
    """lot의 공정 순서를 어긴 스케줄을 validate가 잡아내는지."""
    inst = tiny()
    bad = Schedule(
        "tiny",
        "manual",
        [
            Assignment(0, 0, "A#0", 2, 5),
            Assignment(0, 1, "A#0", 0, 2),  # 공정 0보다 먼저 돎
            Assignment(1, 0, "A#0", 5, 8),
            Assignment(1, 1, "A#0", 8, 10),
        ],
    )
    with pytest.raises(ValueError, match="predecessor"):
        bad.validate(inst)


def test_instance_json_roundtrip(tmp_path):
    """인스턴스를 JSON으로 저장했다 읽어도 내용이 같은지."""
    inst = make_toyfab(n_lots=4, route_len=5, seed=2)
    inst.to_json(tmp_path / "i.json")
    back = Instance.from_json(tmp_path / "i.json")
    assert back.summary() == inst.summary()
    assert dispatch(back, "SPT").makespan == dispatch(inst, "SPT").makespan


# 아래 가짜 CSV 파일의 열 이름 대응표 (실제 Excel 파일용 대응표는 configs/smt2020.toml에 있고,
# 테스트에는 실제 파일이 없음).
FAKE_CFG = {
    "routes": {
        "files": "**/route_*.csv",
        "product_from": "filename",
        "product_column": "PRODUCT",
        "step_column": "STEP",
        "toolgroup_column": "TOOLGROUP",
        "proc_time_column": "PROC_TIME",
        "proc_time_unit_column": "",
        "proc_time_unit_default": "lot",
        "time_scale_to_minutes": 1.0,
        "wafers_per_lot": 25,
    },
    "toolgroups": {"file": "**/toolgroups.csv", "toolgroup_column": "TOOLGROUP", "n_machines_column": "NUM_TOOLS"},
}


def test_config_file_parses():
    """configs/smt2020.toml이 읽히는지."""
    cfg = load_config("configs/smt2020.toml")
    assert cfg["routes"]["proc_time_column"] and cfg["toolgroups"]["n_machines_column"]


def test_smt2020_pipeline_on_fake_raw_files(tmp_path):
    """가짜 원본 CSV로 변환 -> 저장 -> 읽기 -> 인스턴스 만들기 전체 흐름 확인."""
    raw = tmp_path / "raw"
    raw.mkdir()
    pd.DataFrame(
        {"STEP": [1, 2, 3], "TOOLGROUP": ["LITHO_1", "ETCH_1", "LITHO_1"], "PROC_TIME": [30, 2, 40]}
    ).to_csv(raw / "route_P3.csv", index=False)
    pd.DataFrame({"TOOLGROUP": ["LITHO_1", "ETCH_1"], "NUM_TOOLS": [2, 1]}).to_csv(
        raw / "toolgroups.csv", index=False
    )
    routes, tgs = convert_raw(raw, FAKE_CFG)
    save_processed(routes, tgs, tmp_path / "proc")
    routes, tgs = load_processed(tmp_path / "proc")
    assert list(routes["product"].unique()) == ["route_P3"]

    inst = build_instance(routes, tgs, {"route_P3": 3}, first_step=0, n_steps=2)
    assert inst.summary()["operations"] == 6
    assert inst.machines["LITHO_1"] == ["LITHO_1#0", "LITHO_1#1"]
    dispatch(inst, "MWKR").validate(inst)


def test_convert_reports_missing_columns(tmp_path):
    """원본에 필요한 열이 없으면 알아보기 쉬운 오류를 내는지."""
    raw = tmp_path / "raw"
    raw.mkdir()
    pd.DataFrame({"WRONG": [1]}).to_csv(raw / "route_P1.csv", index=False)
    pd.DataFrame({"TOOLGROUP": ["A"], "NUM_TOOLS": [1]}).to_csv(raw / "toolgroups.csv", index=False)
    with pytest.raises(KeyError, match="smt2020.toml"):
        convert_raw(raw, FAKE_CFG)


# --- batch ------------------------------------------------------------------


def furnace(n_lots: int, batch_min: int, batch_max: int, products: str = "P") -> Instance:
    """lot n_lots개: 설비 1대인 furnace batch 공정(100분) 다음에 짧은 공정 하나."""
    jobs = []
    for j in range(n_lots):
        p = products[j % len(products)]
        ops = [Operation(j, 0, "F", 100.0, "s1", batch_min, batch_max), Operation(j, 1, "E", 1.0, "s2")]
        jobs.append(Job(j, p, ops))
    return Instance("furnace", jobs, {"F": ["F#0"], "E": [f"E#{k}" for k in range(n_lots)]})


def test_batch_runs_lots_together():
    """batch 공정에서 lot들이 함께 처리되는지 (lot 6개, 최대 3 -> batch 2번)."""
    inst = furnace(6, batch_min=1, batch_max=3)
    s = dispatch(inst, "FIFO")
    s.validate(inst)
    assert s.makespan == pytest.approx(201.0)  # 6번 따로가 아니라 꽉 찬 batch 2번
    assert makespan_lower_bound(inst) <= s.makespan


def test_batch_only_joins_same_product():
    """같은 제품의 lot끼리만 batch로 묶이는지."""
    inst = furnace(4, batch_min=1, batch_max=4, products="PQ")
    s = dispatch(inst, "FIFO")
    s.validate(inst)
    assert s.makespan == pytest.approx(201.0)  # 제품마다 batch 하나


def test_batch_waits_for_min_then_starts_short_at_the_end():
    """batch_min까지 기다렸다 시작하고, 마지막에는 모자라도 시작하는지."""
    # lot 5개, 최소 3 최대 3: 3개 batch 하나, 남은 2개는 모자라도 결국 시작.
    inst = furnace(5, batch_min=3, batch_max=3)
    s = dispatch(inst, "SPT")
    s.validate(inst)
    sizes = sorted(pd.Series([a.batch for a in s.assignments if a.batch >= 0]).value_counts().tolist())
    assert sizes == [2, 3]


@pytest.mark.parametrize("rule", list(RULES))
def test_every_rule_feasible_with_batches(rule):
    """batch가 있어도 모든 규칙이 제약을 지키는지."""
    inst = furnace(7, batch_min=2, batch_max=3, products="PQ")
    dispatch(inst, rule, seed=1).validate(inst)


def test_validate_catches_oversized_and_mixed_batches():
    """batch_max 초과, 다른 제품 섞인 batch를 validate가 잡아내는지."""
    inst = furnace(4, batch_min=1, batch_max=2, products="PQ")
    later = [Assignment(j, 1, f"E#{j}", 200, 201) for j in range(4)]
    too_big = Schedule(
        "f", "m",
        [Assignment(j, 0, "F#0", 0, 100, batch=0) for j in (0, 2, 1)] + [Assignment(3, 0, "F#0", 100, 200)] + later,
    )
    with pytest.raises(ValueError, match="exceed batch_max"):
        too_big.validate(inst)
    mixed = Schedule(
        "f", "m",
        [Assignment(0, 0, "F#0", 0, 100, 0), Assignment(1, 0, "F#0", 0, 100, 0),
         Assignment(2, 0, "F#0", 100, 200, 1), Assignment(3, 0, "F#0", 100, 200, 1)]
        + [Assignment(j, 1, f"E#{j}", 200, 201) for j in range(4)],
    )
    with pytest.raises(ValueError, match="different product"):
        mixed.validate(inst)


def test_convert_batch_sizes_from_wafers(tmp_path):
    """원본의 wafer 단위 batch 크기를 lot 단위로 바꾸는지 (lot당 25 wafer)."""
    raw = tmp_path / "raw"
    raw.mkdir()
    pd.DataFrame(
        {"STEP": [1, 2], "TOOLGROUP": ["F", "E"], "PROC_TIME": [500, 2],
         "BMIN": [125, None], "BMAX": [140, None]}
    ).to_csv(raw / "route_P.csv", index=False)
    pd.DataFrame({"TOOLGROUP": ["F", "E"], "NUM_TOOLS": [1, 1]}).to_csv(raw / "toolgroups.csv", index=False)
    cfg = {**FAKE_CFG, "routes": {**FAKE_CFG["routes"], "batch_min_column": "BMIN", "batch_max_column": "BMAX"}}
    routes, _ = convert_raw(raw, cfg)
    assert routes[["batch_min", "batch_max"]].values.tolist() == [[5, 5], [1, 1]]  # 140 wafer -> lot 5개


# --- 투입 시각과 batch 정책 ------------------------------------------------


def released_furnace(releases: list[float], batch_min: int = 2, batch_max: int = 4) -> Instance:
    """투입 시각이 정해진 lot들의 furnace batch 공정 + 짧은 공정."""
    inst = furnace(len(releases), batch_min, batch_max)
    for j, r in zip(inst.jobs, releases):
        j.release = r
    return inst


def batch_sizes(s: Schedule) -> list[int]:
    """스케줄의 batch별 lot 수 (시작 순서대로)."""
    starts: dict[int, float] = {}
    sizes: dict[int, int] = {}
    for a in s.assignments:
        if a.batch >= 0:
            sizes[a.batch] = sizes.get(a.batch, 0) + 1
            starts[a.batch] = a.start
    return [sizes[b] for b in sorted(sizes, key=starts.get)]


def test_lots_wait_for_release():
    """lot이 투입 시각 전에 시작하지 않는지."""
    inst = released_furnace([0, 50, 300], batch_min=1, batch_max=1)
    s = dispatch(inst, "FIFO")
    s.validate(inst)
    first = {a.job: a.start for a in s.assignments if a.op_index == 0}
    assert first[1] >= 50 and first[2] >= 300


def test_validate_catches_start_before_release():
    """투입 전에 시작한 공정을 validate가 잡아내는지."""
    inst = released_furnace([0, 50], batch_min=1, batch_max=1)
    bad = Schedule(
        "f", "m",
        [Assignment(0, 0, "F#0", 0, 100), Assignment(1, 0, "F#0", 100, 200),
         Assignment(0, 1, "E#0", 100, 101), Assignment(1, 1, "E#1", 200, 201)],
    )
    bad.validate(inst)  # 정상: lot 1이 투입 뒤에 시작
    early = Schedule("f", "m", [Assignment(1, 0, "F#0", 10, 110)] + bad.assignments[2:] + [Assignment(0, 0, "F#0", 110, 210)])
    with pytest.raises(ValueError, match="predecessor"):
        early.validate(inst)


def test_rate_policy_waits_for_a_close_arrival_and_min_policy_does_not():
    """rate 정책은 곧 올 lot을 기다리고 min 정책은 기다리지 않는지."""
    # batch 처리시간 100, 최소 2, 최대 4. t=0에 lot 2개, t=10에 1개, t=200에 1개.
    # rate: 지금 시작 2/100 < 10분 기다려 3/(100+10) 이므로 기다림. t=10에서는
    # 3/100 > 4/(100+190) 이므로 시작. 마지막 lot은 혼자 돎.
    inst = released_furnace([0, 0, 10, 200])
    rate = dispatch(inst, "FIFO", batch_policy="rate")
    rate.validate(inst)
    assert batch_sizes(rate) == [3, 1]
    minp = dispatch(inst, "FIFO", batch_policy="min")
    minp.validate(inst)
    assert batch_sizes(minp) == [2, 2]


def test_rate_policy_never_starts_below_min_while_lots_can_come():
    """lot이 띄엄띄엄 와도 rate, min 정책 모두 마지막 batch 말고는 batch_min 이상으로 시작하는지."""
    inst = released_furnace([0, 500, 1000, 1500, 2000, 2500], batch_min=3, batch_max=4)
    for policy in ("rate", "min"):
        s = dispatch(inst, "FIFO", batch_policy=policy)
        s.validate(inst)
        sizes = batch_sizes(s)
        assert all(n >= 3 for n in sizes[:-1]) and sum(sizes) == 6


def test_exact_solvers_refuse_batches_and_releases():
    """MILP/CP-SAT가 batch나 투입 시각이 있는 인스턴스를 거부하는지 (모델이 지원 안 함)."""
    inst = released_furnace([0, 10])
    with pytest.raises(NotImplementedError):
        inst.require_plain("x")
    make_toyfab(n_lots=3, route_len=3, seed=0).require_plain("x")  # batch, 투입 시각 없는 인스턴스는 통과


def test_convert_and_apply_release_plan(tmp_path):
    """lot 투입 계획을 변환하고 인스턴스에 적용하는지."""
    raw = tmp_path / "raw"
    raw.mkdir()
    pd.DataFrame(
        {"ROUTE": ["route_P", "route_P"], "TYPE": ["Regular_Lot", "HotLot"], "PRIO": [10, 20],
         "DIST": ["constant", "constant"], "INT": [0.5, 10.0], "UNIT": ["hr", "min"], "PER": [2, 1],
         "START": ["2018-01-01", "2018-01-01"]}
    ).to_csv(raw / "release.csv", index=False)
    cfg = {"releases": {"file": "release.csv", "product_column": "ROUTE", "lot_type_column": "TYPE",
                        "priority_column": "PRIO", "distribution_column": "DIST", "interval_column": "INT",
                        "interval_unit_column": "UNIT", "lots_per_release_column": "PER", "start_column": "START"}}
    rel = convert_releases(raw, cfg)
    assert rel["interval_min"].tolist() == [30.0, 10.0]
    assert release_times(rel, "route_P", 5) == [0.0, 0.0, 30.0, 30.0, 60.0]


# --- 납기, 우선순위, 투입 목표 ----------------------------------------------


def one_machine(dues: list[float], prios: list[int] | None = None) -> Instance:
    """lot마다 10분짜리 공정 하나, 설비 1대, 모두 시각 0에 투입."""
    prios = prios or [0] * len(dues)
    jobs = [Job(j, "P", [Operation(j, 0, "A", 10.0, "s1")], 0.0, d, p) for j, (d, p) in enumerate(zip(dues, prios))]
    return Instance("one", jobs, {"A": ["A#0"]})


def finish_order(s: Schedule) -> list[int]:
    """lot이 끝난 순서 (job 번호 목록)."""
    return [a.job for a in sorted(s.assignments, key=lambda a: a.start)]


def test_due_date_rules_order_by_due():
    """납기 규칙(EDD 등)이 납기 순서로 처리하는지."""
    inst = one_machine([30.0, 10.0, 20.0])
    for rule in ("EDD", "SLACK", "CR", "EDD>MWKR"):
        assert finish_order(dispatch(inst, rule)) == [1, 2, 0], rule
    assert finish_order(dispatch(inst, "FIFO")) == [0, 1, 2]


def test_priority_first_overrides_the_rule():
    """priority_first면 규칙보다 우선순위가 먼저인지."""
    inst = one_machine([10.0, 20.0, 30.0], prios=[10, 30, 20])
    assert finish_order(dispatch(inst, "EDD", priority_first=True)) == [1, 2, 0]
    assert finish_order(dispatch(inst, "EDD")) == [0, 1, 2]


def test_rules_without_due_dates_still_run():
    """납기가 없어도 납기 규칙이 오류 없이 도는지."""
    inst = make_toyfab(n_lots=6, route_len=5, seed=0)
    for rule in ("EDD", "SLACK", "CR", "EDD>MWKR"):
        dispatch(inst, rule).validate(inst)


def plan_releases() -> pd.DataFrame:
    """lot 종류(regular, hot, super hot)별 투입 계획 표 (테스트용)."""
    return pd.DataFrame(
        {
            "product": ["P", "P"],
            "lot_type": ["Regular_Lot", "HotLot"],
            "priority": [10, 20],
            "start_offset_min": [0.0, 0.0],
            "interval_min": [100.0, 250.0],
            "lots_per_release": [1, 1],
            "due_allowance_min": [400.0, 200.0],
        }
    )


def test_horizon_plan_releases_every_lot_type():
    """horizon을 주면 기간 안의 모든 lot 종류가 투입되는지."""
    routes, tgs = sampled_routes()
    inst = build_instance(routes, tgs, horizon_min=500, releases=plan_releases(), sampling_seed=None)
    got = sorted((j.lot_type, j.release, j.priority) for j in inst.jobs)
    assert got == sorted(
        [("Regular_Lot", t, 10) for t in (0, 100, 200, 300, 400)] + [("HotLot", t, 20) for t in (0, 250)]
    )
    # route 전체: 납기 = 투입 + 납기 여유.
    hot = [j for j in inst.jobs if j.lot_type == "HotLot"]
    assert [j.due - j.release for j in hot] == [200.0, 200.0]


def test_due_allowance_scales_with_the_route_window():
    """route 일부만 쓸 때 납기 여유가 (그 구간 기대 작업량 / 전체 기대 작업량) 비율로 줄어드는지."""
    routes, tgs = sampled_routes()  # 기대 작업량: 10, 5 x 0.4 = 2, 10 -> 합계 22
    inst = build_instance(routes, tgs, horizon_min=1, releases=plan_releases(), n_steps=1, sampling_seed=None)
    reg = next(j for j in inst.jobs if j.lot_type == "Regular_Lot")
    assert reg.due == pytest.approx(400.0 * 10 / 22)


# --- cascading 설비 ----------------------------------------------------------


def cascading_line(n_lots: int) -> Instance:
    """cascading 설비 1대: lot당 설비 점유 30분, lot 완료는 50분 뒤."""
    jobs = [Job(j, "P", [Operation(j, 0, "C", 50.0, "s1", occupy_time=30.0)]) for j in range(n_lots)]
    return Instance("casc", jobs, {"C": ["C#0"]})


def test_cascading_machine_takes_next_lot_early():
    """cascading 설비가 점유 시간만 지나면 다음 lot을 받는지 (150분이 아니라 110분)."""
    inst = cascading_line(3)
    s = dispatch(inst, "FIFO")
    s.validate(inst)
    assert sorted(a.start for a in s.assignments) == [0.0, 30.0, 60.0]
    assert s.makespan == pytest.approx(110.0)  # 150이 아님
    assert makespan_lower_bound(inst) == pytest.approx(90.0)  # 점유 30분 x 3


def test_validate_uses_occupation_for_overlap():
    """겹침 검사가 처리시간이 아니라 점유 시간으로 하는지."""
    inst = cascading_line(2)
    ok = Schedule("c", "m", [Assignment(0, 0, "C#0", 0, 50), Assignment(1, 0, "C#0", 30, 80)])
    ok.validate(inst)
    bad = Schedule("c", "m", [Assignment(0, 0, "C#0", 0, 50), Assignment(1, 0, "C#0", 20, 70)])
    with pytest.raises(ValueError, match="overlap"):
        bad.validate(inst)


def test_serial_sim_respects_cascading():
    """학습용 SerialSim도 cascading을 반영하는지."""
    from fabsched.sim import run_rule

    inst = cascading_line(3)
    s = run_rule(inst, "FIFO")
    s.validate(inst)
    assert s.makespan == pytest.approx(110.0)


def test_convert_cascading_per_wafer_and_per_lot(tmp_path):
    """wafer 단위, lot 단위 cascading 시간을 각각 바르게 변환하는지."""
    raw = tmp_path / "raw"
    raw.mkdir()
    pd.DataFrame(
        {"STEP": [1, 2, 3], "TOOLGROUP": ["C", "C", "A"], "PROC_TIME": [1.0, 40.0, 5.0],
         "UNIT": ["Wafer", "Lot", "Lot"], "CI": [0.75, 30.0, None], "CU": ["min", "min", None]}
    ).to_csv(raw / "route_P.csv", index=False)
    pd.DataFrame({"TOOLGROUP": ["C", "A"], "NUM_TOOLS": [1, 1]}).to_csv(raw / "toolgroups.csv", index=False)
    cfg = {**FAKE_CFG, "routes": {**FAKE_CFG["routes"], "proc_time_unit_column": "UNIT",
                                  "cascading_interval_column": "CI", "cascading_unit_column": "CU"}}
    routes, tgs = convert_raw(raw, cfg)
    # wafer 단위: 점유 25 x 0.75, lot 완료는 24 x 0.75 + 1 뒤. lot 단위: 30과 40.
    assert routes["cascade_occupy_min"].tolist()[:2] == pytest.approx([18.75, 30.0])
    assert routes["cascade_proc_min"].tolist()[:2] == pytest.approx([19.0, 40.0])
    assert routes["proc_time_min"].tolist() == pytest.approx([25.0, 40.0, 5.0])  # 원래 처리시간은 그대로
    inst = build_instance(routes, tgs, {"route_P": 1}, sampling_seed=None)
    assert [(op.proc_time, op.occupy) for op in inst.jobs[0].ops] == [(19.0, 18.75), (40.0, 30.0), (5.0, 5.0)]
    plain = build_instance(routes, tgs, {"route_P": 1}, sampling_seed=None, cascading=False)
    assert [(op.proc_time, op.occupy) for op in plain.jobs[0].ops] == [(25.0, 25.0), (40.0, 40.0), (5.0, 5.0)]
    with pytest.raises(NotImplementedError):
        inst.require_plain("x")


# --- PM과 고장 ---------------------------------------------------------------


def down_machine(n_lots: int, proc: float, downtime: list[Downtime], seed: int = 0) -> Instance:
    """설비 1대에 lot n_lots개 (처리시간 proc), PM/고장 정보 downtime 포함."""
    jobs = [Job(j, "P", [Operation(j, 0, "A", proc)]) for j in range(n_lots)]
    return Instance("down", jobs, {"A": ["A#0"]}, downtime=downtime, downtime_seed=seed)


def test_calendar_pm_waits_for_the_running_lot():
    """달력 기준 PM이 진행 중인 lot을 끝낸 뒤 시작하는지."""
    # lot 0이 0~15에 도는 중 10에 PM 시점: 15~35 정지, 그다음 lot 1.
    pm = Downtime("PM", "A", "calendar", every=1000, first=10, repair_mean=20)
    inst = down_machine(2, 15.0, [pm])
    s = dispatch(inst, "FIFO")
    s.validate(inst)
    assert s.downtime == [("A#0", 15.0, 35.0, "PM")]
    assert sorted((a.start, a.end) for a in s.assignments) == [(0.0, 15.0), (35.0, 50.0)]


def test_pm_on_idle_machine_starts_at_once():
    """쉬는 설비면 PM이 바로 시작하는지."""
    pm = Downtime("PM", "A", "calendar", every=1000, first=0, repair_mean=20)
    s = dispatch(down_machine(1, 5.0, [pm]), "FIFO")
    assert s.downtime == [("A#0", 0.0, 20.0, "PM")] and s.makespan == pytest.approx(25.0)


def test_counter_pm_after_wafer_count():
    """wafer 수 기준 PM이 정해진 wafer 수를 넘기면 시작하는지."""
    # lot당 25 wafer, 50 wafer마다 PM: lot 0, 1 뒤에 5분 정지.
    pm = Downtime("WK", "A", "wafers", every=50, first=50, repair_mean=5)
    inst = down_machine(3, 10.0, [pm])
    s = dispatch(inst, "FIFO")
    s.validate(inst)
    assert s.downtime == [("A#0", 20.0, 25.0, "WK")]
    assert s.makespan == pytest.approx(35.0)


def test_breakdowns_are_seeded_and_slow_the_fab():
    """고장은 시드로 재현되고, 있으면 makespan이 늘어나는지."""
    bd = Downtime("BD", "A", "failure", every=30, first=30, repair_mean=10, repair_dist="exponential",
                  every_dist="exponential", first_dist="exponential")
    runs = [dispatch(down_machine(20, 5.0, [bd], seed), "FIFO") for seed in (0, 0, 1)]
    for s in runs:
        s.validate(down_machine(20, 5.0, [bd]))
        assert s.makespan > 100.0 and s.downtime
    assert runs[0].downtime == runs[1].downtime != runs[2].downtime
    assert dispatch(down_machine(20, 5.0, []), "FIFO").makespan == pytest.approx(100.0)


def test_validate_rejects_lot_during_downtime():
    """정지 중에 처리한 공정을 validate가 잡아내는지."""
    inst = down_machine(1, 5.0, [])
    bad = Schedule("down", "m", [Assignment(0, 0, "A#0", 0, 5)], [("A#0", 2.0, 8.0, "PM")])
    with pytest.raises(ValueError, match="overlap"):
        bad.validate(inst)


def test_downtime_blocks_exact_methods_and_serial_sim(tmp_path):
    """정지가 있는 인스턴스를 정확해 솔버와 SerialSim이 거부하고, JSON 저장 때 정지 정보가 유지되는지."""
    from fabsched.sim import SerialSim

    inst = down_machine(1, 5.0, [Downtime("PM", "A", "calendar", 100, 0, 5)])
    with pytest.raises(NotImplementedError):
        inst.require_plain("x")
    with pytest.raises(NotImplementedError):
        SerialSim(inst)
    inst.to_json(tmp_path / "d.json")
    assert Instance.from_json(tmp_path / "d.json").downtime == inst.downtime


def test_convert_downtime_pm_and_area_breakdown(tmp_path):
    """PM 정보와 area 단위 고장 정보를 tool group 단위로 변환하는지."""
    raw = tmp_path / "raw"
    raw.mkdir()
    with pd.ExcelWriter(raw / "model.xlsx") as xw:
        pd.DataFrame({"TG": ["A", "B", "C"], "N": [1, 1, 1], "AREA": ["X", "X", "Y"]}).to_excel(xw, sheet_name="Toolgroups", index=False)
        pd.DataFrame({
            "NAME": ["A_MN", "B_WK"], "VALID": ["toolgroup", "toolgroup"], "TARGET": ["A", "B"],
            "TYPE": ["time based (calendar)", "counter based"], "EVERY": [30, 2000], "EU": ["day", "Wafer"],
            "TTRD": ["uniform", "uniform"], "MEAN": [2.0, 1.0], "OFF": [0.5, 0.25], "TU": ["hr", "hr"],
            "FD": ["constant", "constant"], "FOA": [27.0, 1880], "FU": ["day", "Wafer"],
        }).to_excel(xw, sheet_name="PM", index=False)
        pd.DataFrame({
            "NAME": ["BREAK_X"], "VALID": ["area"], "TARGET": ["X"], "TYPE": ["time based (calendar)"],
            "TTFD": ["exponential"], "MTTF": [10080], "MU": ["min"], "TTRD": ["exponential"], "MTTR": [35.0],
            "RU": ["min"], "FD": ["exponential"], "FOA": [10080], "FU": ["min"],
        }).to_excel(xw, sheet_name="Breakdown", index=False)
    common = {"name_column": "NAME", "valid_for_column": "VALID", "target_column": "TARGET", "type_column": "TYPE",
              "first_dist_column": "FD", "first_column": "FOA", "first_unit_column": "FU"}
    cfg = {
        "toolgroups": {"file": "*.xlsx", "sheet": "Toolgroups", "toolgroup_column": "TG", "n_machines_column": "N"},
        "downtime": {
            "file": "*.xlsx", "area_column": "AREA",
            "pm": {**common, "sheet": "PM", "every_column": "EVERY", "every_unit_column": "EU",
                   "repair_dist_column": "TTRD", "repair_mean_column": "MEAN", "repair_offset_column": "OFF",
                   "repair_unit_column": "TU"},
            "breakdown": {**common, "sheet": "Breakdown", "every_column": "MTTF", "every_unit_column": "MU",
                          "every_dist_column": "TTFD", "repair_dist_column": "TTRD", "repair_mean_column": "MTTR",
                          "repair_unit_column": "RU"},
        },
    }
    d = convert_downtime(raw, cfg).set_index(["name", "toolgroup"])
    assert d.loc[("A_MN", "A"), ["kind", "every", "first", "repair_mean", "repair_offset"]].tolist() == [
        "calendar", 43200.0, 38880.0, 120.0, 30.0]
    assert d.loc[("B_WK", "B"), ["kind", "every", "first", "repair_mean"]].tolist() == ["wafers", 2000.0, 1880.0, 60.0]
    assert sorted(d.loc["BREAK_X"].index) == ["A", "B"]  # area X = tool group A와 B
    assert d.loc[("BREAK_X", "A"), ["kind", "every_dist", "repair_dist"]].tolist() == ["failure", "exponential", "exponential"]


# --- 표본(계측) 공정 ---------------------------------------------------------


def sampled_routes() -> tuple[pd.DataFrame, pd.DataFrame]:
    """표본(계측) 공정이 있는 route 표 (테스트용)."""
    routes = pd.DataFrame(
        {
            "product": ["P"] * 3,
            "step_order": [0, 1, 2],
            "step_id": ["1", "2", "3"],
            "toolgroup": ["A", "MET", "A"],
            "proc_time_min": [10.0, 5.0, 10.0],
            "batch_min": [1, 1, 1],
            "batch_max": [1, 1, 1],
            "sample_pct": [100.0, 40.0, 100.0],
        }
    )
    return routes, pd.DataFrame({"toolgroup": ["A", "MET"], "n_machines": [2, 1]})


def test_sampling_skips_steps_at_about_the_given_rate():
    """표본 공정이 정해진 비율 정도로 건너뛰어지는지."""
    routes, tgs = sampled_routes()
    inst = build_instance(routes, tgs, {"P": 2000}, sampling_seed=7)
    ran = sum(any(op.step_id == "2" for op in j.ops) for j in inst.jobs)
    assert 0.36 < ran / 2000 < 0.44
    # 표본 공정이 아닌 것은 항상 돌고, 공정 번호는 빈틈없이 이어짐.
    for j in inst.jobs:
        assert [op.step_id for op in j.ops if op.step_id != "2"] == ["1", "3"]
        assert [op.index for op in j.ops] == list(range(len(j.ops)))
    dispatch(inst, "FIFO").validate(inst)


def test_sampling_is_reproducible_and_can_be_turned_off():
    """표본 추출이 시드로 재현되고 끌 수도 있는지."""
    routes, tgs = sampled_routes()
    ops = lambda inst: [[op.step_id for op in j.ops] for j in inst.jobs]  # noqa: E731
    a = build_instance(routes, tgs, {"P": 50}, sampling_seed=3)
    b = build_instance(routes, tgs, {"P": 50}, sampling_seed=3)
    c = build_instance(routes, tgs, {"P": 50}, sampling_seed=4)
    assert ops(a) == ops(b) and ops(a) != ops(c)
    full = build_instance(routes, tgs, {"P": 50}, sampling_seed=None)
    assert all(len(j.ops) == 3 for j in full.jobs)


def test_convert_reads_sampling_column(tmp_path):
    """원본의 표본 비율 열을 읽는지."""
    raw = tmp_path / "raw"
    raw.mkdir()
    pd.DataFrame(
        {"STEP": [1, 2], "TOOLGROUP": ["A", "MET"], "PROC_TIME": [10, 5], "SAMP": [None, 56]}
    ).to_csv(raw / "route_P.csv", index=False)
    pd.DataFrame({"TOOLGROUP": ["A", "MET"], "NUM_TOOLS": [1, 1]}).to_csv(raw / "toolgroups.csv", index=False)
    cfg = {**FAKE_CFG, "routes": {**FAKE_CFG["routes"], "sampling_column": "SAMP"}}
    routes, _ = convert_raw(raw, cfg)
    assert routes["sample_pct"].tolist() == [100.0, 56.0]
