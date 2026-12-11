"""받아 둔 SMT2020 원본 파일을 정리된 CSV로 바꿉니다.

사용법:
    python scripts/convert_smt2020.py data/raw/hvlm data/processed/hvlm \
        --config configs/smt2020.toml

만드는 것: 제품별 route, tool group별 설비 수, 투입 계획, PM·고장 이벤트 (각각 CSV).
원본과 변환된 데이터는 저장소에 올리지 않습니다 (data/README.md 참고).
"""

from __future__ import annotations

import argparse

from fabsched.smt2020 import convert_downtime, convert_raw, convert_releases, load_config, save_processed


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("raw_dir")  # 원본 파일 폴더
    ap.add_argument("out_dir")  # 변환 결과를 쓸 폴더
    ap.add_argument("--config", default="configs/smt2020.toml")  # 원본 파일 이름과 열 이름 설정
    args = ap.parse_args()

    cfg = load_config(args.config)
    routes, toolgroups = convert_raw(args.raw_dir, cfg)  # route와 설비 (필수)
    releases = convert_releases(args.raw_dir, cfg)  # 투입 계획 (파일이 없으면 None)
    downtime = convert_downtime(args.raw_dir, cfg)  # PM·고장 (파일이 없으면 None)
    save_processed(routes, toolgroups, args.out_dir, releases, downtime)
    # 변환 결과를 눈으로 확인할 수 있게 요약 출력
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
