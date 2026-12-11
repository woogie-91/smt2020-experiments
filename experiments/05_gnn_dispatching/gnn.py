"""실험 05의 GNN 디스패칭 정책.

상태는 인스턴스의 모든 공정을 노드로 한 그래프입니다. 노드 특징(11개):
    0 끝났는지, 1 그 lot의 다음 공정인지, 2 다음 공정이면서 지금 후보인지,
    3 기준 처리시간, 4 가장 빠른 설비의 처리시간, 5 이 공정부터의 lot 남은 작업량,
    6 route 안 위치(0~1), 7 tool group의 설비당 대기량, 8 group 설비 수 / 4,
    9 막 끝난(진행 중인) 공정이면 t* 이후 남은 처리시간, 10 다음 공정이면 시작 가능 시각 - t*
(시간 특징은 모두 평균 처리시간으로 나눔)

메시지 전달 (층마다):
    h_i <- h_i + MLP([h_i, h_앞공정, h_뒷공정, mean_{같은 group의 미완료 공정} h])
route 방향(같은 lot의 앞뒤 공정)과 tool group 풀링(설비를 함께 쓰는 공정들의 평균,
설비 공유 간선을 대신함)으로 정보가 퍼집니다.

행동은 (후보 lot, 설비) 쌍입니다. 점수는 그 lot 다음 공정의 임베딩, 실험 03의
설비 특징 6개, 미완료 공정들의 전역 평균으로 계산합니다:
    logit(j, m) = MLP([h_(j의 다음 공정), h_전역, 설비 특징(j, m)])
그래서 정책이 lot과 설비를 고정 규칙 없이 한 번에 고릅니다.

그래프 라이브러리 없이 순수 PyTorch(index gather와 scatter 평균)로 작성했습니다.
"""

from __future__ import annotations

from dataclasses import dataclass

import torch
from torch import nn

from fabsched.sim import SerialSim

N_NODE = 11  # 노드 특징 수
N_MACH = 6  # 행동 하나의 설비 특징 수


class Graph:
    """인스턴스 하나의 고정 구조: route 이웃과 group 번호. 결정마다 바뀌는 것은 노드 특징뿐입니다."""

    def __init__(self, inst):
        self.key = inst.name
        self.ops = [op for j in inst.jobs for op in j.ops]
        self.index = {(op.job, op.index): i for i, op in enumerate(self.ops)}  # (job, 공정) -> 노드 번호
        n = len(self.ops)
        prev = [self.index.get((op.job, op.index - 1), n) for op in self.ops]  # 앞 공정 노드. 없으면 n (빈 패딩 노드)
        nxt = [self.index.get((op.job, op.index + 1), n) for op in self.ops]  # 뒷 공정 노드
        groups = sorted({op.toolgroup for op in self.ops})
        gid = {g: k for k, g in enumerate(groups)}
        self.prev = torch.tensor(prev)
        self.next = torch.tensor(nxt)
        self.group = torch.tensor([gid[op.toolgroup] for op in self.ops])  # 노드별 tool group 번호
        self.n_groups = len(groups)
        self.n = n


def node_features(sim: SerialSim, g: Graph, t: float, cands: list[int], q: dict) -> torch.Tensor:
    """현재 시뮬레이션 상태의 노드 특징 행렬 (노드 수, N_NODE). 번호별 의미는 모듈 설명 참고."""
    mp = sim.mean_proc
    cand = set(cands)
    x = torch.zeros(g.n, N_NODE)
    for i, op in enumerate(g.ops):
        j = op.job
        done = op.index < sim.next_idx[j]
        is_next = op.index == sim.next_idx[j]
        grp = op.toolgroup
        nm = len(sim.inst.machines[grp])
        x[i, 0] = float(done)
        x[i, 1] = float(is_next)
        x[i, 2] = float(is_next and j in cand)
        x[i, 3] = op.proc_time / mp
        x[i, 4] = sim.inst.min_proc(op) / mp
        x[i, 5] = sim.suffix_work[j][op.index] / sim.mean_job_work
        x[i, 6] = op.index / len(sim.jobs[j].ops)
        x[i, 7] = q[grp] / nm / mp
        x[i, 8] = nm / 4
        if done and op.index == sim.next_idx[j] - 1:  # lot의 마지막으로 배정된 공정: 아직 진행 중이면 남은 시간
            x[i, 9] = max(sim.ready[j] - t, 0.0) / mp
        if is_next:
            x[i, 10] = (sim.lot_est(j) - t) / mp
    return x


