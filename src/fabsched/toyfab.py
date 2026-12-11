"""A small synthetic fab with the same shape as SMT2020 data.

It exists so every experiment and test runs before the real SMT2020 files are
downloaded. Routes are re-entrant (lots come back to the same tool groups,
like litho layers), and tool groups have 1 to 4 machines. With
``hetero=True`` the same fab gets a time factor per machine (older and newer
tools in one group), drawn from a separate random stream so the routes are
the same as the identical-machine version.
"""

from __future__ import annotations

import random

from .instance import Instance, Job, Operation

AREAS = ["DIFF", "LITHO", "ETCH", "IMP", "CMP", "MET"]
SPEED_FACTORS = [0.7, 0.85, 1.0, 1.0, 1.2, 1.4]


def make_toyfab(
    n_lots: int = 10,
    n_products: int = 2,
    n_toolgroups: int = 8,
    route_len: int = 12,
    seed: int = 0,
    hetero: bool = False,
) -> Instance:
    rng = random.Random(seed)
    groups = [f"{AREAS[i % len(AREAS)]}_{i:02d}" for i in range(n_toolgroups)]
    machines = {g: [f"{g}#{k}" for k in range(rng.randint(1, 4))] for g in groups}
    base_time = {g: rng.uniform(20, 120) for g in groups}

    routes: dict[str, list[tuple[str, float]]] = {}
    for p in range(n_products):
        route = []
        for s in range(route_len):
            g = rng.choice(groups)
            route.append((g, round(base_time[g] * rng.uniform(0.8, 1.2), 1)))
        routes[f"P{p + 1}"] = route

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
        hrng = random.Random(1_000_003 * (seed + 1))
        for ms in machines.values():
            if len(ms) > 1:
                speed.update({m: hrng.choice(SPEED_FACTORS) for m in ms})
        name += "_h"
    return Instance(name, jobs, machines, {"source": "toyfab", "seed": seed, "hetero": hetero}, speed)


# (lots, route length) pairs used by experiment 01, from 48 to 1,500 operations.
BENCHMARK_SIZES = [(6, 8), (10, 12), (20, 20), (50, 30)]


def toyfab_benchmark(
    seeds: range | list[int] = range(3),
    n_products: int = 2,
    hetero: bool = False,
    sizes: list[tuple[int, int]] | None = None,
) -> list[Instance]:
    """The toy fab instance set. Seeds 0-2 are the test set reported in
    results; tuning uses other seeds so tuned rules are not fit to it."""
    return [
        make_toyfab(
            n_lots=lots, n_products=n_products, n_toolgroups=10, route_len=steps, seed=seed, hetero=hetero
        )
        for lots, steps in (sizes or BENCHMARK_SIZES)
        for seed in seeds
    ]
