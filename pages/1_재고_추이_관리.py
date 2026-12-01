"""재고 추이 관리 대시보드."""
from datetime import timedelta
from io import BytesIO
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import inventory as inv
from core.ui import BLUE, GRAY, INK_2, ORANGE, STATUS, status_label, style

SAMPLE = Path(__file__).parents[1] / "sample_data" / "sample_수불부.xlsx"

st.set_page_config(page_title="재고 추이 관리", page_icon="📈", layout="wide")
st.title("📈 재고 추이 관리")


@st.cache_data
def load(file_bytes: bytes | None, sample_mtime: float = 0) -> inv.InventoryData:
    return inv.load_workbook(BytesIO(file_bytes) if file_bytes else SAMPLE)


# ---------------- 사이드바 ----------------
with st.sidebar:
    st.header("설정")
    up = st.file_uploader("수불부 엑셀 (.xlsx)", type=["xlsx"],
                          help="'수불부' 시트 필수, '기초재고'·'품목정보'·'입고예정' 시트는 선택")
    try:
        data = load(up.getvalue() if up else None, SAMPLE.stat().st_mtime)
    except ValueError as e:
        st.error(str(e))
        st.stop()
    if not up:
        st.info("샘플 데이터로 표시 중입니다.")

    last_day = data.ledger["일자"].max().date()
    as_of = st.date_input("기준일", value=last_day)
    months = st.select_slider("평균 소요량 기간", options=[3, 6, 12], value=3,
                              format_func=lambda m: f"최근 {m}개월")
    warn_days = st.number_input("'주의' 기준 (발주 필요일까지 남은 일수)", 1, 60, 14)

summary = inv.summarize(data, as_of, months, warn_days)

# ---------------- 요약 지표 ----------------
k1, k2, k3, k4 = st.columns(4)
k1.metric("관리 품목", f"{len(summary)}개")
k2.metric(f"{status_label('긴급')} 발주 시점 지남", f"{(summary['상태'] == '긴급').sum()}개")
k3.metric(f"{status_label('주의')} {warn_days}일 내 발주", f"{(summary['상태'] == '주의').sum()}개")
finite = summary.loc[summary["재고 개월"] != float("inf"), "재고 개월"]
k4.metric("평균 재고 개월", f"{finite.mean():.1f}개월" if len(finite) else "-")

# ---------------- 품목별 요약표 ----------------
st.subheader("품목별 현황")
st.caption(f"기준일 {as_of:%Y-%m-%d} · 월평균 소요량은 기준일 이전 완료된 {months}개월 평균 · "
           "입고 필요일 = 예상 재고(입고예정 반영)가 안전재고 아래로 내려가는 날 · "
           "발주 필요일 = 입고 필요일 − 리드타임")
view = summary.copy()
view["상태"] = view["상태"].map(status_label)
view = view[["상태"] + [c for c in view.columns if c != "상태"]].drop(columns=["단위"])
view["재고 개월"] = view["재고 개월"].replace(float("inf"), None)
st.dataframe(
    view, hide_index=True, width="stretch",
    column_config={
        "월평균 소요량": st.column_config.NumberColumn(format="localized"),
        "현재고": st.column_config.NumberColumn(format="localized"),
        "입고예정 수량": st.column_config.NumberColumn(format="localized"),
        "안전재고": st.column_config.NumberColumn(format="localized"),
        "재고 개월": st.column_config.NumberColumn(format="%.1f"),
        "입고 필요일": st.column_config.DateColumn(format="YYYY-MM-DD"),
        "발주 필요일": st.column_config.DateColumn(format="YYYY-MM-DD"),
    },
)

# ---------------- 재고 개월 막대 ----------------
st.subheader("품목별 재고 개월")
bar = summary[summary["재고 개월"] != float("inf")].sort_values("재고 개월")
fig = go.Figure()
for s in ("긴급", "주의", "정상"):
    part = bar[bar["상태"] == s]
    if part.empty:
        continue
    fig.add_bar(
        y=part["품목명"], x=part["재고 개월"], orientation="h", name=s,
        marker=dict(color=STATUS[s]["color"], cornerradius=4),
        text=[f"{v:.1f}개월" for v in part["재고 개월"]], textposition="outside",
        textfont=dict(color=INK_2),
        customdata=part[["현재고", "월평균 소요량", "단위"]].values,
        hovertemplate="<b>%{y}</b><br>재고 %{x:.1f}개월<br>"
                      "현재고 %{customdata[0]:,.0f} %{customdata[2]}<br>"
                      "월평균 소요 %{customdata[1]:,.0f} %{customdata[2]}<extra></extra>",
    )
style(fig, height=60 + 52 * len(bar))
fig.update_yaxes(categoryorder="array", categoryarray=bar["품목명"].tolist()[::-1], tickformat=None)
fig.update_xaxes(title="재고 개월", showgrid=True, gridcolor="#eeeeee")
st.plotly_chart(fig, width="stretch")

