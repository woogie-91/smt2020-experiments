# SMT2020 반도체 팹 스케줄링 실험

공개 반도체 팹 테스트베드 **SMT2020**으로 makespan 최소화 스케줄링 방법을 단계별로 비교하는 개인 실험 저장소입니다.
규칙기반 디스패칭에서 시작해 MILP(HiGHS, OR-Tools)로 최적해를 구하고, 그 해를 교사 데이터로 쓰는 강화학습 활용 방법(모방학습 + PPO Top-K 설비 추림, 규칙 선택 RL, GNN 정책, RL이 고르는 구간을 CP-SAT이 다시 푸는 이웃 탐색)까지 차례로 쌓아 갑니다.

## 문제 정의

- **문제:** Flexible Job Shop (FJSP). 각 lot은 제품 route의 공정을 순서대로 거치고, 각 공정은 해당 tool group 안의 설비 중 하나에서 처리됩니다.
- **목적함수:** makespan (모든 lot의 마지막 공정 종료 시각) 최소화. SMT2020 인스턴스처럼 lot에 납기가 있으면 (1) 납기 내 완료 lot 수 최대, (2) makespan 최소 순으로 봅니다.
- **현재 단순화:** 반송시간과 셋업은 제외. 배치 공정, 투입 계획, 납기와 우선순위, cascading 설비, 샘플링, PM·고장은 실험 01의 SMT2020 이벤트 시뮬레이션에만 들어 있고, 최적해 솔버(MILP, CP-SAT)는 이런 인스턴스를 받으면 멈춥니다. toy fab에서는 실험 01\~02는 같은 tool group 안의 설비가 동일 처리시간이고, 실험 03부터는 설비별 처리속도(0.7\~1.4배)를 더해 설비 선택이 결과에 영향을 주도록 했습니다.
- **규모 조절:** SMT2020 route는 수백 공정이라 MILP로 바로 풀 수 없어서, route의 일부 구간(step window)과 lot 수로 인스턴스 크기를 조절합니다.

## 실험 목록

| # | 실험 | 상태 | 내용 |
|---|---|---|---|
| 01 | [디스패칭 규칙](experiments/01_dispatching_rules) | 동작함 (toy fab, SMT2020) | 단일 규칙 7개, 합성 규칙 5개, 가중치를 따로 찾은 가중합 규칙 1개 비교 |
| 02 | [최적해 솔버](experiments/02_exact_solvers) | 동작함 (toy fab) | 같은 MILP를 HiGHS와 OR-Tools(SCIP)로, 그리고 OR-Tools CP-SAT으로 풀어 규칙과의 격차와 풀이 속도 비교 |
| 03 | [모방학습 + PPO Top-K](experiments/03_ppo_topk) | 동작함 (속도 다른 toy fab) | 최선해로 설비 선택 모방학습 → PPO 미세조정 → 설비 Top-K만 남긴 축소 MILP를 HiGHS로 풀이 |
| 04 | [규칙 선택 RL](experiments/04_rule_selection_rl) | 동작함 (속도 다른 toy fab) | 결정 시점마다 PPO 정책이 디스패칭 규칙 10개 중 하나를 고름 |
| 05 | [GNN 디스패칭](experiments/05_gnn_dispatching) | 동작함 (속도 다른 toy fab) | operation 그래프 위 GNN이 (lot, 설비)를 직접 고름. 모방학습 + PPO |
| 06 | [RL + CP-SAT 이웃 탐색](experiments/06_rl_lns) | 동작함 (속도 다른 toy fab) | PPO 정책이 고른 시간 구간만 CP-SAT으로 다시 푸는 LNS |

## 결과 요약

### 실험 01: 디스패칭 규칙

toy fab 12개 인스턴스(48\~1,500 operation), 제품 2종과 5종 두 가지 혼합으로 실험했습니다.
상세: [제품 2종](results/01_dispatching_rules/results_toyfab_p2.md), [제품 5종](results/01_dispatching_rules/results_toyfab_p5.md)