def mlp(i: int, o: int, h: int = 64) -> nn.Module:
    """Linear -> Tanh -> Linear 두 층 MLP."""
    return nn.Sequential(nn.Linear(i, h), nn.Tanh(), nn.Linear(h, o))


class GNNPolicy(nn.Module):
    """그래프 메시지 전달로 노드 임베딩을 만들고 (lot, 설비) 행동에 점수를 매기는 정책."""

    def __init__(self, d: int = 32, layers: int = 2):
        super().__init__()
        self.inp = mlp(N_NODE, d)  # 노드 특징 -> 임베딩 (d차원)
        self.layers = nn.ModuleList([mlp(4 * d, d) for _ in range(layers)])  # 층마다 [자기, 앞, 뒤, group 평균] 4d -> d
        self.score = mlp(2 * d + N_MACH, 1)  # [공정 임베딩, 전역, 설비 특징] -> logit
        self.d = d

    def embed(self, g: Graph, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        """x: (S, N, F) -> 노드 임베딩 (S, N, d)와 전역 임베딩 (S, d). S = 한 번에 처리하는 상태 수."""
        s = x.shape[0]
        h = self.inp(x)
        alive = (1.0 - x[..., 0:1])  # 미완료 공정이면 1
        cnt = torch.zeros(s, g.n_groups, 1).index_add_(1, g.group, alive).clamp(min=1.0)  # group별 미완료 공정 수 (0으로 나누지 않게 최소 1)
        for layer in self.layers:
            hp = torch.cat([h, torch.zeros(s, 1, self.d)], 1)  # "이웃 없음"을 위한 패딩 노드 (임베딩 0)
            gsum = torch.zeros(s, g.n_groups, self.d).index_add_(1, g.group, h * alive)  # group별 미완료 공정 임베딩 합 (scatter)
            gmean = (gsum / cnt)[:, g.group]  # 각 노드에 자기 group 평균을 되돌려 줌 (gather)
            h = h + layer(torch.cat([h, hp[:, g.prev], hp[:, g.next], gmean], -1))  # 잔차 연결
        glob = (h * alive).sum(1) / alive.sum(1).clamp(min=1.0)  # 미완료 공정들의 평균 = 전역 임베딩
        return h, glob

    def logits(self, g: Graph, x, op_idx, mfeat, mask) -> torch.Tensor:
        """op_idx: (S, A) 행동별 노드, mfeat: (S, A, 6) 설비 특징, mask: (S, A) 실제 행동 여부."""
        h, glob = self.embed(g, x)
        hop = torch.gather(h, 1, op_idx[..., None].expand(-1, -1, self.d))  # 행동마다 그 공정의 임베딩
        z = torch.cat([hop, glob[:, None].expand(-1, op_idx.shape[1], -1), mfeat], -1)
        return self.score(z).squeeze(-1).masked_fill(~mask, float("-inf"))


@dataclass
class GStep:
    """GNN 정책의 결정 하나 (그래프를 함께 들고 다녀야 다시 계산할 수 있음)."""

    graph: Graph
    x: torch.Tensor  # (N, F) 노드 특징
    op_idx: torch.Tensor  # (A,) 행동별 노드 번호
    mfeat: torch.Tensor  # (A, 6) 행동별 설비 특징
    action: int
    logp: float = 0.0
    label: int = -1  # 교사 행동 (모방학습용)

    @property
    def n_actions(self) -> int:
        return self.op_idx.shape[0]


def gnn_logp(policy: GNNPolicy, steps: list, actions: torch.Tensor):
    """미니배치의 log 확률과 엔트로피 (ppo/imitate의 logp_fn 자리에 넘김).
    같은 인스턴스의 결정들은 그래프를 공유하므로 인스턴스별로 묶어 한 번에 계산합니다."""
    out_lp = torch.zeros(len(steps))
    out_ent = torch.zeros(len(steps))
    by_graph: dict[str, list[int]] = {}
    for k, s in enumerate(steps):
        by_graph.setdefault(s.graph.key, []).append(k)
    lps, ents, idxs = [], [], []
    for ks in by_graph.values():
        # 인스턴스 하나의 결정들을 (S, A_max)로 패딩해 한 번에
        g = steps[ks[0]].graph
        a_max = max(steps[k].n_actions for k in ks)
        x = torch.stack([steps[k].x for k in ks])
        op_idx = torch.zeros(len(ks), a_max, dtype=torch.long)
        mf = torch.zeros(len(ks), a_max, N_MACH)
        mask = torch.zeros(len(ks), a_max, dtype=torch.bool)
        for r, k in enumerate(ks):
            a = steps[k].n_actions
            op_idx[r, :a] = steps[k].op_idx
            mf[r, :a] = steps[k].mfeat
            mask[r, :a] = True
        logp = torch.log_softmax(policy.logits(g, x, op_idx, mf, mask), -1)
        ent = -(logp.exp() * logp.masked_fill(~mask, 0.0)).sum(-1)
        lps.append(logp.gather(1, actions[ks][:, None]).squeeze(1))
        ents.append(ent)
        idxs.append(torch.tensor(ks))
    # 묶음별 결과를 원래 순서로 되돌림
    idx = torch.cat(idxs)
    out_lp = out_lp.index_put((idx,), torch.cat(lps))
    out_ent = out_ent.index_put((idx,), torch.cat(ents))
    return out_lp, out_ent


def actions_of(sim: SerialSim, g: Graph, cands: list[int], t: float):
    """후보 lot x 그 lot이 쓸 수 있는 설비의 모든 쌍과, 각 쌍의 노드 번호·설비 특징 (실험 03과 같은 6개)."""
    pairs, op_idx, mf = [], [], []
    mp = sim.mean_proc
    for j in cands:
        op = sim.op(j)
        ms = sim.machines(j)
        est = [sim.est(j, m) for m in ms]
        p = [sim.inst.proc(op, m) for m in ms]
        eft = [e + pp for e, pp in zip(est, p)]
        e_min, p_min = min(eft), min(p)
        for i, m in enumerate(ms):
            pairs.append((j, m))
            op_idx.append(g.index[(j, op.index)])
            mf.append([p[i] / max(op.proc_time, 1e-9), (est[i] - t) / mp, (eft[i] - e_min) / mp,
                       (p[i] - p_min) / mp, float(eft[i] <= e_min + 1e-9), float(p[i] <= p_min + 1e-9)])
    return pairs, torch.tensor(op_idx), torch.tensor(mf, dtype=torch.float32)


def rollout(inst, policy: GNNPolicy | None, mode: str, teacher=None, graph: Graph | None = None):
    """스케줄 하나를 만듭니다.

    mode: 'sample' / 'greedy' (정책), 'teacher' (교사를 따라가며 그 선택을 라벨로 기록),
    'dagger' (정책이 행동하고 교사가 라벨을 붙임).

    후보 쌍 중 교사의 선택: 교사 스케줄에서 가장 일찍 시작하는 후보 공정을, 교사가 쓴 설비로."""
    g = graph or Graph(inst)
    sim = SerialSim(inst)
    steps: list[GStep] = []
    while not sim.done():
        cands = sim.candidates()
        t = sim.t_star()
        pairs, op_idx, mf = actions_of(sim, g, cands, t)
        if len(pairs) == 1:
            sim.step(*pairs[0])  # 고를 것이 없음
            continue
        label = -1
        if teacher is not None:
            # teacher[(job, 공정)] = (설비, 시작 시각)
            j_t = min(cands, key=lambda j: (teacher[(j, sim.next_idx[j])][1], j))
            label = pairs.index((j_t, teacher[(j_t, sim.next_idx[j_t])][0]))
        x = node_features(sim, g, t, cands, sim.queue_work(t))
        if mode == "teacher":
            a, lp = label, 0.0
        else:
            with torch.no_grad():
                mask = torch.ones(1, len(pairs), dtype=torch.bool)
                logits = policy.logits(g, x[None], op_idx[None], mf[None], mask)[0]
                logp = torch.log_softmax(logits, -1)
            a = int(torch.multinomial(logp.exp(), 1)) if mode == "sample" else int(torch.argmax(logits))
            lp = float(logp[a])
        steps.append(GStep(g, x, op_idx, mf, a, lp, label))
        sim.step(*pairs[a])
    return steps, sim.schedule(f"gnn:{mode}")