# ---------------- 품목 상세 ----------------
st.subheader("품목 상세")
label_map = dict(zip(summary["품목코드"], summary["품목코드"] + "  " + summary["품목명"]))
code = st.selectbox("품목 선택", summary["품목코드"], format_func=label_map.get)
row = summary.set_index("품목코드").loc[code]
unit = row["단위"]

c1, c2 = st.columns([3, 2])
with c1:
    hist = inv.stock_history(data, code)
    hist = hist[hist["일자"] <= pd.Timestamp(as_of)]
    ib = data.inbound[(data.inbound["품목코드"] == code) &
                      (data.inbound["입고예정일"] > pd.Timestamp(as_of))]
    proj = inv.project_stock(row["현재고"], row["월평균 소요량"] / inv.DAYS_PER_MONTH, as_of,
                             [(d.date(), float(q)) for d, q in zip(ib["입고예정일"], ib["수량"])],
                             horizon_days=120)
    f2 = go.Figure()
    f2.add_scatter(x=hist["일자"], y=hist["재고"], name="재고 (실적)", mode="lines",
                   line=dict(color=BLUE, width=2),
                   hovertemplate="%{x|%Y-%m-%d}<br>%{y:,.0f} " + unit + "<extra></extra>")
    f2.add_scatter(x=proj["일자"], y=proj["예상재고"].clip(lower=0), name="재고 (예상, 120일)",
                   mode="lines", line=dict(color=BLUE, width=2, dash="dot"),
                   hovertemplate="%{x|%Y-%m-%d}<br>%{y:,.0f} " + unit + "<extra></extra>")
    f2.add_hline(y=row["안전재고"], line=dict(color=GRAY, width=1.5, dash="dash"),
                 annotation_text=f"안전재고 {row['안전재고']:,.0f}", annotation_position="top left",
                 annotation_font_color=INK_2)
    for d, label, pos in ((row["발주 필요일"], "발주 필요일", "top left"),
                          (row["입고 필요일"], "입고 필요일", "bottom right")):
        if d is not None and pd.notna(d):
            f2.add_vline(x=pd.Timestamp(d).timestamp() * 1000, line=dict(color=ORANGE, width=1.5),
                         annotation_text=f"{label} {pd.Timestamp(d):%m/%d}",
                         annotation_position=pos, annotation_font_color=INK_2)
    st.markdown("**재고 추이와 예측**")
    style(f2, height=380, y_title=unit)
    f2.update_layout(legend=dict(y=-0.12, yanchor="top"))
    st.plotly_chart(f2, width="stretch")
with c2:
    mu = inv.monthly_usage(data.ledger, as_of)[code].tail(12)
    f3 = go.Figure()
    f3.add_bar(x=mu.index.astype(str), y=mu.values, name="월 소요량",
               marker=dict(color=BLUE, cornerradius=4),
               hovertemplate="%{x}<br>%{y:,.0f} " + unit + "<extra></extra>")
    f3.add_hline(y=row["월평균 소요량"], line=dict(color=ORANGE, width=2),
                 annotation_text=f"최근 {months}개월 평균 {row['월평균 소요량']:,.0f}",
                 annotation_position="top left", annotation_font_color=INK_2)
    st.markdown("**월별 소요량 (최근 12개월)**")
    style(f3, height=380, y_title=unit)
    f3.update_layout(showlegend=False)
    st.plotly_chart(f3, width="stretch")

d_order = row["발주 필요일"]
if row["상태"] == "긴급":
    st.error(f"{status_label('긴급')} 발주 필요일({d_order:%Y-%m-%d})이 지났습니다. "
             f"리드타임 {row['리드타임(일)']}일을 감안하면 바로 발주하거나 긴급 입고를 검토해야 합니다.")
elif row["상태"] == "주의":
    st.warning(f"{status_label('주의')} {(d_order - as_of).days}일 뒤({d_order:%Y-%m-%d})까지 발주해야 "
               f"입고 필요일({row['입고 필요일']:%Y-%m-%d})에 맞출 수 있습니다.")
else:
    st.success(f"{status_label('정상')} 현재고와 입고예정으로 "
               + (f"{row['입고 필요일']:%Y-%m-%d}까지 안전재고를 유지합니다."
                  if row["입고 필요일"] is not None else "1년 이상 버틸 수 있습니다."))

# ---------------- 다운로드 ----------------
buf = BytesIO()
with pd.ExcelWriter(buf, engine="openpyxl") as xw:
    summary.replace(float("inf"), None).to_excel(xw, sheet_name="품목별현황", index=False)
    inv.monthly_usage(data.ledger, as_of).rename(columns=label_map).to_excel(xw, sheet_name="월별소요량")
st.download_button("📥 결과 엑셀 다운로드", buf.getvalue(),
                   file_name=f"재고현황_{as_of:%Y%m%d}.xlsx",
                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
