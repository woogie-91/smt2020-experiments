"""SMT2020 데이터 로더.

원본 파일 형식이 한 곳에서만 문제가 되도록 두 단계로 나눕니다.

1. ``convert_raw`` 등: SMT2020 원본 파일 + 열 이름 설정(configs/smt2020.toml)
   -> 정리된 표, data/processed/<dataset>/ 아래 CSV로 저장:

   routes.csv      product, step_order, step_id, toolgroup, proc_time_min,
                   batch_min, batch_max (배치 크기는 lot 단위, 1 = 배치 아님),
                   sample_pct (그 step을 거치는 lot 비율 %),
                   cascade_proc_min, cascade_occupy_min (cascading step의 lot 시간과 설비 점유 시간)
   toolgroups.csv  toolgroup, n_machines
   releases.csv    제품·lot 유형별 투입 계획과 납기 여유
   downtime.csv    tool group별 PM·고장 이벤트

2. ``build_instance``: 정리된 표 + lot 구성 + step 구간
   -> 모든 실험이 쓰는 FJSP ``Instance``.

SMT2020 route 하나는 step이 수백 개라 MILP로 최적해를 구하기에는 너무 큽니다.
step 구간(``first_step``, ``n_steps``)으로 route의 일부만 잘라 쓰면,
인스턴스 크기를 작은 장난감 크기부터 fab 전체 크기까지 단계적으로 키울 수 있습니다.
"""

from __future__ import annotations

import math
import random
import tomllib
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .instance import Downtime, Instance, Job, Operation

# 정리된 표의 열 이름 (원본 형식이 달라도 변환 뒤에는 항상 이 열만 남음)
ROUTE_COLUMNS = [
    "product", "step_order", "step_id", "toolgroup", "proc_time_min", "batch_min", "batch_max", "sample_pct",
    "cascade_proc_min", "cascade_occupy_min",
]
TOOLGROUP_COLUMNS = ["toolgroup", "n_machines"]


def load_config(path: str | Path) -> dict:
    """TOML 설정 파일을 읽습니다 (원본 파일 이름 패턴, 열 이름, 단위)."""
    with open(path, "rb") as f:
        return tomllib.load(f)


def _read(path: Path, sheet: str | None = None) -> dict[str, pd.DataFrame]:
    """CSV/TXT/Excel 파일을 {시트 이름 또는 파일 이름: DataFrame}으로 읽습니다."""
    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xlsm", ".xls"}:
        sheets = pd.read_excel(path, sheet_name=sheet or None)
        if isinstance(sheets, pd.DataFrame):
            return {sheet or path.stem: sheets}
        return sheets
    # 텍스트 파일: 구분자(쉼표, 탭, 세미콜론)는 pandas가 추측
    return {path.stem: pd.read_csv(path, sep=None, engine="python")}


def _require(df: pd.DataFrame, cols: list[str], where: str) -> None:
    """필요한 열이 없으면, 있는 열 목록과 함께 설정 파일을 고치라는 오류를 냅니다."""
    missing = [c for c in cols if c and c not in df.columns]
    if missing:
        raise KeyError(
            f"{where}: columns {missing} not found. Columns present: {list(df.columns)}. "
            "Edit configs/smt2020.toml to match your files."
        )


