# 01. 디스패칭 규칙: 단일 규칙과 합성 규칙

설비가 비고 대기 lot이 있으면 규칙이 다음 lot을 고르는 non-delay 이벤트 시뮬레이션입니다.
같은 tool group 안에서는 가장 오래 쉰 설비에 배정하므로, 규칙은 "어느 lot을 먼저"만 결정합니다.

## 단일 규칙

| 규칙 | 우선순위 |
|---|---|
| FIFO | tool group 대기열에 먼저 도착한 lot |
| SPT / LPT | 현재 공정 처리시간이 짧은 / 긴 lot |
| MWKR / LWKR | 남은 총 작업량이 많은 / 적은 lot |
| MOR | 남은 공정 수가 많은 lot |
| RANDOM | 무작위 (seed 5개 평균) |

## 합성 규칙

| 규칙 | 우선순위 (작을수록 먼저) | 의도 |
|---|---|---|
| PT/TWKR | 현재 처리시간 ÷ 남은 총 작업량 | SPT와 MWKR을 함께 |
| MWKR-PT | −(남은 작업량 − 현재 처리시간) | 현재 공정 이후 남은 일이 많은 lot |
| PT+WINQ | 현재 처리시간 + 다음 tool group 대기 작업량(설비당) | 혼잡한 곳으로 보내는 것을 피함 |
| 2PT+WINQ+NPT | 2×현재 처리시간 + WINQ + 다음 처리시간 | Holthaus & Rajendran (2000) |
| MWKR>SPT | MWKR, 동률이면 SPT | 사전식 결합 |
| WEIGHTED | w1·PT − w2·WKR + w3·WINQ + w4·NPT (평균값으로 정규화) | 가중치를 `tune.py`가 격자 탐색으로 찾음 |

WEIGHTED의 가중치는 결과 보고에 쓰는 인스턴스(seed 0\~2)가 아닌 학습용 인스턴스(seed 100\~104)에서 찾습니다.

## 실행

```bash
python experiments/01_dispatching_rules/tune.py --products 2
python experiments/01_dispatching_rules/run.py --source toyfab --products 2
python experiments/01_dispatching_rules/tune.py --products 5
python experiments/01_dispatching_rules/run.py --source toyfab --products 5
```

결과는 `results/01_dispatching_rules/`에 저장됩니다. 모든 스케줄은 저장 전에 `Schedule.validate()`를 통과합니다.

- `mean_vs_fifo_pct`: FIFO보다 makespan이 몇 % 짧은지 (양수가 좋음)
- `best_on_instances`: RANDOM을 뺀 규칙 중 makespan이 가장 짧았던 인스턴스 수 (동률이면 모두 셈)

## 배치 공정 (SMT2020)

SMT2020의 diffusion 공정은 배치 공정입니다. 규칙이 맨 앞 lot을 고르면, 같은 제품·같은 공정(SMT2020의 `BATCHCRITERION`)으로 대기 중인 lot을 규칙 우선순위대로 `batch_max`개까지 함께 넣습니다.
배치를 시작할지 기다릴지는 `--batch-policy`로 정합니다.

- 공통: `batch_min`보다 작은 배치는 같은 공정에 올 lot이 남아 있는 동안 시작하지 않습니다. 인스턴스의 lot 수가 유한하므로, 남은 lot이 모두 와도 min이 안 되는 공정별 마지막 배치만 예외로 시작합니다(결과의 `batches_below_min`).
- `rate`(기본): 대기 lot s개, 배치 시간 P일 때 지금 시작하면 분당 s/P lot을 처리합니다. 다음에 도착이 확정된 n번째 lot(시각 aₙ)까지 기다리면 (s+n)/(P + aₙ − t)입니다(설비가 노는 시간 포함). 기다리는 쪽이 더 높은 n이 있으면 기다리고, 없으면 시작합니다. 도착이 확정된 lot은 직전 공정을 진행 중인 lot과 투입 시각이 정해진 lot입니다(한 공정 앞까지만 봄).
- `min`: min 이상이면 바로 시작합니다.

결과에는 `batches`, `mean_batch_size`, `batches_below_min`이 함께 기록됩니다.

## 투입 시각, 투입 목표, 납기 (SMT2020)

기본적으로 Lotrelease 시트의 투입 계획대로 투입합니다. `--no-release`를 주면 모든 lot을 시각 0에 투입합니다(결과 파일 이름에 `_t0`).

