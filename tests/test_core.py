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
    # 2 lots x 2 ops on one tool group with 1 machine: makespan must be total work.
    jobs = [Job(j, "P", [Operation(j, 0, "A", 3.0), Operation(j, 1, "A", 2.0)]) for j in range(2)]
    return Instance("tiny", jobs, {"A": ["A#0"]})


@pytest.mark.parametrize("rule", list(RULES))
def test_every_rule_gives_feasible_schedule(rule):
    inst = make_toyfab(n_lots=8, route_len=10, seed=1)
    s = dispatch(inst, rule, seed=3)
    s.validate(inst)
    assert s.makespan >= makespan_lower_bound(inst) - 1e-6


def test_single_machine_makespan_is_total_work():
    inst = tiny()
    assert dispatch(inst, "FIFO").makespan == pytest.approx(10.0)


def test_validate_catches_overlap():
    inst = tiny()
    bad = Schedule(
        "tiny",
        "manual",
        [
            Assignment(0, 0, "A#0", 0, 3),
            Assignment(0, 1, "A#0", 3, 5),
            Assignment(1, 0, "A#0", 4, 7),  # overlaps job 0 op 1
            Assignment(1, 1, "A#0", 7, 9),
        ],
    )
    with pytest.raises(ValueError, match="overlap"):
        bad.validate(inst)


def test_validate_catches_precedence():
    inst = tiny()
    bad = Schedule(
        "tiny",
        "manual",
        [
            Assignment(0, 0, "A#0", 2, 5),
            Assignment(0, 1, "A#0", 0, 2),  # runs before op 0
            Assignment(1, 0, "A#0", 5, 8),
            Assignment(1, 1, "A#0", 8, 10),
        ],
    )
    with pytest.raises(ValueError, match="predecessor"):
        bad.validate(inst)


def test_instance_json_roundtrip(tmp_path):
    inst = make_toyfab(n_lots=4, route_len=5, seed=2)
    inst.to_json(tmp_path / "i.json")
    back = Instance.from_json(tmp_path / "i.json")
    assert back.summary() == inst.summary()
    assert dispatch(back, "SPT").makespan == dispatch(inst, "SPT").makespan


# Column map for the fake CSV files below (configs/smt2020.toml maps the real
# Excel files, which the tests do not have).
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
    cfg = load_config("configs/smt2020.toml")
    assert cfg["routes"]["proc_time_column"] and cfg["toolgroups"]["n_machines_column"]


def test_smt2020_pipeline_on_fake_raw_files(tmp_path):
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
    raw = tmp_path / "raw"
    raw.mkdir()
    pd.DataFrame({"WRONG": [1]}).to_csv(raw / "route_P1.csv", index=False)
    pd.DataFrame({"TOOLGROUP": ["A"], "NUM_TOOLS": [1]}).to_csv(raw / "toolgroups.csv", index=False)
    with pytest.raises(KeyError, match="smt2020.toml"):
        convert_raw(raw, FAKE_CFG)


# --- batching -------------------------------------------------------------


def furnace(n_lots: int, batch_min: int, batch_max: int, products: str = "P") -> Instance:
    """n_lots lots: a 1-machine furnace batch step (100 min), then a short step."""
    jobs = []
    for j in range(n_lots):
        p = products[j % len(products)]
        ops = [Operation(j, 0, "F", 100.0, "s1", batch_min, batch_max), Operation(j, 1, "E", 1.0, "s2")]
        jobs.append(Job(j, p, ops))
    return Instance("furnace", jobs, {"F": ["F#0"], "E": [f"E#{k}" for k in range(n_lots)]})


def test_batch_runs_lots_together():
    inst = furnace(6, batch_min=1, batch_max=3)
    s = dispatch(inst, "FIFO")
    s.validate(inst)
    assert s.makespan == pytest.approx(201.0)  # two full batches, not six runs
    assert makespan_lower_bound(inst) <= s.makespan