| 규칙 | 종류 | 하한 대비 평균 격차, 제품 2종 (%) | 제품 5종 (%) |
|---|---|---|---|
| FIFO | 단일 | **19.7** | 13.5 |
| MOR | 단일 | 21.7 | **9.9** |
| MWKR | 단일 | 21.6 | 10.8 |
| PT/TWKR | 합성 | 21.3 | 10.0 |
| MWKR-PT | 합성 | 21.6 | 10.6 |
| PT+WINQ | 합성 | 20.8 | 17.9 |
| 2PT+WINQ+NPT | 합성 | 21.1 | 20.5 |
| WEIGHTED (가중치 학습) | 합성 | 22.5 | 10.8 |
| SPT | 단일 | 27.1 | 22.8 |
| LWKR | 단일 | 29.8 | 26.0 |

- 합성 규칙이 단일 규칙보다 확실히 낫지는 않았습니다. 인스턴스마다 가장 좋은 합성 규칙과 가장 좋은 단일 규칙을 비교하면 makespan 차이는 평균 ±0.1% 이내입니다.
- 제품이 다양할수록(5종) 남은 작업량을 보는 규칙(MOR, PT/TWKR, MWKR)이 FIFO보다 약 2\~3% 짧았고, PT/TWKR이 12개 중 10개에서 최선(동률 포함)이었습니다.
- 다음 대기열 혼잡도(WINQ)를 보는 규칙은 makespan에는 도움이 되지 않았습니다. 이 규칙들은 원래 흐름시간·납기 지표용으로 제안된 것이라, 목적함수가 다르면 성능이 달라질 수 있습니다.
- 가중합 규칙은 학습 인스턴스(seed 100\~104)에서 찾은 가중치가 결국 SPT+MWKR이나 MWKR과 같아져, 시험 인스턴스에서는 새로 얻는 것이 없었습니다.

여기서 하한은 단순 하한(최장 lot 작업량, tool group 부하/설비 수)이라 실제 최적 격차보다 크게 나옵니다.

### 실험 02: 최적해 솔버

toy fab 작은 세 크기(48, 120, 400 operation) × seed 3개 × 제품 2종/5종 = 18개 인스턴스, 솔버마다 스레드 1개와 30초 제한.
상세: [제품 2종](results/02_exact_solvers/results_toyfab_p2.md), [제품 5종](results/02_exact_solvers/results_toyfab_p5.md)

| operation 수 | 솔버 | 최적 증명 | 평균 풀이 시간 (초) | 최선 규칙 대비 makespan 단축 (%) |
|---|---|---|---|---|
| 48 | HiGHS | 6/6 | 0.6 | 0.3 |
| 48 | OR-Tools SCIP | 6/6 | 0.2 | 0.3 |
| 48 | OR-Tools CP-SAT | 6/6 | 0.01 | 0.3 |
| 120 | HiGHS | 0/6 | 30 (제한) | 0.7 |
| 120 | OR-Tools SCIP | 0/6 | 30 (제한) | 0.0 |
| 120 | OR-Tools CP-SAT | **5/6** | 11.6 | **2.1** |
| 400 | HiGHS | 0/6 | 30 (제한) | 0.0 |
| 400 | OR-Tools SCIP | 0/6 | 30 (제한) | 0.0 |
| 400 | OR-Tools CP-SAT | 2/6 | 24.3 | 0.0 |

- 48 operation에서는 세 솔버 모두 최적을 증명했고, CP-SAT이 가장 빨랐습니다.
- 120 operation부터 big-M MILP는 HiGHS와 SCIP 모두 30초 안에 하한을 거의 올리지 못했습니다 (격차 15\~22%). 같은 문제를 CP-SAT은 6개 중 5개 최적 증명했습니다.
- 400 operation에서는 어느 솔버도 최선 규칙보다 짧은 해를 찾지 못했습니다. CP-SAT이 최적을 증명한 2개는 최선 규칙이 이미 최적이었던 경우입니다.
- 가장 좋은 규칙은 최선해보다 평균 1\~3.5% 길었습니다 (제품 5종: MOR 1.0%, PT/TWKR 1.1%, FIFO 4.7% / 제품 2종: MWKR 3.5%, FIFO 3.5%). 400 operation의 최선해는 최적이 증명되지 않은 것도 있어 실제 격차는 이보다 클 수 있습니다.
- 큰 인스턴스에서 MILP가 막히는 것이 실험 03(설비 Top-K로 모델 축소)의 동기입니다.


