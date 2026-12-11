"""작은 정책 신경망.

``SetScorer``는 크기가 매번 다른 행동 집합에 점수를 매깁니다 (docs/formulations.md 8절).

    - 행동 하나 = 특징 벡터 한 줄 (모든 행동이 공유하는 상황 정보는 각 줄에 복사)
    - 같은 MLP가 줄마다 logit 하나를 내고
    - 줄들 위의 softmax가 정책 π(a | s)가 됩니다.

        π(a | s) = exp(f_θ(x_a)) / Σ_b exp(f_θ(x_b))

같은 신경망이 행동 수와 관계없이 동작하므로, 설비 선택(1~4대)과 규칙 선택처럼
후보 수가 상황마다 다른 문제에 그대로 쓸 수 있습니다.
"""

from __future__ import annotations

import torch
from torch import nn


class SetScorer(nn.Module):
    """행동 집합 위의 softmax 정책. 입력 특징 수만 정하면 행동 수는 자유롭습니다."""

    def __init__(self, n_features: int, hidden: int = 64, layers: int = 2):
        super().__init__()
        # MLP: [Linear -> Tanh] x layers -> Linear(hidden, 1). 행동 하나당 점수(logit) 하나
        mods: list[nn.Module] = []
        d = n_features
        for _ in range(layers):
            mods += [nn.Linear(d, hidden), nn.Tanh()]
            d = hidden
        mods.append(nn.Linear(d, 1))
        self.mlp = nn.Sequential(*mods)

    def forward(self, x: torch.Tensor, mask: torch.Tensor | None = None) -> torch.Tensor:
        """x: (..., A, F) -> logits (..., A). A = 행동 수, F = 특징 수.
        mask가 False인 자리(패딩으로 채운 가짜 행동)는 -inf가 되어 softmax 확률이 0이 됩니다."""
        logits = self.mlp(x).squeeze(-1)
        if mask is not None:
            logits = logits.masked_fill(~mask, float("-inf"))
        return logits


def pad(rows: list[torch.Tensor]) -> tuple[torch.Tensor, torch.Tensor]:
    """행동 수가 다른 (A_i, F) 텐서들을 (N, A_max, F)로 쌓고 (N, A_max) 마스크를 만듭니다.
    부족한 자리는 0으로 채우고 마스크는 False (미니배치 학습용)."""
    a_max = max(r.shape[0] for r in rows)
    f = rows[0].shape[1]
    x = torch.zeros(len(rows), a_max, f)
    mask = torch.zeros(len(rows), a_max, dtype=torch.bool)
    for i, r in enumerate(rows):
        x[i, : r.shape[0]] = r
        mask[i, : r.shape[0]] = True
    return x, mask
