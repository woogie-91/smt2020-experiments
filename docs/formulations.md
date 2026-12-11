# 수식 정리: MILP, CP-SAT, Top-K 축소, LNS, 모방학습과 PPO

이 문서는 저장소에서 쓰는 최적화 모델과 학습 목적식을 한곳에 모은 것입니다.
코드 주석의 수식 번호 (M1), (C1), (P1) 등은 이 문서의 번호와 같습니다.

| 절 | 내용 | 코드 |
|---|---|---|
| 1 | 공통 기호 | `src/fabsched/instance.py` |
| 2 | MILP (HiGHS, OR-Tools SCIP) | `src/fabsched/milp.py` |
| 3 | CP-SAT | `src/fabsched/cpsat.py` |
| 4 | makespan 하한 | `instance.makespan_lower_bound` |
| 5 | 해를 스케줄로 되돌리기 | `milp.schedule_from_sequence` |
| 6 | Top-K 설비 축소 (실험 03) | `milp.allowed_machines` |
| 7 | CP-SAT 이웃 탐색 LNS (실험 06) | `experiments/06_rl_lns/lns.py` |
| 8 | 모방학습과 PPO (실험 03에서 06) | `src/fabsched/learn/ppo.py` |

---

## 1. 공통 기호

문제는 Flexible Job Shop (FJSP)입니다. lot 하나가 job 하나이고, job은 route의 공정(operation)을 정해진 순서대로 거칩니다. 각 공정은 자기 tool group 안의 설비 중 정확히 한 대에서 처리됩니다.

| 기호 | 뜻 |
|---|---|
| $J$ | lot(job) 집합 |
| $O_j = (o_{j,1}, \dots, o_{j,n_j})$ | lot $j$의 공정 목록. 이 순서대로 처리해야 함 |
| $O = \bigcup_j O_j$ | 모든 공정 |
| $g(o)$ | 공정 $o$가 쓰는 tool group |
| $M_g$ | tool group $g$의 설비 집합 |
| $A(o) \subseteq M_{g(o)}$ | 공정 $o$가 모델 안에서 쓸 수 있는 설비 (대칭 제거나 Top-K로 줄어들 수 있음, 2.4절과 6절) |
| $p_{o,m}$ | 공정 $o$를 설비 $m$에서 처리하는 시간. `inst.proc(op, m)` = 기본 처리시간 × 설비 속도 계수 |
| $C_{\max}$ | makespan. 모든 lot의 마지막 공정이 끝나는 시각 |

목적은 $C_{\max}$ 최소화입니다.

실험 01에서 06의 정확해 모델(MILP, CP-SAT)은 반송시간, 셋업, 배치, 투입 시각, cascading, PM·고장이 없는 "순수한" 인스턴스만 받습니다(`Instance.require_plain`). 이 기능들은 실험 01의 이벤트 시뮬레이션(`dispatch.py`)에만 있습니다.

---

## 2. MILP (`src/fabsched/milp.py`)

같은 모델을 한 번만 만들고(열 = 변수, 행 = 제약), 그대로 HiGHS와 OR-Tools(SCIP)에 넣습니다. 그래서 두 솔버 비교는 정식화 차이가 아니라 솔버 차이만 봅니다.

### 2.1 변수

| 변수 | 종류 | 뜻 | 코드 |
|---|---|---|---|
| $s_o \ge 0$ | 연속 | 공정 $o$의 시작 시각 | `md.s[(job, idx)]` |
| $x_{o,m} \in \{0,1\}$ | 이진 | 공정 $o$를 설비 $m \in A(o)$에 배정하면 1 | `md.x[(job, idx, m)]` |
| $y_{a,b} \in \{0,1\}$ | 이진 | 같은 설비를 쓸 때 $a$가 $b$보다 먼저면 1 | `md.pairs[(ka, kb)][0]` |
| $z_{a,b} \in \{0,1\}$ | 이진 | $a$와 $b$가 같은 설비에 배정되면 1 | `md.pairs[(ka, kb)][1]` |
| $C_{\max}$ | 연속 | makespan | `md.cmax` |