### 실험 03\~06의 공통 벤치마크

같은 toy fab(제품 2종)에 설비별 처리속도만 더했습니다. 학습은 seed 100\~139(48·120 operation, 80개), 모델 선택은 seed 200\~207, 테스트는 실험 01\~02와 같은 seed 0\~2(48·120·400 operation, 9개)입니다.
교사 데이터와 기준값은 CP-SAT으로 만들었고, 테스트 9개 중 7개는 최적이 증명됐습니다. 아래 격차는 모두 **테스트 인스턴스의 최선해 대비 makespan 차이(%)**이고, 학습은 전부 CPU 1스레드에서 몇 분 안에 끝납니다.
테스트가 9개뿐이라, 학습한 디스패칭 정책(03\~05)은 따로 70개 인스턴스(seed 300\~329 등)로도 확인했습니다: [held-out 결과](results/heldout/results_heldout.md)

### 실험 03: 모방학습 + PPO Top-K

상세: [결과](results/03_ppo_topk/results_test.md)

| 방법 | 48 | 120 | 400 | 평균 |
|---|---|---|---|---|
| 규칙 MWKR-PT + 가장 빨리 끝나는 설비 | 4.9 | 6.6 | 6.5 | 6.0 |
| 모방학습 정책 (설비 선택) | 4.9 | 8.1 | 6.3 | 6.4 |
| 20개 규칙 중 최선 | 2.4 | 3.8 | 1.2 | 2.4 |
| HiGHS 전체 MILP (규칙 최선해에서 시작) | 0.0 | 3.8 | 1.2 | 1.65 |
| HiGHS Top-2 축소 MILP (정책 스케줄에서 시작) | 0.0 | 3.4 | 6.5 | 3.3 |
| HiGHS Top-2 축소 MILP (같은 시작해) | 0.0 | 3.4 | 1.2 | **1.52** |
| HiGHS Top-1 축소 MILP (같은 시작해) | 1.7 | 3.4 | 1.2 | 2.1 |
| CP-SAT 전체 | 0.0 | 0.0 | 0.0 | **0.0** |

- 교사 스케줄의 설비가 정책의 상위 1개 안에 있는 비율은 54%, 상위 2개 87%, 상위 3개 97%였습니다. 같은 성능의 설비가 여럿이라 정답 라벨 자체가 흔들립니다.
- 설비 선택만 배운 정책은 "가장 빨리 끝나는 설비" 규칙보다 낫지 않았습니다. PPO 미세조정은 검증 세트에서 모방학습 정책을 넘지 못해 모방학습 가중치가 그대로 남았고, 처음부터 PPO로 학습한 정책은 사실상 "가장 빨리 끝나는 설비" 규칙과 같아졌습니다.
- 축소 MILP는 정책 자신의 스케줄에서 시작하면 출발점이 나빠 전체 MILP보다 못했습니다. 전체 MILP와 같은 시작해를 주면 Top-2가 근소하게 나았고(1.52% vs 1.65%), Top-1은 120 operation 한 인스턴스에서 축소 모델의 최적을 2\~8초에 증명하며 전체 MILP보다 짧은 해를 찾았습니다.
- 변수 수는 Top-1이 약 절반, Top-2는 7% 정도만 줄었습니다. tool group 대부분이 설비 2\~3대라 K=2면 거의 줄지 않습니다.
- 다만 같은 30초에서 CP-SAT 전체 모델이 모든 테스트 인스턴스의 최선해를 찾았습니다. 이 규모에서는 MILP 축소보다 CP-SAT으로 바꾸는 효과가 훨씬 큽니다.

### 실험 04: 규칙 선택 RL

상세: [결과](results/04_rule_selection_rl/results_test.md)