def _batch_sizes(df: pd.DataFrame, rc: dict, where: str) -> tuple[pd.Series, pd.Series]:
    """배치 최소·최대 크기를 lot 단위로 (배치 step이 아니면 1/1).
    웨이퍼 단위로 주어지면 wafers_per_lot으로 나눕니다. 최소는 올림, 최대는 내림
    (최대를 올리면 설비 용량을 넘을 수 있으므로)."""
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
    """그 step을 거치는 lot 비율(%). 빈 칸은 100 (계측 step은 일부 lot만 샘플링)."""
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
    """cascading step의 lot 처리시간과 설비 점유시간 (다른 step은 NaN).

    cascading 설비는 지금 웨이퍼(또는 lot)를 처리하는 동안, cascading 간격 c가 지나면
    다음 웨이퍼(웨이퍼 단위 step) 또는 lot(lot 단위 step)을 받습니다.

    웨이퍼 단위 (W = lot당 웨이퍼 수, t = 웨이퍼 하나의 처리시간):
        설비 점유 = W * c,   lot 완료 = (W - 1) * c + t
    lot 단위:
        설비 점유 = c,       lot 완료 = t
    점유가 완료보다 길 수는 없으므로 마지막에 잘라 줍니다."""
    nan = pd.Series(float("nan"), index=df.index)
    col = rc.get("cascading_interval_column", "")
    if not col:
        return nan, nan.copy()
    unit_col = rc.get("cascading_unit_column", "")
    _require(df, [c for c in (col, unit_col) if c], where)
    c = pd.to_numeric(df[col], errors="raise")  # cascading 간격
    if unit_col:
        units = df[unit_col].astype(str).str.lower().str.strip()
        bad = set(units[c.notna()]) - _TO_MINUTES.keys()
        if bad:
            raise ValueError(f"{where}: unknown cascading interval units {sorted(bad)}")
        c = c * units.map(_TO_MINUTES)  # 분 단위로
    else:
        c = c * rc["time_scale_to_minutes"]
    w = rc["wafers_per_lot"]
    proc = ((w - 1) * c + t).where(per_wafer, t).where(c.notna())
    occupy = (w * c).where(per_wafer, c).where(c.notna())
    return proc, occupy.clip(upper=proc)