$y, z$는 같은 tool group에 속하고, 서로 다른 lot이며, 함께 쓸 수 있는 설비가 하나라도 있는 공정 쌍 $(a,b)$에만 만듭니다. 같은 lot 안의 두 공정은 route 순서(M3)로 이미 순서가 정해져 있으므로 쌍을 만들지 않습니다.

공정의 실제 처리시간은 고른 설비에 따라 달라지므로, 처리시간을 변수의 일차식으로 씁니다.

```math
P_o \;=\; \sum_{m \in A(o)} p_{o,m}\, x_{o,m}
```

$x_{o,m}$ 중 정확히 하나만 1이므로 $P_o$는 고른 설비의 처리시간과 같습니다. 코드의 `dur(op)`가 이 식의 계수 $-p_{o,m}$를 만듭니다.

### 2.2 목적함수와 제약

```math
\min \; C_{\max}
```

**(M1) 설비 배정**: 공정마다 설비를 정확히 하나 고릅니다.

```math
\sum_{m \in A(o)} x_{o,m} = 1 \qquad \forall o \in O
```

**(M2) makespan 정의**: makespan은 각 lot의 마지막 공정이 끝나는 시각보다 크거나 같습니다.

```math
C_{\max} \;\ge\; s_{o_{j,n_j}} + P_{o_{j,n_j}} \qquad \forall j \in J
```

**(M3) route 순서**: 같은 lot 안에서 다음 공정은 앞 공정이 끝난 뒤에 시작합니다.

```math
s_{o_{j,k+1}} \;\ge\; s_{o_{j,k}} + P_{o_{j,k}} \qquad \forall j,\; k = 1,\dots,n_j-1
```

**(M4) 같은 설비 여부**: 두 공정이 어떤 설비 $m$에 함께 배정되면 $z_{a,b}$가 1이 되도록 강제합니다.

```math
z_{a,b} \;\ge\; x_{a,m} + x_{b,m} - 1 \qquad \forall m \in A(a) \cap A(b)
```

$x_{a,m} = x_{b,m} = 1$이면 우변이 1이라 $z_{a,b}=1$이 됩니다. 그 밖의 경우 우변이 0 이하라 $z$는 0이어도 됩니다. $z$를 1로 두면 아래 (M5)가 더 빡빡해질 뿐 이득이 없으므로, 최적해에서는 실제로 같은 설비일 때만 1이 됩니다.

**(M5) 설비 위 겹침 금지 (big-M 이접 제약)**: 같은 설비에 놓인 두 공정은 하나가 끝난 뒤에 다른 하나가 시작해야 합니다.

```math
\begin{aligned}
s_b &\ge s_a + P_a - M(1 - y_{a,b}) - M(1 - z_{a,b}) &\quad& \text{(M5a: } a \text{가 먼저)}\\
s_a &\ge s_b + P_b - M\,y_{a,b} \;\;\;\;\;\;\;- M(1 - z_{a,b}) && \text{(M5b: } b \text{가 먼저)}
\end{aligned}
```

경우를 나눠 보면 이렇습니다.

| $z_{a,b}$ | $y_{a,b}$ | 살아 있는 제약 | 뜻 |
|---|---|---|---|
| 0 | 아무거나 | 없음 (두 식 모두 $-M$ 이상 항이 붙어 항상 성립) | 다른 설비라 순서 무관 |
| 1 | 1 | (M5a) $s_b \ge s_a + P_a$ | $a$가 먼저 |
| 1 | 0 | (M5b) $s_a \ge s_b + P_b$ | $b$가 먼저 |

tool group에 설비가 한 대뿐이면 두 공정은 항상 같은 설비이므로 $z$를 만들지 않고 $z_{a,b}=1$로 둔 식을 씁니다.

```math
\begin{aligned}
s_b &\ge s_a + P_a - M(1 - y_{a,b})\\
s_a &\ge s_b + P_b - M\,y_{a,b}
\end{aligned}
```

**(M6) 하한**: $C_{\max}$의 하한을 4절의 간단한 하한 $LB$로 둡니다(변수 하한으로 넣음). 솔버가 처음부터 좋은 하한을 갖게 되어 gap 계산이 빨리 좁혀집니다.