def test_batch_only_joins_same_product():
    inst = furnace(4, batch_min=1, batch_max=4, products="PQ")
    s = dispatch(inst, "FIFO")
    s.validate(inst)
    assert s.makespan == pytest.approx(201.0)  # one batch per product


def test_batch_waits_for_min_then_starts_short_at_the_end():
    # 5 lots, min 3 max 3: a batch of 3, then the last 2 start anyway.
    inst = furnace(5, batch_min=3, batch_max=3)
    s = dispatch(inst, "SPT")
    s.validate(inst)
    sizes = sorted(pd.Series([a.batch for a in s.assignments if a.batch >= 0]).value_counts().tolist())
    assert sizes == [2, 3]


@pytest.mark.parametrize("rule", list(RULES))
def test_every_rule_feasible_with_batches(rule):
    inst = furnace(7, batch_min=2, batch_max=3, products="PQ")
    dispatch(inst, rule, seed=1).validate(inst)


def test_validate_catches_oversized_and_mixed_batches():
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
    raw = tmp_path / "raw"
    raw.mkdir()
    pd.DataFrame(
        {"STEP": [1, 2], "TOOLGROUP": ["F", "E"], "PROC_TIME": [500, 2],
         "BMIN": [125, None], "BMAX": [140, None]}
    ).to_csv(raw / "route_P.csv", index=False)
    pd.DataFrame({"TOOLGROUP": ["F", "E"], "NUM_TOOLS": [1, 1]}).to_csv(raw / "toolgroups.csv", index=False)
    cfg = {**FAKE_CFG, "routes": {**FAKE_CFG["routes"], "batch_min_column": "BMIN", "batch_max_column": "BMAX"}}
    routes, _ = convert_raw(raw, cfg)
    assert routes[["batch_min", "batch_max"]].values.tolist() == [[5, 5], [1, 1]]  # 140 wafers -> 5 lots


# --- release times and batch policies ---------------------------------------


def released_furnace(releases: list[float], batch_min: int = 2, batch_max: int = 4) -> Instance:
    inst = furnace(len(releases), batch_min, batch_max)
    for j, r in zip(inst.jobs, releases):
        j.release = r
    return inst


def batch_sizes(s: Schedule) -> list[int]:
    starts: dict[int, float] = {}
    sizes: dict[int, int] = {}
    for a in s.assignments:
        if a.batch >= 0:
            sizes[a.batch] = sizes.get(a.batch, 0) + 1
            starts[a.batch] = a.start
    return [sizes[b] for b in sorted(sizes, key=starts.get)]


def test_lots_wait_for_release():
    inst = released_furnace([0, 50, 300], batch_min=1, batch_max=1)
    s = dispatch(inst, "FIFO")
    s.validate(inst)
    first = {a.job: a.start for a in s.assignments if a.op_index == 0}
    assert first[1] >= 50 and first[2] >= 300


def test_validate_catches_start_before_release():
    inst = released_furnace([0, 50], batch_min=1, batch_max=1)
    bad = Schedule(
        "f", "m",
        [Assignment(0, 0, "F#0", 0, 100), Assignment(1, 0, "F#0", 100, 200),
         Assignment(0, 1, "E#0", 100, 101), Assignment(1, 1, "E#1", 200, 201)],
    )
    bad.validate(inst)  # fine: lot 1 starts after its release
    early = Schedule("f", "m", [Assignment(1, 0, "F#0", 10, 110)] + bad.assignments[2:] + [Assignment(0, 0, "F#0", 110, 210)])
    with pytest.raises(ValueError, match="predecessor"):
        early.validate(inst)


def test_rate_policy_waits_for_a_close_arrival_and_min_policy_does_not():
    # Batch time 100, min 2, max 4. Two lots at t=0, one more at t=10, one at 200.
    # rate: 2/100 now < 3/(100+10) after waiting 10 min, so wait; at t=10,
    # 3/100 beats 4/(100+190), so go. The last lot then runs alone.
    inst = released_furnace([0, 0, 10, 200])
    rate = dispatch(inst, "FIFO", batch_policy="rate")
    rate.validate(inst)
    assert batch_sizes(rate) == [3, 1]
    minp = dispatch(inst, "FIFO", batch_policy="min")
    minp.validate(inst)
    assert batch_sizes(minp) == [2, 2]


