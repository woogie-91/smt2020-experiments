"""Imitation learning and PPO for action-set policies.

A rollout returns its decisions as ``Step`` records (the action feature rows,
the action taken and its log-probability) and the episode makespan.

PPO here uses the clipped surrogate objective with a group baseline instead
of a value network: each training instance is rolled out ``group`` times
with the current policy, and an episode's advantage is how much shorter its
makespan is than the group mean, divided by the group's standard deviation.
Every decision in the episode gets that advantage. The reward is therefore
only the final makespan, relative to the policy's own average on the same
instance, so instances of different size are on the same scale.
"""

from __future__ import annotations

import random
import statistics
from collections.abc import Callable
from dataclasses import dataclass

import torch

from .nets import pad


@dataclass
class Step:
    x: torch.Tensor  # (A, F) action features
    action: int
    logp: float = 0.0
    label: int = -1  # teacher action, for imitation

    @property
    def n_actions(self) -> int:
        return self.x.shape[0]


def set_logp(policy, steps: list, actions: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """Log-probability of ``actions`` and the policy entropy for each step
    (action-set policies). Other policy types pass their own function."""
    x, mask = pad([s.x for s in steps])
    logp = torch.log_softmax(policy(x, mask), -1)
    ent = -(logp.exp() * logp.masked_fill(~mask, 0.0)).sum(-1)
    return logp.gather(1, actions[:, None]).squeeze(1), ent


Rollout = Callable[..., tuple[list[Step], float]]  # rollout(inst, policy, mode) -> (steps, makespan)


def imitate(policy, steps: list, epochs: int = 30, lr: float = 1e-3, batch: int = 256, seed: int = 0,
            log: Callable[[str], None] = print, logp_fn=set_logp) -> list[float]:
    """Cross-entropy on teacher labels. Returns the loss per epoch."""
    torch.manual_seed(seed)
    rng = random.Random(seed)
    data = [s for s in steps if s.label >= 0 and s.n_actions > 1]
    opt = torch.optim.Adam(policy.parameters(), lr=lr)
    history = []
    for ep in range(epochs):
        rng.shuffle(data)
        total, loss_sum = 0, 0.0
        for i in range(0, len(data), batch):
            chunk = data[i : i + batch]
            logp, _ = logp_fn(policy, chunk, torch.tensor([s.label for s in chunk]))
            loss = -logp.mean()
            opt.zero_grad()
            loss.backward()
            opt.step()
            loss_sum += loss.item() * len(chunk)
            total += len(chunk)
        history.append(loss_sum / total)
        if ep % 10 == 0 or ep == epochs - 1:
            log(f"  imitation epoch {ep:3d} loss {loss_sum / total:.4f}")
    return history


def ppo(policy, rollout: Rollout, instances: list, iters: int = 30, batch_instances: int = 8, group: int = 8,
        epochs: int = 4, clip: float = 0.2, lr: float = 3e-4, entropy: float = 0.01, minibatch: int = 512,
        seed: int = 0, log: Callable[[str], None] = print, evaluate: Callable[[], float] | None = None,
        eval_every: int = 5, logp_fn=set_logp) -> list[dict]:
    """Returns one record per iteration (mean sampled makespan ratio, eval score)."""
    torch.manual_seed(seed)
    rng = random.Random(seed)
    opt = torch.optim.Adam(policy.parameters(), lr=lr)
    history = []
    best_state, best_eval = None, float("inf")
    if evaluate is not None:
        best_eval = evaluate()
        best_state = {k: v.clone() for k, v in policy.state_dict().items()}
        log(f"  ppo start eval {best_eval:.4f}")
    for it in range(iters):
        batch = rng.sample(instances, min(batch_instances, len(instances)))
        data, advs, ratios = [], [], []
        with torch.no_grad():
            for inst in batch:
                eps = [rollout(inst, policy, "sample") for _ in range(group)]
                ms = [m for _, m in eps]
                mean, sd = statistics.mean(ms), statistics.pstdev(ms)
                ratios.append(mean / min(ms))
                if sd < 1e-9:
                    continue  # every rollout equal: no signal from this instance
                for steps, m in eps:
                    for s in steps:
                        if s.n_actions > 1:
                            data.append(s)
                            advs.append((mean - m) / sd)
        rec = {"iter": it, "mean_over_best_in_group": statistics.mean(ratios), "decisions": len(data)}
        if data:
            a_all = torch.tensor([s.action for s in data])
            lp_all = torch.tensor([s.logp for s in data])
            adv_all = torch.tensor(advs, dtype=torch.float32)
            n = len(data)
            for _ in range(epochs):
                perm = torch.randperm(n)
                for i in range(0, n, minibatch):
                    idx = perm[i : i + minibatch]
                    new_lp, ent = logp_fn(policy, [data[k] for k in idx.tolist()], a_all[idx])
                    ratio = torch.exp(new_lp - lp_all[idx])
                    adv = adv_all[idx]
                    loss_pi = -torch.min(ratio * adv, ratio.clamp(1 - clip, 1 + clip) * adv).mean()
                    loss = loss_pi - entropy * ent.mean()
                    opt.zero_grad()
                    loss.backward()
                    torch.nn.utils.clip_grad_norm_(policy.parameters(), 1.0)
                    opt.step()
        if evaluate is not None and ((it + 1) % eval_every == 0 or it == iters - 1):
            score = evaluate()
            rec["eval"] = score
            if score < best_eval:
                best_eval = score
                best_state = {k: v.clone() for k, v in policy.state_dict().items()}
            log(f"  ppo iter {it:3d} group mean/best {rec['mean_over_best_in_group']:.4f} eval {score:.4f}")
        history.append(rec)
    if best_state is not None:
        policy.load_state_dict(best_state)  # keep the best checkpoint on the validation set
    return history


def act(policy, x: torch.Tensor, mode: str) -> tuple[int, float]:
    """Pick an action from feature rows. mode: 'sample' or 'greedy'."""
    logits = policy(x[None])[0]
    logp = torch.log_softmax(logits, -1)
    if mode == "sample":
        a = int(torch.multinomial(logp.exp(), 1).item())
    else:
        a = int(torch.argmax(logits).item())
    return a, float(logp[a].item())