| 방법 | 테스트 9개 평균 격차 (%) | held-out 70개, 20개 규칙 최선 대비 (%) |
|---|---|---|
| RL 규칙 선택 | **4.4** | **1.8** |
| 고정 규칙 중 평균이 가장 좋은 것 (테스트 FIFO, held-out MWKR) | 5.5 | 3.6 |
| 결정마다 무작위 규칙 | 6.0 | |
| 인스턴스마다 사후에 고른 최선 고정 규칙 | 2.8 | |

- 정책은 어떤 고정 규칙 하나보다도 평균적으로 나았고, held-out 70개 중 60%에서 같은 생성기의 고정 규칙 10개 중 최선 이상이었습니다.
- 인스턴스마다 사후에 최선 규칙을 고르는 것보다는 아직 못합니다. 학습에 없던 400 operation에서는 격차가 커졌습니다(held-out 4.2%).
- 주로 MWKR, MWKR-PT, 2PT+WINQ+NPT를 섞어 씁니다.

### 실험 05: GNN 디스패칭 정책

상세: [결과](results/05_gnn_dispatching/results_test.md)

| 방법 | 테스트 9개 평균 격차 (%) | held-out 70개, 20개 규칙 최선 대비 (%) |
|---|---|---|
| GNN 모방학습 | **5.6** | 3.4 |
| GNN 모방학습 + PPO | 7.0 | **3.0** |
| 규칙 MWKR-PT + 가장 빨리 끝나는 설비 | 6.0 | 3.6 |

- 규칙 없이 lot과 설비를 함께 고르는 GNN이 단일 규칙과 비슷하거나 조금 나은 수준까지 왔습니다.
- PPO는 held-out 70개에서는 모방학습보다 나았지만(3.4% → 3.0%) 테스트 9개에서는 나빴습니다. 테스트가 작아 한두 인스턴스에 결과가 좌우되므로 held-out 쪽이 더 믿을 만합니다.
- 400 operation(학습에 없던 크기)에서는 고정 규칙보다 못해, 큰 팹으로의 일반화는 아직 약합니다.

### 실험 06: RL이 고르는 구간을 CP-SAT으로 다시 푸는 이웃 탐색

상세: [결과](results/06_rl_lns/results_test.md)

| 방법 (모두 같은 시작해, 30단계, 같은 작업량) | 48 | 120 | 400 | 평균 |
|---|---|---|---|---|
| 시작해: 20개 규칙 중 최선 | 2.35 | 3.81 | 1.15 | 2.44 |
| 구간을 차례대로 (sweep) | 0.0 | 0.12 | -0.29 | **-0.06** |
| 무작위 구간 (seed 5개 평균) | 0.05 | 0.52 | -0.28 | 0.10 |
| RL 정책, 확률적으로 고름 (seed 5개 평균) | 0.0 | 0.40 | -0.28 | 0.04 |
| RL 정책, 가장 높은 점수만 고름 | 1.69 | 2.16 | 0.01 | 1.29 |
| CP-SAT 전체 30초 | 0.0 | 0.0 | 0.0 | 0.0 |

- 이웃 탐색 자체는 효과가 컸습니다. 규칙 해에서 출발해 15초 남짓에 최선해 근처까지 왔고, 400 operation 한 인스턴스에서는 CP-SAT 전체 모델을 120초 돌린 기존 최선해(3930.1)보다 0.9% 짧은 해(3895\~3900)를 찾았습니다. 큰 문제일수록 전체를 한 번에 푸는 것보다 나눠 푸는 쪽이 유리하다는 신호입니다.
- 하지만 구간을 고르는 RL 정책은 단순히 차례대로 도는 것보다 낫지 않았습니다. PPO 30회 동안 검증 점수가 거의 움직이지 않았고(0.9973 → 0.9956, sweep 0.9798), 확률적으로 고르면 무작위와 비슷, 가장 높은 점수만 고르면 같은 구간을 반복해 고르다 멈췄습니다.
- 이유로는 보상이 에피소드 끝에 한 번뿐이고 개선이 몇 단계에만 몰려 있어 신호가 약한 점, 그리고 후보 구간 8개를 고르게 도는 것 자체가 이미 강한 기준선인 점을 봅니다. 단계별 개선량 보상, 이미 고른 구간 제외 같은 변경이 다음 후보입니다.

