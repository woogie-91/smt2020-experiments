"""Small policy networks.

``SetScorer`` scores a variable-size set of actions. Every action is a
feature row (shared context is copied into each row), one MLP gives each row
a logit, and a softmax over the rows gives the policy. The same network
works for any number of actions, which is what machine choice (1-4 machines)
and rule choice need.
"""

from __future__ import annotations

import torch
from torch import nn


class SetScorer(nn.Module):
    def __init__(self, n_features: int, hidden: int = 64, layers: int = 2):
        super().__init__()
        mods: list[nn.Module] = []
        d = n_features
        for _ in range(layers):
            mods += [nn.Linear(d, hidden), nn.Tanh()]
            d = hidden
        mods.append(nn.Linear(d, 1))
        self.mlp = nn.Sequential(*mods)

    def forward(self, x: torch.Tensor, mask: torch.Tensor | None = None) -> torch.Tensor:
        """x: (..., A, F) -> logits (..., A); masked actions get -inf."""
        logits = self.mlp(x).squeeze(-1)
        if mask is not None:
            logits = logits.masked_fill(~mask, float("-inf"))
        return logits


def pad(rows: list[torch.Tensor]) -> tuple[torch.Tensor, torch.Tensor]:
    """Stack (A_i, F) tensors into (N, A_max, F) plus a (N, A_max) mask."""
    a_max = max(r.shape[0] for r in rows)
    f = rows[0].shape[1]
    x = torch.zeros(len(rows), a_max, f)
    mask = torch.zeros(len(rows), a_max, dtype=torch.bool)
    for i, r in enumerate(rows):
        x[i, : r.shape[0]] = r
        mask[i, : r.shape[0]] = True
    return x, mask
