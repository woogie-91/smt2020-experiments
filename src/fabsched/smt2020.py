"""SMT2020 loader.

Two stages, so the raw file format only matters in one place:

1. ``convert_raw``: raw SMT2020 files + column map (configs/smt2020.toml)
   -> two normalized tables, saved as CSV in data/processed/<dataset>/:

   routes.csv      product, step_order, step_id, toolgroup, proc_time_min,
                   batch_min, batch_max   (batch sizes in lots; 1 = no batch)
   toolgroups.csv  toolgroup, n_machines
   releases.csv    release plan and due allowance per product and lot type
   downtime.csv    PM and breakdown events per tool group

2. ``build_instance``: normalized tables + a lot mix + a step window
   -> an FJSP ``Instance`` that every experiment uses.

A full SMT2020 route has hundreds of steps, which is far too large for an
exact MILP. The step window (``first_step``, ``n_steps``) cuts out a slice of
each route, so instances can grow step by step from toy size to fab size.
"""

from __future__ import annotations

import math
import random
import tomllib
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .instance import Downtime, Instance, Job, Operation

ROUTE_COLUMNS = [
    "product", "step_order", "step_id", "toolgroup", "proc_time_min", "batch_min", "batch_max", "sample_pct",
    "cascade_proc_min", "cascade_occupy_min",
]
TOOLGROUP_COLUMNS = ["toolgroup", "n_machines"]


def load_config(path: str | Path) -> dict:
    with open(path, "rb") as f:
        return tomllib.load(f)


def _read(path: Path, sheet: str | None = None) -> dict[str, pd.DataFrame]:
    """Read a CSV/TXT/Excel file into {sheet_or_stem: DataFrame}."""
    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xlsm", ".xls"}:
        sheets = pd.read_excel(path, sheet_name=sheet or None)
        if isinstance(sheets, pd.DataFrame):
            return {sheet or path.stem: sheets}
        return sheets
    # ASCII files: let pandas sniff the delimiter (comma, tab, semicolon).
    return {path.stem: pd.read_csv(path, sep=None, engine="python")}


def _require(df: pd.DataFrame, cols: list[str], where: str) -> None:
    missing = [c for c in cols if c and c not in df.columns]
    if missing:
        raise KeyError(
            f"{where}: columns {missing} not found. Columns present: {list(df.columns)}. "
            "Edit configs/smt2020.toml to match your files."
        )


def _batch_sizes(df: pd.DataFrame, rc: dict, where: str) -> tuple[pd.Series, pd.Series]:
    """Batch min/max in lots (1/1 where the step is not a batch step).
    Sizes given in wafers are divided by wafers_per_lot: min rounds up,
    max rounds down."""
    min_col, max_col = rc.get("batch_min_column", ""), rc.get("batch_max_column", "")
    ones = pd.Series(1, index=df.index)
    if not max_col:
        return ones, ones.copy()
    _require(df, [c for c in (min_col, max_col) if c], where)
    per = rc["wafers_per_lot"] if rc.get("batch_size_unit", "wafer") == "wafer" else 1
    hi = pd.to_numeric(df[max_col], errors="raise")
    lo = pd.to_numeric(df[min_col], errors="raise") if min_col else pd.Series(float("nan"), index=df.index)
    bmax = hi.map(lambda v: 1 if pd.isna(v) else max(1, math.floor(v / per)))
    bmin = lo.map(lambda v: 1 if pd.isna(v) else max(1, math.ceil(v / per)))
    return bmin.clip(upper=bmax).astype(int), bmax.astype(int)


def _sample_pct(df: pd.DataFrame, rc: dict, where: str) -> pd.Series:
    """Share of lots (in %) that run the step; empty cells mean 100."""
    col = rc.get("sampling_column", "")
    if not col:
        return pd.Series(100.0, index=df.index)
    _require(df, [col], where)
    pct = pd.to_numeric(df[col], errors="raise").fillna(100.0)
    if ((pct < 0) | (pct > 100)).any():
        raise ValueError(f"{where}: sampling percentages outside 0..100")
    return pct


