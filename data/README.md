# 데이터

원본 SMT2020 파일은 이 저장소에 커밋하지 않습니다 (`.gitignore`에서 `data/raw/`, `data/processed/` 제외).

## 1. 내려받기

SMT2020은 FernUniversität in Hagen의 p2schedgen 사이트에서 Excel/ASCII 파일과 `Instructions.pdf`로 배포됩니다 (MIMAC 데이터셋과 비슷한 형식).

- Dataset 1: High-Volume/Low-Mix (HV/LM), 제품 2종
- Dataset 2: Low-Volume/High-Mix (LV/HM), 제품 10종, route당 242\~583 공정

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
결과물은 `routes.csv`(product, step_order, step_id, toolgroup, proc_time_min, batch_min, batch_max, sample_pct, cascade_proc_min, cascade_occupy_min)와 `toolgroups.csv`(toolgroup, n_machines)입니다.

`batch_min`/`batch_max`는 배치 공정(diffusion furnace)의 배치 크기를 lot 수로 나타냅니다. 원본의 `BATCH MINIMUM`/`BATCH MAXIMUM`(wafer 단위)을 lot당 wafer 수로 나눠 min은 올림, max는 내림합니다. 배치가 아닌 공정은 1/1입니다.

`sample_pct`는 그 공정을 거치는 lot의 비율(%)입니다(원본 `PROCESSING PROBABILITY in % (Sampling)`, 빈칸은 100). 주로 계측 공정이며 Dataset 1에서는 926개 공정 중 149개가 10\~59%입니다. 인스턴스를 만들 때 lot마다 seed로 거칠지 정하고(`build_instance(..., sampling_seed=0)`), 건너뛴 공정은 그 lot의 route에서 빠집니다.

`cascade_proc_min`/`cascade_occupy_min`은 cascading 설비(`CASCADING INTERVAL`, Dataset 1에서 926개 공정 중 379개)에서 lot이 끝나는 시간과 설비를 점유하는 시간입니다. wafer 단위 공정은 간격 c, lot당 wafer W, wafer당 시간 t일 때 점유 W·c, 완료 (W−1)·c + t입니다. lot 단위 공정은 점유 c, 완료 t입니다. `proc_time_min`은 cascading을 무시한 값 그대로 둡니다.

`releases.csv`(product, lot_type, priority, start_offset_min, interval_min, lots_per_release, due_allowance_min)는 Lotrelease 시트의 투입 계획입니다. product는 route 이름으로 맞춥니다. 일정 간격(constant)만 지원합니다.

- 투입: lot 종류별로 k번째 lot을 `start + (k // lots_per_release) × interval`에 투입합니다. Dataset 1은 Regular 51.69분, Hot 2,016분, SuperHot 27,397.61분마다 1 lot이고, 세 종류를 합치면 제품당 주 5,000 wafer(목표 투입량)입니다.
- 납기: `due_allowance_min = DUE DATE − START DATE`, 즉 투입부터 route 전체 완료까지 허용 시간입니다(raw 공정 시간의 약 2.1배(Regular), 1.35배(Hot·SuperHot)). route 일부만 쓰는 인스턴스는 구간의 기대 공정 시간 비율만큼 줄입니다.
- 인스턴스: `build_instance(..., lots={...})`는 제품별 개수만큼 Regular lot을 만들고, `horizon_min=`은 그 기간에 투입되는 모든 종류의 lot을 만듭니다.

`downtime.csv`(name, toolgroup, kind, every, first, repair_mean, repair_offset, repair_dist, every_dist, first_dist)는 PM 시트와 Breakdown 시트의 설비 정지 이벤트입니다. 설비마다 따로 진행합니다.

- PM, 시간 기준(`calendar`, Dataset 1에서 79건): `first`분에 처음, 이후 `every`분마다. 수리 시간은 uniform(mean ± offset).
- PM, 매수 기준(`wafers`, 213건): 설비가 `first`장을 처리하면 처음, 이후 `every`장마다. lot당 25장으로 셉니다.
- 고장(`failure`): area 단위로 정의된 11건을 그 area의 tool group 105개에 복사합니다. 고장 간격(수리 끝부터), 수리 시간, 첫 고장 모두 지수분포입니다.
- 정지 시각이 되었을 때 설비가 lot을 처리 중이면 그 lot이 끝난 뒤 정지합니다(선점 없음).
- 목표 투입량에서 설비 시간의 평균 12.5%가 정지이고, 가용 시간 대비 가동률은 Litho가 최대 94%입니다.

## 아직 반영하지 않은 원본 항목

리워크, 셋업, CQT, SuperHot lot의 설비 예약(Reservation), 반송 시간은 변환하지 않습니다.