```math
LB \;\le\; C_{\max} \;\le\; M
```

### 2.3 big-M 값과 변수 범위

- $M$은 시작해(warm start, 보통 가장 좋은 디스패칭 규칙의 스케줄)의 makespan입니다. 최적해의 makespan은 이 값보다 클 수 없으므로 모든 공정은 $[0, M]$ 안에서 끝납니다. 그래서 $M$이 충분히 크면서도 최대한 작아, LP 완화가 덜 느슨해집니다.
- 시작해가 없으면 모든 공정을 가장 느린 설비에서 하나씩 처리한 총합을 $M$으로 씁니다.
- 시작 시각의 상한은 $s_o \le M - \min_{m \in A(o)} p_{o,m}$입니다. 공정이 $M$ 안에 끝나야 하기 때문입니다.
- 시작해는 솔버의 첫 해(incumbent)로도 넣습니다(`_warm_vector`). 그래서 시간 제한 안에 더 좋은 해를 못 찾아도 결과는 규칙보다 나빠지지 않습니다.

### 2.4 대칭 제거 (같은 성능의 설비)

tool group의 설비가 모두 같은 속도면, 어떤 해에서 설비 이름만 바꾼 해가 모두 같은 makespan을 갖습니다. 설비가 $|M_g|$대면 같은 해가 최대 $|M_g|!$개씩 생겨 분기 탐색이 같은 곳을 여러 번 봅니다.

그래서 group의 공정을 (lot, 공정 번호) 순서로 고정해 놓고, $k$번째 공정($k=0,1,\dots$)은 설비 $0..k$만 쓸 수 있게 합니다.

```math
A(o_k) = \{ m_0, m_1, \dots, m_{\min(k,\,|M_g|-1)} \}
```

어떤 해든 "처음 쓰인 순서대로 설비 이름을 다시 붙이면" 이 조건을 만족하므로(`canonical_rename`), 최적해를 잃지 않습니다. 설비 속도가 다른 group에는 이름을 바꾸면 처리시간이 달라지므로 적용하지 않습니다. Top-K 축소(6절)를 쓸 때도 적용하지 않습니다.

### 2.5 모델 크기

공정 수 $|O|$, 같은 group 안 서로 다른 lot 공정 쌍 수를 $Q$라 하면 대략 다음과 같습니다.

- 변수: $|O|$ (시작 시각) $+ \sum_o |A(o)|$ (배정) $+ 2Q$ ($y, z$) $+ 1$
- 제약: $|O|$ (M1) $+ |O|$ (M2, M3) $+ Q \cdot (\text{공유 설비 수} + 2)$ (M4, M5)

$Q$는 group당 공정 수의 제곱으로 늘어나므로, 공정 수가 커지면 MILP가 급격히 무거워집니다. 이것이 Top-K 축소(실험 03)와 CP-SAT, LNS를 시도한 이유입니다.

---

## 3. CP-SAT (`src/fabsched/cpsat.py`)

CP-SAT은 OR-Tools의 제약 프로그래밍 솔버입니다. big-M 대신 스케줄링 전용 제약(구간 변수, NoOverlap)을 직접 씁니다. 같은 FJSP를 다음처럼 표현합니다.

### 3.1 정수 시간

CP-SAT은 정수만 다룹니다. 시간을 `scale`(기본 10) 배 해서 반올림한 정수 "tick"으로 씁니다. 기본값이면 0.1분 단위입니다.

```math
\hat p_{o,m} = \operatorname{round}(10 \cdot p_{o,m})
```

### 3.2 변수

| 변수 | 뜻 | 코드 |
|---|---|---|
| $S_o, E_o \in \mathbb{Z}$ | 공정 $o$의 시작, 종료 tick | `start[key]`, `end[key]` |
| $\ell_{o,m} \in \{0,1\}$ | 공정 $o$가 설비 $m$에서 처리되면 1 (존재 리터럴) | `present[(job, idx, m)]` |
| $I_{o,m}$ | 선택적 구간 변수 $[S_o, E_o)$, 길이 $\hat p_{o,m}$, $\ell_{o,m}=1$일 때만 존재 | `NewOptionalIntervalVar` |
| $C$ | makespan (tick) | `cmax` |