def _cascading(
    df: pd.DataFrame, rc: dict, t: pd.Series, per_wafer: pd.Series, where: str
) -> tuple[pd.Series, pd.Series]:
    """Lot time and machine occupation on cascading steps (NaN elsewhere).

    A cascading tool takes the next wafer (per-wafer steps) or lot (per-lot
    steps) after the cascading interval c, while the current one is still
    processing. Per wafer, with W wafers and per-wafer time t: the machine is
    occupied W*c, the lot is done after (W-1)*c + t. Per lot: occupied c,
    done after t."""
    nan = pd.Series(float("nan"), index=df.index)
    col = rc.get("cascading_interval_column", "")
    if not col:
        return nan, nan.copy()
    unit_col = rc.get("cascading_unit_column", "")
    _require(df, [c for c in (col, unit_col) if c], where)
    c = pd.to_numeric(df[col], errors="raise")
    if unit_col:
        units = df[unit_col].astype(str).str.lower().str.strip()
        bad = set(units[c.notna()]) - _TO_MINUTES.keys()
        if bad:
            raise ValueError(f"{where}: unknown cascading interval units {sorted(bad)}")
        c = c * units.map(_TO_MINUTES)
    else:
        c = c * rc["time_scale_to_minutes"]
    w = rc["wafers_per_lot"]
    proc = ((w - 1) * c + t).where(per_wafer, t).where(c.notna())
    occupy = (w * c).where(per_wafer, c).where(c.notna())
    return proc, occupy.clip(upper=proc)


