"""SMT2020 데이터와 같은 모양의 작은 합성 fab.

SMT2020 원본 파일을 받기 전에도 모든 실험과 테스트가 돌아가게 하려고 만들었습니다.

- route는 재진입형입니다. lot이 같은 tool group으로 여러 번 돌아옵니다
  (실제 fab에서 노광 공정을 층마다 반복하는 것과 같은 구조).
- tool group마다 설비가 1~4대입니다.
- ``hetero=True``면 같은 fab에 설비별 시간 계수를 붙입니다 (한 group 안의 구형·신형 설비).
  계수는 별도 난수열에서 뽑으므로 route는 같은 속도 버전과 완전히 같습니다.
  그래서 "설비 속도 차이" 하나만 바뀐 비교가 됩니다.
"""

from __future__ import annotations

import random

from .instance import Instance, Job, Operation

AREAS = ["DIFF", "LITHO", "ETCH", "IMP", "CMP", "MET"]  # tool group 이름 앞에 붙일 공정 영역
# 설비 시간 계수 후보: 1보다 작으면 빠른 설비, 크면 느린 설비
SPEED_FACTORS = [0.7, 0.85, 1.0, 1.0, 1.2, 1.4]


def make_toyfab(
    n_lots: int = 10,
    n_products: int = 2,
    n_toolgroups: int = 8,
    route_len: int = 12,
    seed: int = 0,
    hetero: bool = False,
) -> Instance:
    """합성 fab 인스턴스 하나를 만듭니다. 같은 인자면 항상 같은 인스턴스입니다.

    n_lots: lot 수, n_products: 제품 수 (lot은 제품을 번갈아 가짐),
    n_toolgroups: tool group 수, route_len: 제품 route의 공정 수,
    hetero: 설비별 속도 차이를 넣을지.
    공정 수 = n_lots * route_len.
    """
    rng = random.Random(seed)
    groups = [f"{AREAS[i % len(AREAS)]}_{i:02d}" for i in range(n_toolgroups)]
    # group마다 설비 1~4대, 이름은 "group#번호"
    machines = {g: [f"{g}#{k}" for k in range(rng.randint(1, 4))] for g in groups}
    # group별 기준 처리시간 20~120분
    base_time = {g: rng.uniform(20, 120) for g in groups}

    # 제품별 route: 매 step마다 group을 무작위로 고르고(재진입 생김), 처리시간은 기준의 ±20%
    routes: dict[str, list[tuple[str, float]]] = {}
    for p in range(n_products):
        route = []
        for s in range(route_len):
            g = rng.choice(groups)
            route.append((g, round(base_time[g] * rng.uniform(0.8, 1.2), 1)))
        routes[f"P{p + 1}"] = route

    # lot j는 제품 P(j mod n_products + 1)의 route를 따름
    jobs = []
    for j in range(n_lots):
        product = f"P{j % n_products + 1}"
        ops = [
            Operation(job=j, index=i, toolgroup=g, proc_time=pt, step_id=f"{product}-{i + 1}")
            for i, (g, pt) in enumerate(routes[product])
        ]
        jobs.append(Job(j, product, ops))

    name = f"toyfab_l{n_lots}_p{n_products}_g{n_toolgroups}_r{route_len}_s{seed}"
    speed: dict[str, float] = {}
    if hetero:
        # route용과 다른 난수열: route가 바뀌지 않게
        hrng = random.Random(1_000_003 * (seed + 1))
        for ms in machines.values():
            if len(ms) > 1:  # 설비가 한 대뿐인 group은 고를 것이 없으므로 계수 1 유지
                speed.update({m: hrng.choice(SPEED_FACTORS) for m in ms})
        name += "_h"
    return Instance(name, jobs, machines, {"source": "toyfab", "seed": seed, "hetero": hetero}, speed)


# 실험 01이 쓰는 (lot 수, route 길이) 조합. 공정 수 48, 120, 400, 1,500.
BENCHMARK_SIZES = [(6, 8), (10, 12), (20, 20), (50, 30)]


def toyfab_benchmark(
    seeds: range | list[int] = range(3),
    n_products: int = 2,
    hetero: bool = False,
    sizes: list[tuple[int, int]] | None = None,
) -> list[Instance]:
    """합성 fab 인스턴스 묶음. seed 0~2는 결과에 보고하는 시험 세트이고,
    규칙 튜닝은 다른 seed를 써서 튜닝한 규칙이 시험 세트에 맞춰지지 않게 합니다."""
    return [
        make_toyfab(
            n_lots=lots, n_products=n_products, n_toolgroups=10, route_len=steps, seed=seed, hetero=hetero
        )
        for lots, steps in (sizes or BENCHMARK_SIZES)
        for seed in seeds
    ]