def convert_raw(raw_dir: str | Path, cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """route 파일과 tool group 파일을 정리된 routes, toolgroups 표로 바꿉니다.

    제품 이름은 열에서(product_from = "column") 또는 파일·시트 이름에서 가져옵니다.
    처리시간이 웨이퍼 단위면 lot 단위(x wafers_per_lot)로 바꿉니다.
    """
    raw_dir = Path(raw_dir)
    rc, tc = cfg["routes"], cfg["toolgroups"]

    route_files = sorted(raw_dir.glob(rc["files"]))
    if not route_files:
        raise FileNotFoundError(f"no route files match {rc['files']!r} under {raw_dir}")

    frames = []
    for path in route_files:
        # 파일(또는 시트) 하나를 정리된 열로 바꿔 frames에 모음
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
            t = pd.to_numeric(df[rc["proc_time_column"]], errors="raise") * rc["time_scale_to_minutes"]  # 분
            unit_col = rc.get("proc_time_unit_column")
            unit = (
                df[unit_col].astype(str).str.lower()
                if unit_col
                else pd.Series(rc["proc_time_unit_default"], index=df.index)
            )
            per_wafer = unit.str.startswith("wafer")  # 웨이퍼 단위 처리시간인 행
            out["proc_time_min"] = t.where(~per_wafer, t * rc["wafers_per_lot"])  # lot 하나의 처리시간
            out["batch_min"], out["batch_max"] = _batch_sizes(df, rc, f"{path.name}:{name}")
            out["sample_pct"] = _sample_pct(df, rc, f"{path.name}:{name}")
            out["cascade_proc_min"], out["cascade_occupy_min"] = _cascading(
                df, rc, t, per_wafer, f"{path.name}:{name}"
            )
            frames.append(out)

    routes = pd.concat(frames, ignore_index=True)
    routes["step_order"] = routes.groupby("product").cumcount()  # 제품별 0, 1, 2, ... (파일의 행 순서 = route 순서)
    routes = routes[ROUTE_COLUMNS]

    # tool group별 설비 수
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

    # route에 나오는 모든 tool group이 설비 표에 있어야 함
    unknown = set(routes["toolgroup"]) - set(toolgroups["toolgroup"])
    if unknown:
        raise ValueError(f"route tool groups missing from the tool group table: {sorted(unknown)[:10]}")
    return routes, toolgroups


RELEASE_COLUMNS = [
    "product", "lot_type", "priority", "start_offset_min", "interval_min", "lots_per_release", "due_allowance_min",
]
# 시간 단위 -> 분
_TO_MINUTES = {"sec": 1 / 60, "s": 1 / 60, "min": 1.0, "hr": 60.0, "h": 60.0, "hour": 60.0, "day": 1440.0, "d": 1440.0}


def convert_releases(raw_dir: str | Path, cfg: dict) -> pd.DataFrame | None:
    """제품·lot 유형별 투입 계획 (일정 간격 투입만 지원).
    설정에 [releases] 절이 없으면 None.

    결과 열: 첫 투입 시각(가장 이른 START DATE 기준, 분), 투입 간격(분),
    한 번에 투입하는 lot 수, 우선순위, 납기 여유(분)."""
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
    # SMT2020의 납기는 "START DATE에 시작한 lot의 납기 날짜"이므로,
    # DUE DATE - START DATE가 그 유형의 lot에 허용된 시간(투입부터 route 전체 완료까지)입니다.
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
    """값을 분 단위로 바꿉니다. 단위가 웨이퍼인 값은 웨이퍼 수 그대로 둡니다 (카운터 PM)."""
    units = units.astype(str).str.lower().str.strip()
    per_wafer = units.str.startswith("wafer")
    bad = set(units[~per_wafer]) - _TO_MINUTES.keys()
    if bad:
        raise ValueError(f"{where}: unknown time units {sorted(bad)}")
    v = pd.to_numeric(values)
    return v.where(per_wafer, v * units.map(_TO_MINUTES))


def _downtime_sheet(df: pd.DataFrame, sc: dict, areas: dict[str, list[str]], where: str) -> pd.DataFrame:
    """PM 또는 고장 시트 하나 -> DOWNTIME_COLUMNS 행들 (tool group마다 한 행).
    area(공정 영역) 전체에 걸린 이벤트는 그 area의 모든 tool group에 복사합니다."""
    _require(df, [v for k, v in sc.items() if k.endswith("_column")], where)
    df = df.dropna(subset=[sc["name_column"]])
    rows = []
    every_unit = df[sc["every_unit_column"]].astype(str).str.lower().str.strip()
    first_unit = df[sc["first_unit_column"]].astype(str).str.lower().str.strip()
    per_wafer = every_unit.str.startswith("wafer")
    if (per_wafer != first_unit.str.startswith("wafer")).any():
        raise ValueError(f"{where}: an event counts wafers for one interval but time for the other")
    kind = df[sc["type_column"]].astype(str).str.lower()  # 원본의 이벤트 유형 (counter 기반인지 확인용)
    time_kind = sc.get("time_kind", "calendar")  # 시간 기준 이벤트의 종류: PM 시트는 calendar, 고장 시트는 failure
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
        # 이벤트가 걸린 대상: tool group 하나 또는 area 전체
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
    """tool group별 PM·고장 이벤트 (``Downtime`` 참고). 설정에 [downtime] 절이 없으면 None.
    ``every``/``first``는 분 단위, 카운터 PM이면 웨이퍼 수. 수리 시간은 분."""
    dc = cfg.get("downtime")
    if not dc:
        return None
    raw_dir = Path(raw_dir)
    files = sorted(raw_dir.glob(dc["file"]))
    if not files:
        raise FileNotFoundError(f"no downtime file matches {dc['file']!r} under {raw_dir}")
    tc = cfg["toolgroups"]
    tg_df = next(iter(_read(files[0], tc.get("sheet") or None).values()))
    # area -> 그 area의 tool group 목록 (area 단위 이벤트를 펼치는 데 사용)
    areas: dict[str, list[str]] = {}
    if dc.get("area_column"):
        _require(tg_df, [dc["area_column"]], files[0].name)
        for g, a in zip(tg_df[tc["toolgroup_column"]].astype(str).str.strip(), tg_df[dc["area_column"]].astype(str).str.strip()):
            areas.setdefault(a, []).append(g)
    frames = []
    for part, time_kind in (("pm", "calendar"), ("breakdown", "failure")):  # PM 시트, 고장 시트
        sc = dc.get(part)
        if not sc:
            continue
        df = next(iter(_read(files[0], sc["sheet"]).values()))
        frames.append(_downtime_sheet(df, {**sc, "time_kind": time_kind}, areas, f"{files[0].name}:{sc['sheet']}"))
    return pd.concat(frames, ignore_index=True) if frames else None


def load_downtime(proc_dir: str | Path) -> pd.DataFrame | None:
    """변환해 둔 downtime.csv를 읽습니다 (없으면 None)."""
    path = Path(proc_dir) / "downtime.csv"
    return pd.read_csv(path, dtype={"name": str, "toolgroup": str}) if path.exists() else None


def save_processed(
    routes: pd.DataFrame,
    toolgroups: pd.DataFrame,
    out_dir: str | Path,
    releases: pd.DataFrame | None = None,
    downtime: pd.DataFrame | None = None,
) -> None:
    """정리된 표들을 out_dir에 CSV로 저장합니다."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    routes.to_csv(out_dir / "routes.csv", index=False)
    toolgroups.to_csv(out_dir / "toolgroups.csv", index=False)
    if releases is not None:
        releases.to_csv(out_dir / "releases.csv", index=False)
    if downtime is not None:
        downtime.to_csv(out_dir / "downtime.csv", index=False)


def load_releases(proc_dir: str | Path) -> pd.DataFrame | None:
    """변환해 둔 releases.csv를 읽습니다 (없으면 None)."""
    path = Path(proc_dir) / "releases.csv"
    if not path.exists():
        return None
    rel = pd.read_csv(path, dtype={"product": str, "lot_type": str})
    if "due_allowance_min" not in rel.columns:  # 납기를 지원하기 전에 변환한 파일
        rel["due_allowance_min"] = float("nan")
    return rel


def _release_row(releases: pd.DataFrame, product: str, lot_type: str) -> pd.Series:
    """제품 ``product``의 lot 유형 ``lot_type`` 투입 계획 행 (정확히 하나여야 함)."""
    rows = releases[(releases["product"] == product) & releases["lot_type"].str.contains(lot_type, regex=False)]
    if len(rows) != 1:
        raise KeyError(f"need exactly one {lot_type!r} release row for {product!r}, found {len(rows)}")
    return rows.iloc[0]


def release_times(releases: pd.DataFrame, product: str, count: int, lot_type: str = "Regular") -> list[float]:
    """제품 ``product``의 lot ``count``개 각각의 투입 시각.
    lot 유형에 ``lot_type``이 들어간 행을 쓰고, k번째 lot은
    첫 투입 + (k // 한 번에 투입하는 lot 수) * 투입 간격 에 들어갑니다."""
    r = _release_row(releases, product, lot_type)
    return [float(r.start_offset_min + (k // int(r.lots_per_release)) * r.interval_min) for k in range(count)]


@dataclass(frozen=True)
class LotPlan:
    """투입할 lot 하나의 계획."""
    product: str
    lot_type: str
    priority: int
    release: float
    due_allowance: float | None  # 투입부터 납기까지 허용 시간(분), route 전체 기준


def plan_by_count(
    lots: dict[str, int], releases: pd.DataFrame | None, lot_type: str = "Regular"
) -> list[LotPlan]:
    """제품마다 ``lots[product]``개, 모두 한 lot 유형으로, 그 투입 계획대로 투입
    (``releases``가 없으면 모두 시각 0에 투입)."""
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
    """투입 계획에서 [0, horizon_min) 동안 투입되는 모든 유형의 모든 lot.
    즉 그 기간의 투입 목표(주당 웨이퍼 투입량)입니다.
    투입 시각, 우선순위(높은 것 먼저) 순으로 정렬."""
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
    """변환해 둔 routes.csv, toolgroups.csv를 읽습니다."""
    proc_dir = Path(proc_dir)
    routes = pd.read_csv(proc_dir / "routes.csv", dtype={"step_id": str, "toolgroup": str, "product": str})
    # 배치·샘플링·cascading을 지원하기 전에 변환한 파일이면 기본값으로 열을 채움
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
    """각 lot이 자기 제품 route의 ``first_step .. first_step + n_steps - 1`` step을
    처리하는 FJSP 인스턴스를 만듭니다.

    어떤 lot을 넣을지: ``lots[product]``개씩 한 ``lot_type``으로(``plan_by_count``),
    또는 ``horizon_min``을 주면 그 시각 전에 투입되는 모든 유형의 모든 lot
    (``plan_by_horizon``, ``releases`` 필요). ``products``로 제품을 제한할 수 있습니다.

    납기: lot 납기 = 투입 시각 + (그 유형의 납기 여유 x 구간 비율).
    SMT2020의 납기 여유는 route 전체 기준이므로, 잘라 낸 구간이 route 전체에서
    차지하는 비율(샘플링을 반영한 기대 처리시간의 비)만큼 줄입니다.

    Cascading step(``cascade_*`` 열)은 더 짧은 lot 시간과 설비 점유시간을 씁니다.
    ``cascading=False``면 보통 처리시간을 씁니다.

    ``downtime``(``load_downtime``의 결과)을 주면 lot이 쓰는 tool group의 PM·고장을
    넣고, ``dispatch``가 ``downtime_seed``로 시뮬레이션합니다. 카운터 PM은 lot 하나를
    ``wafers_per_lot``장으로 셉니다.

    ``batching=False``면 배치 step이 배치 시간 전체가 걸리는 단일 lot step이 됩니다
    (예전 동작, 비교용).

    샘플링 step(``sample_pct`` < 100, 대부분 계측)은 lot마다 그 확률로 거칩니다.
    lot·step마다 ``random.Random(sampling_seed)``에서 한 번 뽑으므로 같은 seed면
    같은 인스턴스가 나옵니다. 건너뛴 step은 lot route에서 빠집니다.
    ``sampling_seed=None``이면 모든 lot이 모든 step을 거칩니다 (예전 동작).
    ``n_steps``는 샘플링 전 step 수라서, 같은 제품 lot이라도 공정 수가 다를 수 있습니다.

    ``releases``(``load_releases``의 결과)를 주면 제품의 k번째 lot은 그 제품
    ``lot_type`` 투입 계획대로 들어갑니다(``release_times`` 참고).
    없으면 모든 lot을 시각 0에 투입합니다."""
    # 1. 투입할 lot 목록
    if horizon_min is not None:
        if releases is None:
            raise ValueError("horizon_min needs the release plan (releases)")
        plan = plan_by_horizon(releases, horizon_min, products)
    elif lots is not None:
        plan = plan_by_count(lots, releases, lot_type)
    else:
        raise ValueError("give lots or horizon_min")

    # 2. 제품별 route 구간과 납기 축소 비율
    rng = random.Random(sampling_seed) if sampling_seed is not None else None  # 샘플링용 난수
    n_machines = dict(zip(toolgroups["toolgroup"], toolgroups["n_machines"]))
    end = None if n_steps is None else first_step + n_steps  # 구간 끝 (None = route 끝까지)
    routes = routes.copy()
    for col in ("cascade_proc_min", "cascade_occupy_min"):
        if col not in routes.columns:
            routes[col] = float("nan")
    cascade = routes["cascade_proc_min"].notna() & cascading
    routes["lot_time"] = routes["proc_time_min"].where(~cascade, routes["cascade_proc_min"])  # lot 처리시간
    routes["occupy"] = routes["cascade_occupy_min"].where(cascade)  # 설비 점유시간 (cascading만, 나머지 NaN)
    windows: dict[str, list] = {}
    due_scale: dict[str, float] = {}
    for product in dict.fromkeys(p.product for p in plan):
        route = routes[routes["product"] == product].sort_values("step_order")
        if route.empty:
            raise KeyError(f"product {product!r} not in routes; have {sorted(routes['product'].unique())}")
        window = route.iloc[first_step:end]
        windows[product] = list(window.itertuples(index=False))
        # 샘플링 확률을 반영한 기대 처리시간 합. 구간 / route 전체 = 납기 축소 비율
        expected = lambda r: (r["lot_time"] * r["sample_pct"] / 100).sum()  # noqa: E731
        due_scale[product] = expected(window) / expected(route)

    # 3. lot마다 샘플링을 거쳐 공정 목록을 만들고 Job으로
    jobs: list[Job] = []
    for lot in plan:
        jid = len(jobs)
        steps = []
        for row in windows[lot.product]:
            # 샘플링 여부와 관계없이 모든 step에서 난수를 뽑아, 한 lot의 난수가
            # 어떤 step이 샘플링 step인지에 따라 달라지지 않게 함
            u = rng.random() * 100 if rng else None
            if u is None or float(row.sample_pct) >= 100 or u < float(row.sample_pct):  # 이 step을 거침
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

    # 4. 실제로 쓰는 tool group의 설비 이름을 만들고 ("group#번호"), 이름과 메타데이터를 붙임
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
    # 쓰는 tool group의 PM·고장만 남김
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
