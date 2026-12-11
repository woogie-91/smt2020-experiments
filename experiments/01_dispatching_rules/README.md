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

WEIGHTED의 가중치는 결과 보고에 쓰는 인스턴스(seed 0~2)가 아닌 학습용 인스턴스(seed 100~104)에서 찾습니다.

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

## 한계

- toy fab은 모든 lot이 시각 0에 투입되고, 같은 제품의 lot은 route가 똑같아서 규칙끼리 동률이 많습니다.
- 하한이 단순해서 격차가 실제 최적 격차보다 크게 나옵니다. 실험 02(MILP)에서 최적해로 다시 비교합니다.