def convert_raw(raw_dir: str | Path, cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    raw_dir = Path(raw_dir)
    rc, tc = cfg["routes"], cfg["toolgroups"]

    route_files = sorted(raw_dir.glob(rc["files"]))
    if not route_files:
        raise FileNotFoundError(f"no route files match {rc['files']!r} under {raw_dir}")

    frames = []
    for path in route_files:
        for name, df in _read(path, rc.get("sheet") or None).items():
            cols = [rc["step_column"], rc["toolgroup_column"], rc["proc_time_column"]]
            if rc["product_from"] == "column":
                cols.append(rc["product_column"])
            if rc.get("proc_time_unit_column"):
                cols.append(rc["proc_time_unit_column"])
            _require(df, cols, f"{path.name}:{name}")

            out = pd.DataFrame(index=df.index)
            if rc["product_from"] == "column":
                out["product"] = df[rc["product_column"]].astype(str)
            else:  # "filename" or "sheet": one product per file/sheet
                out["product"] = name
            out["step_id"] = df[rc["step_column"]].astype(str)
            out["toolgroup"] = df[rc["toolgroup_column"]].astype(str).str.strip()
            t = pd.to_numeric(df[rc["proc_time_column"]], errors="raise") * rc["time_scale_to_minutes"]
            unit_col = rc.get("proc_time_unit_column")
            unit = (
                df[unit_col].astype(str).str.lower()
                if unit_col
                else pd.Series(rc["proc_time_unit_default"], index=df.index)
            )
            per_wafer = unit.str.startswith("wafer")
            out["proc_time_min"] = t.where(~per_wafer, t * rc["wafers_per_lot"])
            out["batch_min"], out["batch_max"] = _batch_sizes(df, rc, f"{path.name}:{name}")
            out["sample_pct"] = _sample_pct(df, rc, f"{path.name}:{name}")
            out["cascade_proc_min"], out["cascade_occupy_min"] = _cascading(
                df, rc, t, per_wafer, f"{path.name}:{name}"
            )
            frames.append(out)

    routes = pd.concat(frames, ignore_index=True)
    routes["step_order"] = routes.groupby("product").cumcount()
    routes = routes[ROUTE_COLUMNS]

    tg_files = sorted(raw_dir.glob(tc["file"]))
    if not tg_files:
        raise FileNotFoundError(f"no tool group file matches {tc['file']!r} under {raw_dir}")
    tg_df = next(iter(_read(tg_files[0], tc.get("sheet") or None).values()))
    _require(tg_df, [tc["toolgroup_column"], tc["n_machines_column"]], tg_files[0].name)
    toolgroups = pd.DataFrame(
        {
            "toolgroup": tg_df[tc["toolgroup_column"]].astype(str).str.strip(),
            "n_machines": pd.to_numeric(tg_df[tc["n_machines_column"]]).astype(int),
        }
    ).drop_duplicates("toolgroup")

    unknown = set(routes["toolgroup"]) - set(toolgroups["toolgroup"])
    if unknown:
        raise ValueError(f"route tool groups missing from the tool group table: {sorted(unknown)[:10]}")
    return routes, toolgroups


RELEASE_COLUMNS = [
    "product", "lot_type", "priority", "start_offset_min", "interval_min", "lots_per_release", "due_allowance_min",
]
_TO_MINUTES = {"sec": 1 / 60, "s": 1 / 60, "min": 1.0, "hr": 60.0, "h": 60.0, "hour": 60.0, "day": 1440.0, "d": 1440.0}


def convert_releases(raw_dir: str | Path, cfg: dict) -> pd.DataFrame | None:
    """Release plan per product and lot type (constant interval only), or
    None if the config has no [releases] section."""
    lc = cfg.get("releases")
    if not lc:
        return None
    raw_dir = Path(raw_dir)
    files = sorted(raw_dir.glob(lc["file"]))
    if not files:
        raise FileNotFoundError(f"no release file matches {lc['file']!r} under {raw_dir}")
    df = next(iter(_read(files[0], lc.get("sheet") or None).values()))
    cols = [lc[c] for c in ("product_column", "lot_type_column", "interval_column", "interval_unit_column",
                            "lots_per_release_column", "start_column", "priority_column", "distribution_column")]
    _require(df, cols, files[0].name)
    df = df.dropna(subset=[lc["product_column"]])
    dist = df[lc["distribution_column"]].astype(str).str.lower().str.strip()
    if (dist != "constant").any():
        raise ValueError(f"{files[0].name}: only constant release intervals are supported, got {sorted(set(dist))}")
    units = df[lc["interval_unit_column"]].astype(str).str.lower().str.strip()
    unknown = set(units) - _TO_MINUTES.keys()
    if unknown:
        raise ValueError(f"{files[0].name}: unknown release interval units {sorted(unknown)}")
    start = pd.to_datetime(df[lc["start_column"]])
    out = pd.DataFrame(
        {
            "product": df[lc["product_column"]].astype(str).str.strip(),
            "lot_type": df[lc["lot_type_column"]].astype(str).str.strip(),
            "priority": pd.to_numeric(df[lc["priority_column"]]).astype(int),
            "start_offset_min": (start - start.min()).dt.total_seconds() / 60,
            "interval_min": pd.to_numeric(df[lc["interval_column"]]) * units.map(_TO_MINUTES),
            "lots_per_release": pd.to_numeric(df[lc["lots_per_release_column"]]).astype(int),
        }
    )
    # Due date in SMT2020 is a date for a lot started on START DATE, so
    # DUE DATE - START DATE is the time a lot of that type is allowed from
    # release to completion of its whole route.
    if lc.get("due_column"):
        _require(df, [lc["due_column"]], files[0].name)
        out["due_allowance_min"] = (pd.to_datetime(df[lc["due_column"]]) - start).dt.total_seconds() / 60
    else:
        out["due_allowance_min"] = float("nan")
    return out[RELEASE_COLUMNS].reset_index(drop=True)


DOWNTIME_COLUMNS = [
    "name", "toolgroup", "kind", "every", "first", "repair_mean", "repair_offset", "repair_dist", "every_dist",
    "first_dist",
]


def _in_minutes(values: pd.Series, units: pd.Series, where: str) -> pd.Series:
    """Values in minutes; values whose unit is wafers are kept as wafer counts."""
    units = units.astype(str).str.lower().str.strip()
    per_wafer = units.str.startswith("wafer")
    bad = set(units[~per_wafer]) - _TO_MINUTES.keys()
    if bad:
        raise ValueError(f"{where}: unknown time units {sorted(bad)}")
    v = pd.to_numeric(values)
    return v.where(per_wafer, v * units.map(_TO_MINUTES))


def _downtime_sheet(df: pd.DataFrame, sc: dict, areas: dict[str, list[str]], where: str) -> pd.DataFrame:
    """One PM or breakdown sheet -> DOWNTIME_COLUMNS rows, one per tool group
    (an event valid for an area is copied to every tool group of the area)."""
    _require(df, [v for k, v in sc.items() if k.endswith("_column")], where)
    df = df.dropna(subset=[sc["name_column"]])
    rows = []
    every_unit = df[sc["every_unit_column"]].astype(str).str.lower().str.strip()
    first_unit = df[sc["first_unit_column"]].astype(str).str.lower().str.strip()
    per_wafer = every_unit.str.startswith("wafer")
    if (per_wafer != first_unit.str.startswith("wafer")).any():
        raise ValueError(f"{where}: an event counts wafers for one interval but time for the other")
    kind = df[sc["type_column"]].astype(str).str.lower()
    time_kind = sc.get("time_kind", "calendar")
    every = _in_minutes(df[sc["every_column"]], every_unit, where)
    first = _in_minutes(df[sc["first_column"]], first_unit, where)
    repair = _in_minutes(df[sc["repair_mean_column"]], df[sc["repair_unit_column"]], where)
    offset = (
        _in_minutes(df[sc["repair_offset_column"]].fillna(0), df[sc["repair_unit_column"]], where)
        if sc.get("repair_offset_column") else pd.Series(0.0, index=df.index)
    )
    every_dist = (
        df[sc["every_dist_column"]].astype(str).str.lower().str.strip()
        if sc.get("every_dist_column") else pd.Series("constant", index=df.index)
    )
    for i in df.index:
        valid = str(df.at[i, sc["valid_for_column"]]).strip().lower()
        target = str(df.at[i, sc["target_column"]]).strip()
        if valid == "toolgroup":
            groups = [target]
        elif valid == "area":
            if target not in areas:
                raise ValueError(f"{where}: area {target!r} not in the tool group table")
            groups = areas[target]
        else:
            raise ValueError(f"{where}: events valid for {valid!r} are not supported")
        if not per_wafer[i] and "counter" in kind[i]:
            raise ValueError(f"{where}: counter-based event {df.at[i, sc['name_column']]} without wafer units")
        for g in groups:
            rows.append({
                "name": str(df.at[i, sc["name_column"]]).strip(),
                "toolgroup": g,
                "kind": "wafers" if per_wafer[i] else time_kind,
                "every": float(every[i]),
                "first": float(first[i]),
                "repair_mean": float(repair[i]),
                "repair_offset": float(offset[i]),
                "repair_dist": str(df.at[i, sc["repair_dist_column"]]).lower().strip(),
                "every_dist": every_dist[i],
                "first_dist": str(df.at[i, sc["first_dist_column"]]).lower().strip(),
            })
    return pd.DataFrame(rows, columns=DOWNTIME_COLUMNS)


def convert_downtime(raw_dir: str | Path, cfg: dict) -> pd.DataFrame | None:
    """PM and breakdown events per tool group (see ``Downtime``), or None if
    the config has no [downtime] section. ``every``/``first`` are minutes, or
    wafers for counter-based PMs; repairs are minutes."""
    dc = cfg.get("downtime")
    if not dc:
        return None
    raw_dir = Path(raw_dir)
    files = sorted(raw_dir.glob(dc["file"]))
    if not files:
        raise FileNotFoundError(f"no downtime file matches {dc['file']!r} under {raw_dir}")
    tc = cfg["toolgroups"]
    tg_df = next(iter(_read(files[0], tc.get("sheet") or None).values()))
    areas: dict[str, list[str]] = {}
    if dc.get("area_column"):
        _require(tg_df, [dc["area_column"]], files[0].name)
        for g, a in zip(tg_df[tc["toolgroup_column"]].astype(str).str.strip(), tg_df[dc["area_column"]].astype(str).str.strip()):
            areas.setdefault(a, []).append(g)
    frames = []
    for part, time_kind in (("pm", "calendar"), ("breakdown", "failure")):
        sc = dc.get(part)
        if not sc:
            continue
        df = next(iter(_read(files[0], sc["sheet"]).values()))
        frames.append(_downtime_sheet(df, {**sc, "time_kind": time_kind}, areas, f"{files[0].name}:{sc['sheet']}"))
    return pd.concat(frames, ignore_index=True) if frames else None


def load_downtime(proc_dir: str | Path) -> pd.DataFrame | None:
    path = Path(proc_dir) / "downtime.csv"
    return pd.read_csv(path, dtype={"name": str, "toolgroup": str}) if path.exists() else None


def save_processed(
    routes: pd.DataFrame,
    toolgroups: pd.DataFrame,
    out_dir: str | Path,
    releases: pd.DataFrame | None = None,
    downtime: pd.DataFrame | None = None,
) -> None:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    routes.to_csv(out_dir / "routes.csv", index=False)
    toolgroups.to_csv(out_dir / "toolgroups.csv", index=False)
    if releases is not None:
        releases.to_csv(out_dir / "releases.csv", index=False)
    if downtime is not None:
        downtime.to_csv(out_dir / "downtime.csv", index=False)


def load_releases(proc_dir: str | Path) -> pd.DataFrame | None:
    path = Path(proc_dir) / "releases.csv"
    if not path.exists():
        return None
    rel = pd.read_csv(path, dtype={"product": str, "lot_type": str})
    if "due_allowance_min" not in rel.columns:  # converted before due dates were supported
        rel["due_allowance_min"] = float("nan")
    return rel


def _release_row(releases: pd.DataFrame, product: str, lot_type: str) -> pd.Series:
    rows = releases[(releases["product"] == product) & releases["lot_type"].str.contains(lot_type, regex=False)]
    if len(rows) != 1:
        raise KeyError(f"need exactly one {lot_type!r} release row for {product!r}, found {len(rows)}")
    return rows.iloc[0]


def release_times(releases: pd.DataFrame, product: str, count: int, lot_type: str = "Regular") -> list[float]:
    """Release time of each of ``count`` lots of ``product``: the rows whose
    lot type contains ``lot_type``, at start + (k // lots_per_release) * interval."""
    r = _release_row(releases, product, lot_type)
    return [float(r.start_offset_min + (k // int(r.lots_per_release)) * r.interval_min) for k in range(count)]


@dataclass(frozen=True)
class LotPlan:
    product: str
    lot_type: str
    priority: int
    release: float
    due_allowance: float | None  # minutes from release to due, whole route


def plan_by_count(
    lots: dict[str, int], releases: pd.DataFrame | None, lot_type: str = "Regular"
) -> list[LotPlan]:
    """``lots[product]`` lots of one lot type each, released on its plan
    (or all at time 0 without ``releases``)."""
    out = []
    for product, count in lots.items():
        if releases is None:
            out += [LotPlan(product, "", 0, 0.0, None) for _ in range(count)]
            continue
        r = _release_row(releases, product, lot_type)
        allow = None if pd.isna(r.due_allowance_min) else float(r.due_allowance_min)
        for t in release_times(releases, product, count, lot_type):
            out.append(LotPlan(product, str(r.lot_type), int(r.priority), t, allow))
    return out


def plan_by_horizon(releases: pd.DataFrame, horizon_min: float, products: list[str] | None = None) -> list[LotPlan]:
    """Every lot of every lot type released in [0, horizon_min) on the
    release plan, i.e. the release target (wafer starts per week) for that
    span. Sorted by release time, then priority (highest first)."""
    out = []
    for r in releases.itertuples(index=False):
        if products is not None and r.product not in products:
            continue
        allow = None if pd.isna(r.due_allowance_min) else float(r.due_allowance_min)
        k = 0
        while (t := r.start_offset_min + k * r.interval_min) < horizon_min:
            out += [LotPlan(r.product, r.lot_type, int(r.priority), float(t), allow)] * int(r.lots_per_release)
            k += 1
    return sorted(out, key=lambda p: (p.release, -p.priority, p.product, p.lot_type))


def load_processed(proc_dir: str | Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    proc_dir = Path(proc_dir)
    routes = pd.read_csv(proc_dir / "routes.csv", dtype={"step_id": str, "toolgroup": str, "product": str})
    # Files converted before batching / sampling were supported.
    for col, default in (
        ("batch_min", 1), ("batch_max", 1), ("sample_pct", 100.0),
        ("cascade_proc_min", float("nan")), ("cascade_occupy_min", float("nan")),
    ):
        if col not in routes.columns:
            routes[col] = default
    toolgroups = pd.read_csv(proc_dir / "toolgroups.csv", dtype={"toolgroup": str})
    return routes, toolgroups


def build_instance(
    routes: pd.DataFrame,
    toolgroups: pd.DataFrame,
    lots: dict[str, int] | None = None,
    first_step: int = 0,
    n_steps: int | None = None,
    name: str | None = None,
    batching: bool = True,
    sampling_seed: int | None = 0,
    releases: pd.DataFrame | None = None,
    lot_type: str = "Regular",
    horizon_min: float | None = None,
    products: list[str] | None = None,
    cascading: bool = True,
    downtime: pd.DataFrame | None = None,
    downtime_seed: int = 0,
    wafers_per_lot: int = 25,
) -> Instance:
    """Make an FJSP instance whose lots each run the route steps
    ``first_step .. first_step + n_steps - 1`` of their product.

    Which lots: either ``lots[product]`` lots of one ``lot_type``
    (``plan_by_count``), or with ``horizon_min`` every lot of every lot type
    released before that time (``plan_by_horizon``, needs ``releases``),
    optionally only for ``products``.

    Due dates: a lot's due date is its release plus its lot type's allowance,
    scaled by the share of the route the window covers (expected processing
    time of the window / of the whole route, sampling included), because the
    SMT2020 allowance is for the whole route.

    Cascading steps (``cascade_*`` columns) take their shorter lot time and
    machine occupation; ``cascading=False`` uses the plain processing time.

    ``downtime`` (from ``load_downtime``) adds the PM and breakdown events of
    the tool groups the lots use; ``dispatch`` simulates them with
    ``downtime_seed``. Counter-based PMs count ``wafers_per_lot`` per lot.

    With ``batching=False`` batch steps become single-lot steps that still
    take the full batch time (the old behaviour, kept for comparison).

    Sampled steps (``sample_pct`` < 100, mostly metrology) are run by each lot
    with that probability, drawn once per lot and step from
    ``random.Random(sampling_seed)``, so the same seed gives the same instance.
    A skipped step is left out of the lot's route. ``sampling_seed=None``
    runs every step on every lot (the old behaviour). ``n_steps`` counts
    route steps before sampling, so lots of one product can have different
    numbers of operations.

    With ``releases`` (from ``load_releases``), the k-th lot of a product is
    released on that product's ``lot_type`` release plan (see
    ``release_times``); without it every lot is released at time 0."""
    if horizon_min is not None:
        if releases is None:
            raise ValueError("horizon_min needs the release plan (releases)")
        plan = plan_by_horizon(releases, horizon_min, products)
    elif lots is not None:
        plan = plan_by_count(lots, releases, lot_type)
    else:
        raise ValueError("give lots or horizon_min")

    rng = random.Random(sampling_seed) if sampling_seed is not None else None
    n_machines = dict(zip(toolgroups["toolgroup"], toolgroups["n_machines"]))
    end = None if n_steps is None else first_step + n_steps
    routes = routes.copy()
    for col in ("cascade_proc_min", "cascade_occupy_min"):
        if col not in routes.columns:
            routes[col] = float("nan")
    cascade = routes["cascade_proc_min"].notna() & cascading
    routes["lot_time"] = routes["proc_time_min"].where(~cascade, routes["cascade_proc_min"])
    routes["occupy"] = routes["cascade_occupy_min"].where(cascade)
    windows: dict[str, list] = {}
    due_scale: dict[str, float] = {}
    for product in dict.fromkeys(p.product for p in plan):
        route = routes[routes["product"] == product].sort_values("step_order")
        if route.empty:
            raise KeyError(f"product {product!r} not in routes; have {sorted(routes['product'].unique())}")
        window = route.iloc[first_step:end]
        windows[product] = list(window.itertuples(index=False))
        expected = lambda r: (r["lot_time"] * r["sample_pct"] / 100).sum()  # noqa: E731
        due_scale[product] = expected(window) / expected(route)

    jobs: list[Job] = []
    for lot in plan:
        jid = len(jobs)
        steps = []
        for row in windows[lot.product]:
            # Draw for every step, sampled or not, so the draws of one
            # lot do not depend on which steps happen to be sampled.
            u = rng.random() * 100 if rng else None
            if u is None or float(row.sample_pct) >= 100 or u < float(row.sample_pct):
                steps.append(row)
        ops = [
            Operation(
                jid,
                i,
                row.toolgroup,
                float(row.lot_time),
                str(row.step_id),
                int(row.batch_min) if batching else 1,
                int(row.batch_max) if batching else 1,
                None if pd.isna(row.occupy) else float(row.occupy),
            )
            for i, row in enumerate(steps)
        ]
        due = None if lot.due_allowance is None else lot.release + lot.due_allowance * due_scale[lot.product]
        jobs.append(Job(jid, lot.product, ops, lot.release, due, lot.priority, lot.lot_type))

    used = sorted({op.toolgroup for j in jobs for op in j.ops})
    machines = {g: [f"{g}#{k}" for k in range(int(n_machines[g]))] for g in used}
    if name is None:
        if horizon_min is not None:
            mix = f"h{horizon_min / 1440:g}d" + ("" if products is None else "_" + "_".join(products))
        else:
            mix = "_".join(f"{p}x{c}" for p, c in lots.items())
        name = (
            f"smt2020_{mix}_s{first_step}_n{n_steps or 'all'}"
            + ("" if batching else "_nobatch")
            + ("" if cascading else "_nocascade")
            + ("" if releases is not None else "_t0")
            + ("_nosample" if sampling_seed is None else f"_seed{sampling_seed}")
            + ("" if downtime is None else f"_down{downtime_seed}")
        )
    events = []
    if downtime is not None:
        events = [
            Downtime(**{**r, "name": str(r["name"]), "toolgroup": str(r["toolgroup"])})
            for r in downtime[downtime["toolgroup"].isin(used)].to_dict("records")
        ]
    meta = {
        "source": "smt2020", "lots": lots, "horizon_min": horizon_min, "first_step": first_step,
        "n_steps": n_steps, "batching": batching, "cascading": cascading, "sampling_seed": sampling_seed,
        "releases": (lot_type if horizon_min is None else "all") if releases is not None else None,
        "downtime_seed": downtime_seed if downtime is not None else None,
    }
    return Instance(name, jobs, machines, meta, {}, events, downtime_seed, wafers_per_lot)