공정 하나는 쓸 수 있는 설비마다 선택적 구간을 하나씩 갖지만, 시작·종료 변수 $S_o, E_o$는 모두 함께 씁니다.

### 3.3 목적함수와 제약

```math
\min \; C
```

**(C1) 설비 하나 고르기**:

```math
\sum_{m \in A(o)} \ell_{o,m} = 1 \qquad \forall o
```

**(C2) 고른 설비의 처리시간**: 구간 $I_{o,m}$이 존재하면(즉 $\ell_{o,m}=1$) 길이 조건이 성립합니다. 존재하지 않는 구간의 조건은 무시됩니다.

```math
\ell_{o,m} = 1 \;\Rightarrow\; E_o = S_o + \hat p_{o,m}
```

**(C3) 설비 위 겹침 금지**: 설비마다 그 설비의 선택적 구간들이 서로 겹치지 않습니다. 존재하지 않는 구간은 빠집니다.

```math
\operatorname{NoOverlap}\big(\{ I_{o,m} : o \text{ with } m \in A(o) \}\big) \qquad \forall m
```

MILP의 (M4), (M5) 쌍별 big-M 제약 전체가 이 한 줄로 바뀝니다. 솔버는 구간 전용 추론(edge finding 등)으로 훨씬 강하게 가지를 칩니다.

**(C4) route 순서**:

```math
S_{o_{j,k+1}} \;\ge\; E_{o_{j,k}}
```

**(C5) makespan**:

```math
C \;\ge\; E_{o_{j,n_j}} \quad \forall j, \qquad \lceil 10 \cdot LB \rceil - 1 \;\le\; C \;\le\; H
```

$H$는 시간 지평(horizon)입니다. 시작해가 있으면 그 makespan, 없으면 가장 느린 설비 기준 처리시간 총합입니다. 하한에서 1을 빼는 것은 반올림 오차로 실행 불가능해지는 일을 막기 위해서입니다.

### 3.4 그 밖의 장치

- **대칭 제거**: MILP와 같은 규칙(2.4절)으로 $A(o)$를 줄입니다.
- **힌트**: 시작해의 시작 시각과 설비를 `AddHint`로 넣습니다. MILP의 warm start와 같은 역할입니다.
- **추가 제약 콜백 `constrain`**: 실험 06의 LNS가 이웃 밖의 공정을 고정하는 데 씁니다(7절).
- **결정적 작업량 한도 `deterministic_time`**: 벽시계 시간 대신 솔버 내부 작업량으로 멈추게 해서, 같은 입력이면 항상 같은 결과가 나옵니다.
- **하한**: tick 단위의 하한을 분으로 되돌린 값입니다. 처리시간이 0.1분의 배수가 아니면 반올림 때문에 약간 어긋날 수 있습니다.

---

## 4. makespan 하한 (`instance.makespan_lower_bound`)

두 가지 하한 중 큰 값을 씁니다. 처리시간은 각 공정이 가장 빠른 설비를 쓴다고 가정하므로, 설비 속도가 달라도 항상 성립합니다.

```math
LB = \max\Big( \underbrace{\max_{j} \Big( r_j + \sum_{o \in O_j} \min_m p_{o,m} \Big)}_{\text{lot 하나의 총 작업량}},\;
\underbrace{\max_{g} \Big( \min_{j \text{ uses } g} r_j + \frac{1}{|M_g|} \sum_{o:\, g(o)=g} \frac{\min_m q_{o,m}}{b_o} \Big)}_{\text{tool group 하나의 총 부하}} \Big)
```

- $r_j$: lot의 투입 시각 (실험 01에서 06의 toy fab에서는 0)
- $q_{o,m}$: 설비를 점유하는 시간 (cascading 설비가 아니면 $p_{o,m}$과 같음)
- $b_o$: 배치 최대 크기 (배치 공정이 아니면 1)

