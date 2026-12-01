"""두 화면이 같이 쓰는 색상과 차트 스타일."""
from __future__ import annotations

import plotly.graph_objects as go

# 차트 색 (색약에서도 구분되도록 검증된 순서로 고정)
BLUE = "#257de0"
ORANGE = "#f47230"
AQUA = "#00b894"
GRAY = "#9c9c9c"
INK = "#191919"
INK_2 = "#666666"

# 상태 색은 상태 표시에만 쓴다 (항상 아이콘 + 글자와 같이)
STATUS = {
    "긴급": {"color": "#dc3c3d", "icon": "🔴"},
    "주의": {"color": "#fbb315", "icon": "🟡"},
    "정상": {"color": "#0aac23", "icon": "🟢"},
}


def status_label(s: str) -> str:
    return f"{STATUS[s]['icon']} {s}" if s in STATUS else s


def style(fig: go.Figure, height: int = 360, y_title: str | None = None) -> go.Figure:
    fig.update_layout(
        height=height, margin=dict(l=8, r=8, t=36, b=8),
        plot_bgcolor="#ffffff", paper_bgcolor="#ffffff",
        font=dict(family="Pretendard, Noto Sans KR, sans-serif", color=INK_2, size=13),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, title=None),
        hoverlabel=dict(bgcolor="#ffffff", font_color=INK),
        bargap=0.35,
    )
    fig.update_xaxes(showgrid=False, linecolor="#dddddd", ticks="")
    fig.update_yaxes(gridcolor="#eeeeee", zeroline=False, title=y_title, tickformat=",")
    return fig


def won(v: float) -> str:
    """금액을 '1,234만원' / '1.2억원' 식으로 짧게."""
    v = float(v)
    if abs(v) >= 1e8:
        return f"{v / 1e8:,.2f}억원"
    if abs(v) >= 1e4:
        return f"{v / 1e4:,.0f}만원"
    return f"{v:,.0f}원"
