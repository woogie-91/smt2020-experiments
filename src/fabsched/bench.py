"""The benchmark shared by the learning experiments (03-06).

The toy fab with per-machine speeds (``hetero=True``): the same routes and
seeds as experiments 01-02, but machines in a tool group run at different
speeds, so the machine choice matters. Seeds 0-2 are the test set; seeds 100
and up are for training and never appear in results.

``results/hetero_bench`` holds, per instance, the instance JSON and the best
schedule found by the exact solvers (teacher data and reference values).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from .dispatch import RULES, dispatch
from .instance import Instance
from .schedule import Assignment, Schedule
from .sim import LOT_RULES, run_rule
from .toyfab import BENCHMARK_SIZES, make_toyfab

ROOT = Path(__file__).resolve().parents[2]
BENCH = ROOT / "results" / "hetero_bench"
N_PRODUCTS = 2
TOOLGROUPS = 10
TEST_SEEDS = range(3)
TEST_SIZES = BENCHMARK_SIZES[:3]  # 48, 120, 400 operations
TRAIN_SEEDS = range(100, 140)
TRAIN_SIZES = BENCHMARK_SIZES[:2]  # 48, 120 operations


def make(lots: int, steps: int, seed: int) -> Instance:
    return make_toyfab(lots, N_PRODUCTS, TOOLGROUPS, steps, seed, hetero=True)


def test_set() -> list[Instance]:
    return [make(lots, steps, s) for lots, steps in TEST_SIZES for s in TEST_SEEDS]


def train_set(seeds=TRAIN_SEEDS, sizes=TRAIN_SIZES) -> list[Instance]:
    return [make(lots, steps, s) for lots, steps in sizes for s in seeds]


def all_rules(inst: Instance) -> dict[str, Schedule]:
    """Every rule from experiment 01 (event simulation) and every lot rule in
    the step-by-step builder (earliest-finish machine), RANDOM left out."""
    out = {f"event:{r}": dispatch(inst, r) for r in RULES if r != "RANDOM"}
    out.update({f"serial:{r}": run_rule(inst, r) for r in LOT_RULES})
    return out


def best_rule(inst: Instance) -> tuple[str, Schedule]:
    rules = all_rules(inst)
    name = min(rules, key=lambda r: rules[r].makespan)
    return name, rules[name]


def save_solution(inst: Instance, sched: Schedule, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    inst.to_json(folder / f"{inst.name}.instance.json")
    pd.DataFrame([a.__dict__ for a in sched.assignments]).to_csv(folder / f"{inst.name}.schedule.csv", index=False)


def load_schedule(inst: Instance, folder: Path, method: str = "best_known") -> Schedule:
    df = pd.read_csv(folder / f"{inst.name}.schedule.csv")
    assignments = [
        Assignment(int(r.job), int(r.op_index), str(r.machine), float(r.start), float(r.end)) for r in df.itertuples()
    ]
    s = Schedule(inst.name, method, assignments)
    s.validate(inst)
    return s