def test_rate_policy_never_starts_below_min_while_lots_can_come():
    inst = released_furnace([0, 500, 1000, 1500, 2000, 2500], batch_min=3, batch_max=4)
    for policy in ("rate", "min"):
        s = dispatch(inst, "FIFO", batch_policy=policy)
        s.validate(inst)
        sizes = batch_sizes(s)
        assert all(n >= 3 for n in sizes[:-1]) and sum(sizes) == 6


def test_exact_solvers_refuse_batches_and_releases():
    inst = released_furnace([0, 10])
    with pytest.raises(NotImplementedError):
        inst.require_plain("x")
    make_toyfab(n_lots=3, route_len=3, seed=0).require_plain("x")  # plain instance passes


def test_convert_and_apply_release_plan(tmp_path):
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


# --- due dates, priority, release target -----------------------------------


def one_machine(dues: list[float], prios: list[int] | None = None) -> Instance:
    """Lots of one 10-minute op each on a single machine, all released at 0."""
    prios = prios or [0] * len(dues)
    jobs = [Job(j, "P", [Operation(j, 0, "A", 10.0, "s1")], 0.0, d, p) for j, (d, p) in enumerate(zip(dues, prios))]
    return Instance("one", jobs, {"A": ["A#0"]})


def finish_order(s: Schedule) -> list[int]:
    return [a.job for a in sorted(s.assignments, key=lambda a: a.start)]


def test_due_date_rules_order_by_due():
    inst = one_machine([30.0, 10.0, 20.0])
    for rule in ("EDD", "SLACK", "CR", "EDD>MWKR"):
        assert finish_order(dispatch(inst, rule)) == [1, 2, 0], rule
    assert finish_order(dispatch(inst, "FIFO")) == [0, 1, 2]


def test_priority_first_overrides_the_rule():
    inst = one_machine([10.0, 20.0, 30.0], prios=[10, 30, 20])
    assert finish_order(dispatch(inst, "EDD", priority_first=True)) == [1, 2, 0]
    assert finish_order(dispatch(inst, "EDD")) == [0, 1, 2]


def test_rules_without_due_dates_still_run():
    inst = make_toyfab(n_lots=6, route_len=5, seed=0)
    for rule in ("EDD", "SLACK", "CR", "EDD>MWKR"):
        dispatch(inst, rule).validate(inst)


def plan_releases() -> pd.DataFrame:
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
    routes, tgs = sampled_routes()
    inst = build_instance(routes, tgs, horizon_min=500, releases=plan_releases(), sampling_seed=None)
    got = sorted((j.lot_type, j.release, j.priority) for j in inst.jobs)
    assert got == sorted(
        [("Regular_Lot", t, 10) for t in (0, 100, 200, 300, 400)] + [("HotLot", t, 20) for t in (0, 250)]
    )
    # Whole route: due = release + allowance.
    hot = [j for j in inst.jobs if j.lot_type == "HotLot"]
    assert [j.due - j.release for j in hot] == [200.0, 200.0]


def test_due_allowance_scales_with_the_route_window():
    routes, tgs = sampled_routes()  # expected work: 10, 5*0.4 = 2, 10 -> 22 in all
    inst = build_instance(routes, tgs, horizon_min=1, releases=plan_releases(), n_steps=1, sampling_seed=None)
    reg = next(j for j in inst.jobs if j.lot_type == "Regular_Lot")
    assert reg.due == pytest.approx(400.0 * 10 / 22)


# --- cascading tools ----------------------------------------------------------


def cascading_line(n_lots: int) -> Instance:
    # One cascading machine: occupied 30 min per lot, lot done after 50 min.
    jobs = [Job(j, "P", [Operation(j, 0, "C", 50.0, "s1", occupy_time=30.0)]) for j in range(n_lots)]
    return Instance("casc", jobs, {"C": ["C#0"]})


