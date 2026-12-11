"""결과 표를 쓰는 작은 도우미."""

from __future__ import annotations

import pandas as pd


def to_markdown(df: pd.DataFrame) -> str:
    """DataFrame을 Markdown 표로 바꿉니다. tabulate 같은 추가 패키지 없이 쓰려고 직접 구현.

    첫 열은 index(이름이 있으면 그 이름을 헤더로), 나머지는 DataFrame 열 그대로입니다.
    """
    cols = [df.index.name or ""] + list(df.columns)
    # 헤더 줄과 구분 줄 (|---|---|...)
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for row in df.itertuples():  # itertuples의 첫 값이 index
        lines.append("| " + " | ".join(str(v) for v in row) + " |")
    return "\n".join(lines)