첫째 항은 "lot 하나도 자기 공정을 다 처리하는 데 이만큼은 걸린다", 둘째 항은 "tool group의 모든 일을 설비들이 완벽히 나눠 가져도 이만큼은 걸린다"는 뜻입니다.

---

## 5. 솔버 해를 스케줄로 되돌리기 (`milp.schedule_from_sequence`)

솔버가 준 시작 시각은 반올림 오차가 있을 수 있습니다. 그래서 솔버 해에서 두 가지만 가져옵니다.

1. 각 공정의 설비 $m(o)$
2. 설비마다 공정 순서 (솔버의 시작 시각 순)

그다음 각 공정을 가능한 한 빨리 시작하게 다시 계산합니다.

```math
s_o = \max\big( \text{같은 설비 앞 공정의 종료},\; \text{같은 lot 앞 공정의 종료} \big), \qquad e_o = s_o + p_{o,m(o)}
```

이렇게 만든 스케줄은 솔버 해보다 길어지지 않고, 처리시간이 정확히 맞습니다(semi-active 스케줄).

---

## 6. Top-K 설비 축소 (실험 03)

학습한 정책이 공정마다 설비 점수를 주면, 점수 상위 $K$대만 남깁니다.

```math
A(o) = \operatorname{TopK}_{m \in M_{g(o)}} \; \pi_\theta(m \mid o)
```

그리고 2절의 MILP를 이 $A(o)$로 다시 만들어 HiGHS로 풉니다. 줄어드는 것은 다음과 같습니다.

- 배정 변수 $x_{o,m}$ 수: $\sum_o |A(o)|$
- 공정 쌍 중 공유 설비가 없는 쌍은 $y, z$와 (M4), (M5)를 아예 만들지 않음
- (M4)의 개수: 공유 설비 수만큼

대신 정답 설비가 상위 $K$ 밖에 있으면 그 해는 찾을 수 없습니다. 실험 03에서는 "Top-K + 가장 좋은 규칙이 쓴 설비"도 함께 남겨, 규칙 해가 축소 모델 안에서도 실행 가능하도록 했습니다. 이 경우 대칭 제거는 쓰지 않습니다(설비 이름이 정책 점수에 묶여 있기 때문).

---

## 7. CP-SAT 이웃 탐색, LNS (실험 06)

현재 스케줄 $\sigma$에서 시간 구간 $[t_0, t_1]$을 하나 고르고, 그 구간만 CP-SAT으로 다시 풉니다. 3절의 CP-SAT 모델에 다음 제약을 더합니다(`free_window`).

| 공정의 현재 시작 시각 $s_o^\sigma$ | 추가 제약 | 뜻 |
|---|---|---|
| $s_o^\sigma < t_0$ (구간 전) | $\ell_{o,m^\sigma(o)} = 1,\;\; S_o = \hat s_o^\sigma$ | 설비와 시각 모두 고정 |
| $t_0 \le s_o^\sigma \le t_1$ (구간 안) | 없음 | 설비, 시각 모두 자유 |
| $s_o^\sigma > t_1$ (구간 뒤) | $\ell_{o,m^\sigma(o)} = 1,\;\; S_{o'} \ge E_o$ ($o'$는 같은 설비의 다음 공정) | 설비와 설비 위 순서는 고정, 시각은 앞당겨질 수 있음 |

후보 구간은 현재 makespan의 25% 폭으로 시간축에 고르게 $W=8$개입니다.

```math
[t_0^{(k)}, t_1^{(k)}] = \Big[ \tfrac{k}{W-1}(C^\sigma - w),\; \tfrac{k}{W-1}(C^\sigma - w) + w \Big], \quad w = 0.25\, C^\sigma,\; k = 0,\dots,W-1
```

새 해의 makespan이 같거나 짧으면 받아들입니다. 이웃 밖의 공정이 고정되어 있어 변수 대부분이 사실상 상수가 되므로, 작은 작업량으로도 그 구간 안에서는 최적에 가깝게 풀립니다.