def test_cascading_machine_takes_next_lot_early():
    inst = cascading_line(3)
    s = dispatch(inst, "FIFO")
    s.validate(inst)
    assert sorted(a.start for a in s.assignments) == [0.0, 30.0, 60.0]
    assert s.makespan == pytest.approx(110.0)  # not 150
    assert makespan_lower_bound(inst) == pytest.approx(90.0)  # 3 x 30 occupied


def test_validate_uses_occupation_for_overlap():
    inst = cascading_line(2)
    ok = Schedule("c", "m", [Assignment(0, 0, "C#0", 0, 50), Assignment(1, 0, "C#0", 30, 80)])
    ok.validate(inst)
    bad = Schedule("c", "m", [Assignment(0, 0, "C#0", 0, 50), Assignment(1, 0, "C#0", 20, 70)])
    with pytest.raises(ValueError, match="overlap"):
        bad.validate(inst)


def test_serial_sim_respects_cascading():
    from fabsched.sim import run_rule

    inst = cascading_line(3)
    s = run_rule(inst, "FIFO")
    s.validate(inst)
    assert s.makespan == pytest.approx(110.0)


def test_convert_cascading_per_wafer_and_per_lot(tmp_path):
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
    # Per wafer: occupied 25 * 0.75, lot done after 24 * 0.75 + 1. Per lot: 30 and 40.
    assert routes["cascade_occupy_min"].tolist()[:2] == pytest.approx([18.75, 30.0])
    assert routes["cascade_proc_min"].tolist()[:2] == pytest.approx([19.0, 40.0])
    assert routes["proc_time_min"].tolist() == pytest.approx([25.0, 40.0, 5.0])  # plain times kept
    inst = build_instance(routes, tgs, {"route_P": 1}, sampling_seed=None)
    assert [(op.proc_time, op.occupy) for op in inst.jobs[0].ops] == [(19.0, 18.75), (40.0, 30.0), (5.0, 5.0)]
    plain = build_instance(routes, tgs, {"route_P": 1}, sampling_seed=None, cascading=False)
    assert [(op.proc_time, op.occupy) for op in plain.jobs[0].ops] == [(25.0, 25.0), (40.0, 40.0), (5.0, 5.0)]
    with pytest.raises(NotImplementedError):
        inst.require_plain("x")


# --- PM and breakdowns -------------------------------------------------------


def down_machine(n_lots: int, proc: float, downtime: list[Downtime], seed: int = 0) -> Instance:
    jobs = [Job(j, "P", [Operation(j, 0, "A", proc)]) for j in range(n_lots)]
    return Instance("down", jobs, {"A": ["A#0"]}, downtime=downtime, downtime_seed=seed)


def test_calendar_pm_waits_for_the_running_lot():
    # PM due at 10 while lot 0 runs 0-15: down 15-35, then lot 1.
    pm = Downtime("PM", "A", "calendar", every=1000, first=10, repair_mean=20)
    inst = down_machine(2, 15.0, [pm])
    s = dispatch(inst, "FIFO")
    s.validate(inst)
    assert s.downtime == [("A#0", 15.0, 35.0, "PM")]
    assert sorted((a.start, a.end) for a in s.assignments) == [(0.0, 15.0), (35.0, 50.0)]


def test_pm_on_idle_machine_starts_at_once():
    pm = Downtime("PM", "A", "calendar", every=1000, first=0, repair_mean=20)
    s = dispatch(down_machine(1, 5.0, [pm]), "FIFO")
    assert s.downtime == [("A#0", 0.0, 20.0, "PM")] and s.makespan == pytest.approx(25.0)


def test_counter_pm_after_wafer_count():
    # 25 wafers per lot, PM every 50 wafers: after lots 0 and 1, down 5 min.
    pm = Downtime("WK", "A", "wafers", every=50, first=50, repair_mean=5)
    inst = down_machine(3, 10.0, [pm])
    s = dispatch(inst, "FIFO")
    s.validate(inst)
    assert s.downtime == [("A#0", 20.0, 25.0, "WK")]
    assert s.makespan == pytest.approx(35.0)


