# 03. 설비 선택 정책 (모방학습 + PPO)과 Top-K 축소 MILP

정책이 공정마다 유망한 설비 K개만 남기고, 줄어든 MILP를 HiGHS로 푸는 실험입니다.

## 왜 설비 속도를 다르게 했나

실험 01\~02의 toy fab은 한 tool group 안의 설비가 모두 같아서, 어느 설비를 고르든 결과가 같습니다(설비 이름만 바뀐 해). 그러면 "설비 Top-K"가 의미가 없습니다.
그래서 같은 route와 seed에 **설비별 처리속도 계수**(0.7\~1.4배)만 더한 버전을 만들었습니다(`make_toyfab(..., hetero=True)`). 03\~06 실험은 모두 이 벤치마크를 씁니다.

- 학습: seed 100\~139, 48·120 operation, 80개. CP-SAT(15초)으로 만든 스케줄이 교사 데이터입니다(65개 최적 증명).
- 검증(모델 선택용): seed 200\~207
- 테스트: seed 0\~2, 48·120·400 operation, 9개. 기준값은 실험 02와 같은 설정(HiGHS 전체 MILP, CP-SAT, 각 30초 1스레드)과 CP-SAT 120초 추가 실행의 최선해입니다(9개 중 7개 최적 증명).
- 만드는 스크립트: `make_bench.py`, 결과: `results/hetero_bench/`

## 방법

1. **스케줄 생성기** (`fabsched.sim.SerialSim`): 결정 한 번에 lot 하나와 설비 하나를 고르고, 그 공정은 lot과 설비가 모두 비는 가장 이른 시각에 시작합니다. 아직 바쁜 빠른 설비를 기다리는 선택도 가능합니다.
2. **lot 순서**는 고정 규칙(MWKR-PT, 학습 세트에서 가장 좋았던 규칙)이 정하고, **설비 선택**만 정책이 합니다.
3. **정책**: 설비마다 특징 10개(속도 계수, 시작 가능 시각, 가장 빠른 종료 대비 늦어지는 정도, 그룹 혼잡도 등)를 넣고 같은 MLP로 점수를 매겨 softmax로 고릅니다(`topk.py`).
4. **모방학습**: 교사 스케줄의 설비를 정답으로 놓고 학습한 뒤, 정책으로 한 번 더 돌려 교사 라벨을 붙이는 DAgger를 1회 했습니다.
5. **PPO**: makespan만 보상으로 씁니다. 같은 인스턴스를 16번 샘플링해 평균보다 짧으면 양의 advantage를 주는 그룹 기준선 방식입니다(가치망 없이 clipped objective 사용).
6. **Top-K 축소 MILP**: 정책 점수 상위 K개 설비만 변수로 남기고 HiGHS로 풉니다. 두 가지로 비교했습니다.
   - (a) 정책 자신의 스케줄에서 시작 (제안 방법 그대로)
   - (b) 전체 MILP와 같은 시작해(20개 규칙 중 최선)를 쓰기 위해 그 규칙의 설비를 후보에 추가

## 실행

```bash
pip install -e ".[milp,rl]"
python experiments/03_ppo_topk/make_bench.py --workers 4   # 약 15분
python experiments/03_ppo_topk/run.py                      # 학습 약 5분 + 테스트 풀이 약 10분
python experiments/03_ppo_topk/run.py --skip-train         # 저장된 정책으로 테스트만
```
