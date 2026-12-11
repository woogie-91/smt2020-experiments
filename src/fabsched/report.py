"""Small helpers for writing result tables."""

from __future__ import annotations

import pandas as pd


def to_markdown(df: pd.DataFrame) -> str:
    """Markdown table writer, so results need no extra package."""
    cols = [df.index.name or ""] + list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for row in df.itertuples():
        lines.append("| " + " | ".join(str(v) for v in row) + " |")
    return "\n".join(lines)
