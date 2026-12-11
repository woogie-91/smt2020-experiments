# 02. 정확해 풀이: HiGHS, OR-Tools (SCIP, CP-SAT)

디스패칭 규칙이 최적해에서 얼마나 떨어져 있는지 재고, 솔버끼리 풀이 속도를 비교합니다.

## 비교하는 풀이 방법

| 방법 | 모델 | 비고 |
|---|---|---|
| HiGHS | MILP (`src/fabsched/milp.py`) | 오픈소스 MIP 솔버, `highspy` |
| OR-Tools SCIP | 같은 MILP | OR-Tools `pywraplp`의 기본 MIP 백엔드 |
| OR-Tools CP-SAT | 제약 프로그래밍 (`src/fabsched/cpsat.py`) | optional interval + NoOverlap, 시간은 0.1분 단위 정수 |

HiGHS와 SCIP에는 완전히 같은 MILP를 넣습니다 (`build_model`이 한 번 만든 행렬을 두 솔버에 전달).

## MILP 정식화

- `x[o,m]`: 공정 o를 tool group 안의 설비 m에 배정
- `z[a,b]`: 두 공정이 같은 설비를 쓰는지, `y[a,b]`: 같은 설비일 때 순서
- 선후행: `s[다음] ≥ s[현재] + p`
- 같은 설비 충돌 방지: big-M 이접 제약 (M = 최선 규칙의 makespan)
- 대칭 제거: 같은 tool group 설비는 똑같아서, 정해진 순서의 k번째 공정은 설비 0..k만 사용
- 시작해: 실험 01 규칙 중 가장 좋은 스케줄 (WEIGHTED 제외)을 warm start/hint로 전달

변수, 제약 (M1)\~(M6), CP-SAT 제약 (C1)\~(C5)의 전체 수식과 설명은 [docs/formulations.md](../../docs/formulations.md)에 있습니다.

솔버 해는 설비 배정과 설비별 순서만 받아 시작 시각을 다시 계산합니다. 수치 오차를 없애고, makespan은 같거나 짧아집니다. 모든 스케줄은 `Schedule.validate()`를 통과해야 기록됩니다.

## 실행

```bash
pip install -e ".[milp,dev]"
python experiments/02_exact_solvers/run.py --products 2 --time-limit 30
python experiments/02_exact_solvers/run.py --products 5 --time-limit 30
```

- 인스턴스: 실험 01과 같은 toy fab 중 작은 세 크기 (48, 120, 400 operation) × seed 3개
- 공정하게 비교하려고 솔버마다 스레드 1개, 인스턴스당 30초 제한
- 인스턴스별 최선 스케줄은 `results/02_exact_solvers/solutions/`에 저장 (실험 03의 교사 데이터)
