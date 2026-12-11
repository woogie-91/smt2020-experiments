"""SMT2020 loader.

Two stages, so the raw file format only matters in one place:

1. ``convert_raw``: raw SMT2020 files + column map (configs/smt2020.toml)
   -> two normalized tables, saved as CSV in data/processed/<dataset>/:

   routes.csv      product, step_order, step_id, toolgroup, proc_time_min
   toolgroups.csv  toolgroup, n_machines

2. ``build_instance``: normalized tables + a lot mix + a step window
   -> an FJSP ``Instance`` that every experiment uses.

A full SMT2020 route has hundreds of steps, which is far too large for an
exact MILP. The step window (``first_step``, ``n_steps``) cuts out a slice of
each route, so instances can grow step by step from toy size to fab size.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pandas as pd

from .instance import Instance, Job, Operation

ROUTE_COLUMNS = ["product", "step_order", "step_id", "toolgroup", "proc_time_min"]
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


def save_processed(routes: pd.DataFrame, toolgroups: pd.DataFrame, out_dir: str | Path) -> None:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    routes.to_csv(out_dir / "routes.csv", index=False)
    toolgroups.to_csv(out_dir / "toolgroups.csv", index=False)


def load_processed(proc_dir: str | Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    proc_dir = Path(proc_dir)
    routes = pd.read_csv(proc_dir / "routes.csv", dtype={"step_id": str, "toolgroup": str, "product": str})
    toolgroups = pd.read_csv(proc_dir / "toolgroups.csv", dtype={"toolgroup": str})
    return routes, toolgroups


def build_instance(
    routes: pd.DataFrame,
    toolgroups: pd.DataFrame,
    lots: dict[str, int],
    first_step: int = 0,
    n_steps: int | None = None,
    name: str | None = None,
) -> Instance:
    """Make an FJSP instance: ``lots[product]`` lots, each running the route
    steps ``first_step .. first_step + n_steps - 1`` of its product."""
    n_machines = dict(zip(toolgroups["toolgroup"], toolgroups["n_machines"]))
    jobs: list[Job] = []
    for product, count in lots.items():
        route = routes[routes["product"] == product].sort_values("step_order")
        if route.empty:
            raise KeyError(f"product {product!r} not in routes; have {sorted(routes['product'].unique())}")
        end = None if n_steps is None else first_step + n_steps
        window = route.iloc[first_step:end]
        for _ in range(count):
            jid = len(jobs)
            ops = [
                Operation(jid, i, row.toolgroup, float(row.proc_time_min), str(row.step_id))
                for i, row in enumerate(window.itertuples(index=False))
            ]
            jobs.append(Job(jid, product, ops))

    used = sorted({op.toolgroup for j in jobs for op in j.ops})
    machines = {g: [f"{g}#{k}" for k in range(int(n_machines[g]))] for g in used}
    if name is None:
        mix = "_".join(f"{p}x{c}" for p, c in lots.items())
        name = f"smt2020_{mix}_s{first_step}_n{n_steps or 'all'}"
    meta = {"source": "smt2020", "lots": lots, "first_step": first_step, "n_steps": n_steps}
    return Instance(name, jobs, machines, meta)