정책은 구간마다 7개 특징(위치, 구간 안 공정 비율, 유휴 비율, 여유시간 0인 공정 비율, 고른 횟수, 지난번 개선폭, 진행률)을 보고 어느 구간을 풀지 고릅니다. 여유시간(slack)은 각 공정의 가장 늦은 시작 시각에서 현재 시작 시각을 뺀 값이고, 0이면 그 공정이 늦어지면 makespan이 늘어납니다(critical).

---

## 8. 모방학습과 PPO (`src/fabsched/learn/ppo.py`)

### 8.1 정책

결정 시점마다 후보 행동 $a = 1..A$가 있고, 행동마다 특징 벡터 $\phi_a$가 있습니다(실험 03: 설비, 04: 규칙, 06: 구간). 같은 MLP $f_\theta$가 행동마다 점수를 매기고 softmax로 확률을 만듭니다(`SetScorer`).

```math
\pi_\theta(a \mid s) = \frac{\exp f_\theta(\phi_a)}{\sum_{a'=1}^{A} \exp f_\theta(\phi_{a'})}
```

행동 수 $A$가 결정마다 달라도 같은 네트워크를 씁니다. 실험 05의 GNN은 $f_\theta$ 자리에 그래프 신경망을 씁니다.

### 8.2 모방학습 (P1)

교사 스케줄(MILP·CP-SAT 최선해)이 그 시점에 고른 행동 $a^*$를 정답으로 두고 교차 엔트로피를 최소화합니다.

```math
\mathcal{L}_{\text{IL}}(\theta) = -\frac{1}{N} \sum_{i=1}^{N} \log \pi_\theta(a_i^* \mid s_i) \tag{P1}
```

실험 03은 DAgger를 한 번 더 합니다. 학습한 정책으로 스케줄을 만들면서 지나간 상태에서도 교사가 무엇을 골랐을지 라벨을 붙여 데이터에 더합니다. 정책이 교사와 다른 상태로 빠졌을 때의 행동도 배우게 하기 위해서입니다.

### 8.3 PPO, 그룹 기준선 (P2)

보상은 에피소드가 끝났을 때의 makespan 하나뿐입니다. 학습 인스턴스 $i$마다 현재 정책으로 $G$번(기본 8) 스케줄을 만들고, 그 평균과 표준편차로 이점(advantage)을 정합니다.

```math
\hat A_{i,g} = \frac{\bar C_i - C_{i,g}}{\operatorname{sd}(C_{i,1..G})}, \qquad \bar C_i = \frac{1}{G}\sum_{g} C_{i,g}
```

자기 평균보다 makespan이 짧은 에피소드는 양수, 긴 에피소드는 음수입니다. 같은 인스턴스끼리만 비교하므로 크기가 다른 인스턴스도 같은 척도가 되고, 가치망(value network)이 필요 없습니다. 에피소드 안의 모든 결정은 같은 $\hat A$를 받습니다. 표준편차가 0이면(모든 에피소드 결과가 같으면) 그 인스턴스는 신호가 없어 건너뜁니다.

손실은 PPO의 clipped surrogate에 엔트로피 보너스를 더한 것입니다.

```math
r_t(\theta) = \frac{\pi_\theta(a_t \mid s_t)}{\pi_{\theta_{\text{old}}}(a_t \mid s_t)}
```

```math
\mathcal{L}_{\text{PPO}}(\theta) = -\,\mathbb{E}_t\Big[ \min\big( r_t \hat A_t,\; \operatorname{clip}(r_t, 1-\epsilon, 1+\epsilon)\, \hat A_t \big) \Big] \;-\; \beta\, \mathbb{E}_t\big[ \mathcal{H}(\pi_\theta(\cdot \mid s_t)) \big] \tag{P2}
```

- $\epsilon = 0.2$: 한 번의 업데이트에서 확률 비가 이 범위를 넘어 바뀌지 못하게 해 학습을 안정시킵니다.
- $\beta = 0.01$: 엔트로피 $\mathcal{H}$를 조금 보상해 정책이 너무 빨리 한 행동으로 굳지 않게 합니다.
- 기울기 노름은 1로 자릅니다.
- 몇 번마다 검증 인스턴스(seed 200에서 207)로 평가하고, 가장 좋았던 가중치를 마지막에 되돌립니다.