SMT2020 실데이터로 돌린 디스패칭 규칙 결과(배치, 납기, cascading, PM·고장 포함)는 [실험 01 설명](experiments/01_dispatching_rules)과 그 폴더의 `results_smt2020_*.md`에 있습니다.

## 저장소 구조

```
configs/smt2020.toml        원본 SMT2020 파일의 컬럼 매핑 (한 번만 맞추면 됨)
data/                       원본 데이터는 커밋하지 않음 (data/README.md 참고)
docs/formulations.md        MILP, CP-SAT, 하한, LNS, 학습 손실의 수식과 설명
scripts/convert_smt2020.py  원본 → 정규화 CSV (routes.csv, toolgroups.csv)
src/fabsched/
  instance.py               FJSP 인스턴스 모델, makespan 하한
  schedule.py               스케줄 표현과 실행 가능성 검사
  smt2020.py                SMT2020 로더, step window로 인스턴스 생성
  toyfab.py                 데이터 없이 돌려 보는 작은 합성 팹
  dispatch.py               단일·합성·가중합 디스패칭 규칙 시뮬레이션
  milp.py                   MILP 정식화(설비 속도, Top-K 후보 지원), HiGHS·OR-Tools(SCIP) 풀이
  cpsat.py                  OR-Tools CP-SAT 스케줄링 모델
  sim.py                    한 번에 하나씩 결정하는 스케줄 생성기 (실험 03~05 공통)
  bench.py                  실험 03~06 공통 벤치마크 (학습/검증/테스트 분리)
  learn/                    정책망, 모방학습, PPO (PyTorch)
  report.py                 결과 표 작성
experiments/                실험별 폴더 (실행 스크립트 + 설명)
  heldout_eval.py           학습한 디스패칭 정책을 70개 인스턴스로 추가 확인
results/                    실험별 결과 표, 교사 스케줄, 학습한 정책 가중치
tests/                      pytest
```

모든 방법은 같은 `Instance`를 입력받아 같은 `Schedule`을 내고, `Schedule.validate()`로 실행 가능성을 검사한 뒤에만 결과에 들어갑니다.

MILP와 CP-SAT 정식화를 비롯한 수식은 [docs/formulations.md](docs/formulations.md)에 변수 정의, 제약별 의미와 함께 정리했습니다. 코드에도 같은 번호((M1), (C1) 등)로 한글 주석을 달아 수식과 코드 줄을 맞춰 볼 수 있습니다.

## 실행

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[milp,rl,dev]"
pytest
python experiments/01_dispatching_rules/tune.py --products 2   # 가중합 규칙 가중치 찾기
python experiments/01_dispatching_rules/run.py --source toyfab --products 2
python experiments/02_exact_solvers/run.py --products 2 --time-limit 30
python experiments/03_ppo_topk/make_bench.py --workers 4      # 실험 03~06 공통 교사 데이터와 기준값
python experiments/03_ppo_topk/run.py
python experiments/04_rule_selection_rl/run.py
python experiments/05_gnn_dispatching/run.py
python experiments/06_rl_lns/run.py
python experiments/heldout_eval.py
```

SMT2020 데이터로 돌리려면 [data/README.md](data/README.md)대로 내려받아 변환한 뒤:

```bash
python experiments/01_dispatching_rules/run.py --source smt2020 \
    --processed data/processed/hvlm --lots "<제품명>=5,<제품명>=5" --n-steps 20 40 80
```

## 데이터 출처

D. Kopp, M. Hassoun, A. Kalir, L. Mönch, "SMT2020—A Semiconductor Manufacturing Testbed," *IEEE Transactions on Semiconductor Manufacturing*, 2020. doi:10.1109/TSM.2020.3001933

데이터 파일은 이 저장소에 포함하지 않습니다. 원 배포처에서 직접 내려받아 주세요.

## 라이선스

MIT. [LICENSE](LICENSE) 참고.