- `--lots "Route_Product_3=50,..."`: 제품별 그 개수만큼 Regular lot만 만듭니다.
- `--horizon-days 3`: 3일 동안 투입되는 Regular·Hot·SuperHot lot을 모두 만듭니다(목표 투입량, 제품당 주 5,000 wafer).
- `--n-steps all`: route 전체를 씁니다.

lot에 납기가 있으면 목적을 **(1) 납기 내 완료 lot 수 최대, (2) makespan 최소** 순으로 보고, 결과 md 맨 위에 그 순서로 정렬한 표(`on_time_pct`, `hot_on_time_pct`, `mean_tardiness`, `mean_cycle_time`, `makespan`, `wins`)를 둡니다.

SMT2020 tool group 설정(Ranking 1 = Highest Lotpriority)에 맞춰 우선순위가 높은 lot을 먼저 보내고, 같은 우선순위 안에서 규칙을 적용합니다. `--no-priority`로 끌 수 있습니다.

납기 규칙: EDD(납기 이른 순), SLACK(납기 − 현재 − 남은 작업), CR(남은 시간 ÷ 남은 작업, 이미 늦은 lot이 먼저), EDD>MWKR.

## PM과 고장 (SMT2020)

`data/processed/<dataset>/downtime.csv`의 PM과 고장을 시뮬레이션합니다(기본값). 설비와 이벤트마다 난수열을 따로 두고 시드는 sampling 시드와 같게 둡니다. 그래서 같은 인스턴스에서는 규칙이 달라도 같은 난수를 씁니다. 결과에는 정지 횟수(`down_events`)와 0\~makespan 동안 설비 시간 중 정지 비율(`down_pct`)이 들어갑니다. `--no-downtime`을 주면 정지 없이 돌립니다(결과 파일 이름에 `_nodown`).

## Cascading 설비 (SMT2020)

cascading 설비는 앞 lot이 끝나기 전에 다음 lot(또는 wafer)을 받습니다. 설비 점유 시간과 lot 완료 시간을 따로 두며, 비교용으로 `--no-cascading`을 주면 처리 시간 전체를 점유합니다(결과 파일 이름에 `_nocascade`). cascading 없이는 목표 투입량에서 WE tool group들의 가동률이 100%를 넘습니다.

```bash
python experiments/01_dispatching_rules/run.py --source smt2020 --processed data/processed/hvlm \
    --lots "Route_Product_3=50,Route_Product_4=50" --n-steps 20 40 80 --tag lots50
# 비교용: 배치 공정도 lot 하나씩 처리 (결과 파일 이름에 _nobatch)
python experiments/01_dispatching_rules/run.py ... --no-batching --tag lots50
```

## 샘플링 (SMT2020)

샘플링 공정(주로 계측)은 lot마다 seed로 거칠지 정합니다. 기본은 seed 0, 1, 2로 공정 수마다 인스턴스 3개를 만듭니다(`--sampling-seeds`). 비교용으로 `--no-sampling`을 주면 모든 lot이 모든 공정을 거칩니다(결과 파일 이름에 `_nosample`). `--n-steps`는 샘플링 전 route 공정 수라서, 같은 제품이라도 lot마다 연산 수가 다를 수 있습니다.

배치는 이 실험의 이벤트 시뮬레이션(`dispatch`)에만 구현되어 있습니다. 실험 02\~06에서는 다음과 같습니다.

- MILP와 CP-SAT는 배치, 투입 시각, cascading, PM·고장이 있는 인스턴스를 받으면 `NotImplementedError`로 멈춥니다. 납기와 우선순위는 무시합니다.
- `SerialSim`은 투입 시각과 cascading은 지키지만, 배치는 lot 하나씩 처리하는 것으로 계산합니다. PM·고장이 있으면 멈춥니다.
- makespan 하한(lower bound)은 PM·고장을 빼고 계산하므로, 정지가 있으면 gap이 그만큼 커 보입니다.

## 한계

- toy fab은 모든 lot이 시각 0에 투입되고, 같은 제품의 lot은 route가 똑같아서 규칙끼리 동률이 많습니다.
- 하한이 단순해서 격차가 실제 최적 격차보다 크게 나옵니다. 실험 02(MILP)에서 최적해로 다시 비교합니다.
