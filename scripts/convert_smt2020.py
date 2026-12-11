"""Convert downloaded SMT2020 files to the normalized CSVs.

Usage:
    python scripts/convert_smt2020.py data/raw/hvlm data/processed/hvlm \
        --config configs/smt2020.toml
"""

from __future__ import annotations

import argparse

from fabsched.smt2020 import convert_downtime, convert_raw, convert_releases, load_config, save_processed


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("raw_dir")
    ap.add_argument("out_dir")
    ap.add_argument("--config", default="configs/smt2020.toml")
    args = ap.parse_args()

    cfg = load_config(args.config)
    routes, toolgroups = convert_raw(args.raw_dir, cfg)
    releases = convert_releases(args.raw_dir, cfg)
    downtime = convert_downtime(args.raw_dir, cfg)
    save_processed(routes, toolgroups, args.out_dir, releases, downtime)
    print(f"products: {routes['product'].nunique()}")
    print(routes.groupby("product").size().rename("steps").to_string())
    print(f"tool groups: {len(toolgroups)}, machines: {toolgroups['n_machines'].sum()}")
    if releases is not None:
        print("releases:")
        print(releases.to_string(index=False))
    if downtime is not None:
        print("downtime events per kind:", downtime.groupby("kind").size().to_dict())
    print(f"saved to {args.out_dir}")


if __name__ == "__main__":
    main()