def test_breakdowns_are_seeded_and_slow_the_fab():
    bd = Downtime("BD", "A", "failure", every=30, first=30, repair_mean=10, repair_dist="exponential",
                  every_dist="exponential", first_dist="exponential")
    runs = [dispatch(down_machine(20, 5.0, [bd], seed), "FIFO") for seed in (0, 0, 1)]
    for s in runs:
        s.validate(down_machine(20, 5.0, [bd]))
        assert s.makespan > 100.0 and s.downtime
    assert runs[0].downtime == runs[1].downtime != runs[2].downtime
    assert dispatch(down_machine(20, 5.0, []), "FIFO").makespan == pytest.approx(100.0)


def test_validate_rejects_lot_during_downtime():
    inst = down_machine(1, 5.0, [])
    bad = Schedule("down", "m", [Assignment(0, 0, "A#0", 0, 5)], [("A#0", 2.0, 8.0, "PM")])
    with pytest.raises(ValueError, match="overlap"):
        bad.validate(inst)


def test_downtime_blocks_exact_methods_and_serial_sim(tmp_path):
    from fabsched.sim import SerialSim

    inst = down_machine(1, 5.0, [Downtime("PM", "A", "calendar", 100, 0, 5)])
    with pytest.raises(NotImplementedError):
        inst.require_plain("x")
    with pytest.raises(NotImplementedError):
        SerialSim(inst)
    inst.to_json(tmp_path / "d.json")
    assert Instance.from_json(tmp_path / "d.json").downtime == inst.downtime


def test_convert_downtime_pm_and_area_breakdown(tmp_path):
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
    assert sorted(d.loc["BREAK_X"].index) == ["A", "B"]  # area X = tool groups A and B
    assert d.loc[("BREAK_X", "A"), ["kind", "every_dist", "repair_dist"]].tolist() == ["failure", "exponential", "exponential"]


# --- sampling -------------------------------------------------------------


def sampled_routes() -> tuple[pd.DataFrame, pd.DataFrame]:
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
    routes, tgs = sampled_routes()
    inst = build_instance(routes, tgs, {"P": 2000}, sampling_seed=7)
    ran = sum(any(op.step_id == "2" for op in j.ops) for j in inst.jobs)
    assert 0.36 < ran / 2000 < 0.44
    # Unsampled steps always run, and op indices stay consecutive.
    for j in inst.jobs:
        assert [op.step_id for op in j.ops if op.step_id != "2"] == ["1", "3"]
        assert [op.index for op in j.ops] == list(range(len(j.ops)))
    dispatch(inst, "FIFO").validate(inst)


def test_sampling_is_reproducible_and_can_be_turned_off():
    routes, tgs = sampled_routes()
    ops = lambda inst: [[op.step_id for op in j.ops] for j in inst.jobs]  # noqa: E731
    a = build_instance(routes, tgs, {"P": 50}, sampling_seed=3)
    b = build_instance(routes, tgs, {"P": 50}, sampling_seed=3)
    c = build_instance(routes, tgs, {"P": 50}, sampling_seed=4)
    assert ops(a) == ops(b) and ops(a) != ops(c)
    full = build_instance(routes, tgs, {"P": 50}, sampling_seed=None)
    assert all(len(j.ops) == 3 for j in full.jobs)


def test_convert_reads_sampling_column(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    pd.DataFrame(
        {"STEP": [1, 2], "TOOLGROUP": ["A", "MET"], "PROC_TIME": [10, 5], "SAMP": [None, 56]}
    ).to_csv(raw / "route_P.csv", index=False)
    pd.DataFrame({"TOOLGROUP": ["A", "MET"], "NUM_TOOLS": [1, 1]}).to_csv(raw / "toolgroups.csv", index=False)
    cfg = {**FAKE_CFG, "routes": {**FAKE_CFG["routes"], "sampling_column": "SAMP"}}
    routes, _ = convert_raw(raw, cfg)
    assert routes["sample_pct"].tolist() == [100.0, 56.0]
