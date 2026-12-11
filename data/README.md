# 데이터

원본 SMT2020 파일은 이 저장소에 커밋하지 않습니다 (`.gitignore`에서 `data/raw/`, `data/processed/` 제외).

## 1. 내려받기

SMT2020은 FernUniversität in Hagen의 p2schedgen 사이트에서 Excel/ASCII 파일과 `Instructions.pdf`로 배포됩니다 (MIMAC 데이터셋과 비슷한 형식).

- Dataset 1: High-Volume/Low-Mix (HV/LM), 제품 2종
- Dataset 2: Low-Volume/High-Mix (LV/HM), 제품 10종, route당 242~583 공정

내려받은 파일을 예를 들어 `data/raw/hvlm/`, `data/raw/lvhm/`에 둡니다. 사용 조건은 배포처 안내를 따릅니다.

## 2. 컬럼 매핑 맞추기

`configs/smt2020.toml`의 파일 패턴과 컬럼 이름은 자리표시자입니다. 원본 파일을 열어 아래 항목에 해당하는 실제 시트·컬럼 이름으로 바꿔 주세요.

- route: 제품, 공정 번호, tool group, 처리시간 (lot 단위인지 wafer 단위인지)
- tool group: tool group 이름, 설비 수

## 3. 변환

```bash
python scripts/convert_smt2020.py data/raw/hvlm data/processed/hvlm --config configs/smt2020.toml
```

컬럼이 맞지 않으면 실제 파일에 있는 컬럼 목록을 보여 주며 멈춥니다.
결과물은 `routes.csv`(product, step_order, step_id, toolgroup, proc_time_min)와 `toolgroups.csv`(toolgroup, n_machines)입니다.
