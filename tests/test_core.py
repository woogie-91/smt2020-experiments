import pandas as pd
import pytest

from fabsched import RULES, dispatch, make_toyfab, makespan_lower_bound
from fabsched.instance import Instance, Job, Operation
from fabsched.schedule import Assignment, Schedule
from fabsched.smt2020 import build_instance, convert_raw, load_config, load_processed, save_processed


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


def test_smt2020_pipeline_on_fake_raw_files(tmp_path):
    # Fake raw files in the layout configs/smt2020.toml expects.
    raw = tmp_path / "raw"
    raw.mkdir()
    pd.DataFrame(
        {"STEP": [1, 2, 3], "TOOLGROUP": ["LITHO_1", "ETCH_1", "LITHO_1"], "PROC_TIME": [30, 2, 40]}
    ).to_csv(raw / "route_P3.csv", index=False)
    pd.DataFrame({"TOOLGROUP": ["LITHO_1", "ETCH_1"], "NUM_TOOLS": [2, 1]}).to_csv(
        raw / "toolgroups.csv", index=False
    )
    cfg = load_config("configs/smt2020.toml")
    routes, tgs = convert_raw(raw, cfg)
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
        convert_raw(raw, load_config("configs/smt2020.toml"))
