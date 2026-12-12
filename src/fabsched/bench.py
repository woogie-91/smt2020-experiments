"""학습 실험(03~06)이 함께 쓰는 벤치마크.

설비별 속도가 다른 합성 fab(``hetero=True``)입니다. route와 seed는 실험 01~02와
같지만 tool group 안 설비 속도가 달라서 설비 선택이 결과를 바꿉니다.

- seed 0~2: 시험 세트 (결과 표에 나오는 인스턴스)
- seed 100 이상: 학습용. 결과 표에는 절대 나오지 않습니다.

``results/hetero_bench`` 폴더에는 인스턴스마다 인스턴스 JSON과, 최적해 솔버가 찾은
가장 좋은 스케줄(모방학습의 교사 데이터이자 비교 기준값)이 저장됩니다.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from .dispatch import RULES, dispatch
from .instance import Instance
from .schedule import Assignment, Schedule
from .sim import LOT_RULES, run_rule
from .toyfab import BENCHMARK_SIZES, make_toyfab

ROOT = Path(__file__).resolve().parents[2]  # 저장소 최상위 폴더
BENCH = ROOT / "results" / "hetero_bench"
N_PRODUCTS = 2
TOOLGROUPS = 10
TEST_SEEDS = range(3)
TEST_SIZES = BENCHMARK_SIZES[:3]  # 공정 48, 120, 400개
TRAIN_SEEDS = range(100, 140)
TRAIN_SIZES = BENCHMARK_SIZES[:2]  # 공정 48, 120개 (작은 인스턴스로 학습해 큰 인스턴스에 적용)


def make(lots: int, steps: int, seed: int) -> Instance:
    """벤치마크 설정으로 인스턴스 하나를 만듭니다."""
    return make_toyfab(lots, N_PRODUCTS, TOOLGROUPS, steps, seed, hetero=True)


def test_set() -> list[Instance]:
    """시험 세트: 크기 3종 x seed 3개 = 9개."""
    return [make(lots, steps, s) for lots, steps in TEST_SIZES for s in TEST_SEEDS]


def train_set(seeds=TRAIN_SEEDS, sizes=TRAIN_SIZES) -> list[Instance]:
    """학습 세트 (기본: 크기 2종 x seed 40개 = 80개)."""
    return [make(lots, steps, s) for lots, steps in sizes for s in seeds]


def all_rules(inst: Instance) -> dict[str, Schedule]:
    """실험 01의 모든 규칙(이벤트 시뮬레이션)과, 공정 하나씩 쌓는 빌더의 모든 lot 규칙
    (가장 빨리 끝나는 설비 선택)을 돌린 결과. RANDOM은 제외합니다.

    이름 앞의 "event:"/"serial:"이 어느 시뮬레이터인지 나타냅니다.
    """
    out = {f"event:{r}": dispatch(inst, r) for r in RULES if r != "RANDOM"}
    out.update({f"serial:{r}": run_rule(inst, r) for r in LOT_RULES})
    return out


def best_rule(inst: Instance) -> tuple[str, Schedule]:
    """makespan이 가장 짧은 규칙과 그 스케줄. 솔버의 시작해와 학습 결과의 비교 기준으로 씁니다."""
    rules = all_rules(inst)
    name = min(rules, key=lambda r: rules[r].makespan)
    return name, rules[name]


def save_solution(inst: Instance, sched: Schedule, folder: Path) -> None:
    """인스턴스 JSON과 스케줄 CSV를 저장합니다."""
    folder.mkdir(parents=True, exist_ok=True)
    inst.to_json(folder / f"{inst.name}.instance.json")
    pd.DataFrame([a.__dict__ for a in sched.assignments]).to_csv(folder / f"{inst.name}.schedule.csv", index=False)


def load_schedule(inst: Instance, folder: Path, method: str = "best_known") -> Schedule:
    """저장된 스케줄 CSV를 읽고, 인스턴스에 맞는지 검사까지 합니다."""
    df = pd.read_csv(folder / f"{inst.name}.schedule.csv")
    assignments = [
        Assignment(int(r.job), int(r.op_index), str(r.machine), float(r.start), float(r.end)) for r in df.itertuples()
    ]
    s = Schedule(inst.name, method, assignments)
    s.validate(inst)  # 파일이 손상됐거나 인스턴스가 바뀌었으면 여기서 오류
    return s
