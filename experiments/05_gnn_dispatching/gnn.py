"""GNN dispatching policy for experiment 05.

The state is the graph of all operations of the instance. Node features say
whether the op is done, whether it is the next op of its lot (and a
candidate now), its processing time, the lot's remaining work from it, its
place in the route, how loaded its tool group is, and for a done op how long
it still runs after t*. Messages flow along the route (previous and next op
of the same lot) and through a tool-group pooling (mean of the unfinished
ops of the same group, which stands in for the machine-sharing edges).

An action is a (candidate lot, machine) pair. Its score uses the embedding of
the lot's next op, the machine features from experiment 03 and a global
mean of unfinished ops. The policy therefore chooses the lot and the machine
together, with no fixed rule in between.

Written with plain PyTorch (index gathers and scatter means), no graph
library needed.
"""

from __future__ import annotations

from dataclasses import dataclass

import torch
from torch import nn

from fabsched.sim import SerialSim

N_NODE = 11
N_MACH = 6


class Graph:
    """Fixed structure of one instance: route neighbours and group ids."""

    def __init__(self, inst):
        self.key = inst.name
        self.ops = [op for j in inst.jobs for op in j.ops]
        self.index = {(op.job, op.index): i for i, op in enumerate(self.ops)}
        n = len(self.ops)
        prev = [self.index.get((op.job, op.index - 1), n) for op in self.ops]  # n = padding node
        nxt = [self.index.get((op.job, op.index + 1), n) for op in self.ops]
        groups = sorted({op.toolgroup for op in self.ops})
        gid = {g: k for k, g in enumerate(groups)}
        self.prev = torch.tensor(prev)
        self.next = torch.tensor(nxt)
        self.group = torch.tensor([gid[op.toolgroup] for op in self.ops])
        self.n_groups = len(groups)
        self.n = n


def node_features(sim: SerialSim, g: Graph, t: float, cands: list[int], q: dict) -> torch.Tensor:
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
        if done and op.index == sim.next_idx[j] - 1:
            x[i, 9] = max(sim.ready[j] - t, 0.0) / mp
        if is_next:
            x[i, 10] = (sim.lot_est(j) - t) / mp
    return x


def mlp(i: int, o: int, h: int = 64) -> nn.Module:
    return nn.Sequential(nn.Linear(i, h), nn.Tanh(), nn.Linear(h, o))


class GNNPolicy(nn.Module):
    def __init__(self, d: int = 32, layers: int = 2):
        super().__init__()
        self.inp = mlp(N_NODE, d)
        self.layers = nn.ModuleList([mlp(4 * d, d) for _ in range(layers)])
        self.score = mlp(2 * d + N_MACH, 1)
        self.d = d

    def embed(self, g: Graph, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        """x: (S, N, F) -> node embeddings (S, N, d) and global (S, d)."""
        s = x.shape[0]
        h = self.inp(x)
        alive = (1.0 - x[..., 0:1])  # unfinished ops
        cnt = torch.zeros(s, g.n_groups, 1).index_add_(1, g.group, alive).clamp(min=1.0)
        for layer in self.layers:
            hp = torch.cat([h, torch.zeros(s, 1, self.d)], 1)  # padding node for "no neighbour"
            gsum = torch.zeros(s, g.n_groups, self.d).index_add_(1, g.group, h * alive)
            gmean = (gsum / cnt)[:, g.group]
            h = h + layer(torch.cat([h, hp[:, g.prev], hp[:, g.next], gmean], -1))
        glob = (h * alive).sum(1) / alive.sum(1).clamp(min=1.0)
        return h, glob

    def logits(self, g: Graph, x, op_idx, mfeat, mask) -> torch.Tensor:
        """op_idx: (S, A) node of each action, mfeat: (S, A, 6), mask: (S, A)."""
        h, glob = self.embed(g, x)
        hop = torch.gather(h, 1, op_idx[..., None].expand(-1, -1, self.d))
        z = torch.cat([hop, glob[:, None].expand(-1, op_idx.shape[1], -1), mfeat], -1)
        return self.score(z).squeeze(-1).masked_fill(~mask, float("-inf"))


@dataclass
class GStep:
    graph: Graph
    x: torch.Tensor  # (N, F)
    op_idx: torch.Tensor  # (A,)
    mfeat: torch.Tensor  # (A, 6)
    action: int
    logp: float = 0.0
    label: int = -1

    @property
    def n_actions(self) -> int:
        return self.op_idx.shape[0]


def gnn_logp(policy: GNNPolicy, steps: list, actions: torch.Tensor):
    """Batched log-probabilities: steps of the same instance share a graph."""
    out_lp = torch.zeros(len(steps))
    out_ent = torch.zeros(len(steps))
    by_graph: dict[str, list[int]] = {}
    for k, s in enumerate(steps):
        by_graph.setdefault(s.graph.key, []).append(k)
    lps, ents, idxs = [], [], []
    for ks in by_graph.values():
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
    idx = torch.cat(idxs)
    out_lp = out_lp.index_put((idx,), torch.cat(lps))
    out_ent = out_ent.index_put((idx,), torch.cat(ents))
    return out_lp, out_ent


def actions_of(sim: SerialSim, g: Graph, cands: list[int], t: float):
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
    """mode: 'sample' / 'greedy' (policy), 'teacher' (follow the teacher and
    record its choice as the label), 'dagger' (policy acts, teacher labels).

    The teacher's choice among the candidate pairs: the candidate op that
    starts earliest in the teacher schedule, on the teacher's machine."""
    g = graph or Graph(inst)
    sim = SerialSim(inst)
    steps: list[GStep] = []
    while not sim.done():
        cands = sim.candidates()
        t = sim.t_star()
        pairs, op_idx, mf = actions_of(sim, g, cands, t)
        if len(pairs) == 1:
            sim.step(*pairs[0])
            continue
        label = -1
        if teacher is not None:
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
