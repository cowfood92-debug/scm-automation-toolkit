"""월별 수입 현황 (반입계획서 기준)."""
from datetime import date
from io import BytesIO
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import import_status as ims
from core.ui import AQUA, BLUE, INK_2, ORANGE, style

SAMPLE = Path(__file__).parents[1] / "sample_data" / "sample_반입계획서.xlsx"
SAMPLE_AS_OF = date(2026, 12, 1)
SUP_COLORS = [BLUE, ORANGE, AQUA, "#f2a600", "#ee7fac", "#008a17"]  # 공급사 순서대로 고정

st.set_page_config(page_title="월별 수입 현황", page_icon="🚢", layout="wide")
st.title("월별 수입 현황 (반입계획서 기준)")


@st.cache_data
def load(file_bytes: bytes | None, sample_mtime: float = 0) -> pd.DataFrame:
    return ims.load_plan(BytesIO(file_bytes) if file_bytes else SAMPLE)


# ---------------- 사이드바 ----------------
with st.sidebar:
    st.header("설정")
    up = st.file_uploader("반입계획서 엑셀 (.xlsx)", type=["xlsx"],
                          help="공급사별 시트(예: '반입계획서(A사)'). 헤더에 Lot, 선적일, 입항일, ROLL, 중량, 금액, 통관이 있으면 됩니다.")
    try:
        raw = load(up.getvalue() if up else None, SAMPLE.stat().st_mtime)
    except ValueError as e:
        st.error(str(e))
        st.stop()
    if not up:
        st.info("샘플 데이터로 표시 중입니다.")
    as_of = st.date_input("기준일", value=SAMPLE_AS_OF if not up else date.today())
    suppliers_all = sorted(raw["공급사"].unique())
    suppliers = st.multiselect("공급사", suppliers_all, default=suppliers_all)

df = ims.enrich(raw, as_of)
df = df[df["공급사"].isin(suppliers)]
color = {s: SUP_COLORS[i % len(SUP_COLORS)] for i, s in enumerate(suppliers_all)}

months_all = sorted(set(df["선적월"].dropna()) | set(df["입항월"].dropna()) | set(df["통관월"].dropna()))
if not months_all:
    st.warning("날짜가 있는 Lot이 없습니다.")
    st.stop()
cur = as_of.strftime("%Y-%m")
default_end = cur if cur in months_all else months_all[-1]
start_idx = max(0, months_all.index(default_end) - 11)
with st.sidebar:
    m_from, m_to = st.select_slider("기간", options=months_all, value=(months_all[start_idx], months_all[-1]))
in_range = [m for m in months_all if m_from <= m <= m_to]

# ---------------- 요약 지표 ----------------
year = as_of.year
k1, k2, k3, k4 = st.columns(4)
ytd = df[df["통관월"].fillna("").str.startswith(str(year))]
k1.metric(f"{year}년 통관 누계 ({len(ytd)} Lot)", f"{ytd['중량(톤)'].sum():,.0f}톤")
prev = (pd.Period(as_of, "M") - 1).strftime("%Y-%m")
last_m = df[df["통관월"] == prev]
k2.metric(f"전월({int(prev[5:])}월) 통관 ({len(last_m)} Lot)", f"{last_m['중량(톤)'].sum():,.0f}톤")
moving = df[df["상태"] == "운송 중"]
k3.metric(f"운송 중 ({len(moving)} Lot)", f"{moving['중량(톤)'].sum():,.0f}톤", help="선적은 했고 아직 입항 전인 Lot")
waiting = df[df["상태"] == "통관 대기"]
k4.metric("입항 후 통관 대기", f"{len(waiting)} Lot", help="입항일은 지났는데 통관일이 비어 있는 Lot")

# ---------------- 선적월 + 입항월 ----------------
st.subheader("월별 선적과 입항 (중량)")
st.caption("선적월은 공급사에서 실은 달이고 입항월은 국내에 도착한 달입니다. 해상 운송 기간만큼 두 막대가 어긋납니다.")
ov = ims.monthly_overview(df)
ov = ov[ov["월"].isin(in_range)]
fig = go.Figure()
fig.add_bar(x=ov["월"], y=ov["선적(톤)"], name="선적", marker=dict(color=BLUE, cornerradius=4),
            customdata=ov["선적 Lot"], hovertemplate="%{x} 선적<br>%{y:,.0f}톤 (%{customdata} Lot)<extra></extra>")
fig.add_bar(x=ov["월"], y=ov["입항(톤)"], name="입항", marker=dict(color=ORANGE, cornerradius=4),
            customdata=ov["입항 Lot"], hovertemplate="%{x} 입항<br>%{y:,.0f}톤 (%{customdata} Lot)<extra></extra>")
style(fig, height=340, y_title="톤")
fig.update_layout(barmode="group", bargap=0.3, bargroupgap=0.08)
st.plotly_chart(fig, width="stretch")

# ---------------- 월별 통관 ----------------
st.subheader("월별 통관 실적")
cl = ims.monthly(df, "통관월")
cl = cl[cl["월"].isin(in_range)]
f2 = go.Figure()
for s in suppliers:
    part = cl[cl["공급사"] == s]
    f2.add_bar(x=part["월"], y=part["중량(톤)"], name=s, marker=dict(color=color[s]),
               customdata=part[["Lot", "금액(USD)"]].values,
               hovertemplate=f"{s}<br>%{{x}}<br>%{{y:,.0f}}톤 (%{{customdata[0]}} Lot)<br>"
                             "$%{customdata[1]:,.0f}<extra></extra>")
tot = cl.groupby("월")[["중량(톤)", "Lot"]].sum().reset_index()
for _, r in tot.iterrows():
    f2.add_annotation(x=r["월"], y=r["중량(톤)"], text=f"{r['Lot']} Lot", showarrow=False, yshift=10,
                      font=dict(size=11, color=INK_2))
style(f2, height=340, y_title="톤")
f2.update_layout(barmode="stack", legend=dict(traceorder="normal"))
f2.update_traces(marker_line=dict(color="#ffffff", width=1))
st.plotly_chart(f2, width="stretch")

with st.expander("월별 요약표 (선적, 입항, 통관)", expanded=False):
    st.dataframe(ov, hide_index=True, width="stretch", column_config={
        **{c: st.column_config.NumberColumn(format="%.1f") for c in ("선적(톤)", "입항(톤)", "통관(톤)")},
        "통관 금액(USD)": st.column_config.NumberColumn(format="localized")})

# ---------------- 리드타임 ----------------
st.subheader("공급사별 리드타임")
st.caption("선적일과 입항일, 통관일이 모두 있고 날짜 오류가 없는 Lot만 계산했습니다.")
st.dataframe(ims.lead_times(df), hide_index=True, width="stretch")

# ---------------- 진행 중 Lot ----------------
st.subheader("진행 중인 Lot")
c1, c2 = st.columns(2)
cols = ["공급사", "Lot", "선적일", "입항일", "ROLL", "중량(톤)"]
with c1:
    st.markdown(f"운송 중 ({len(moving)} Lot)")
    st.dataframe(moving.sort_values("입항일")[cols], hide_index=True, width="stretch",
                 column_config={"중량(톤)": st.column_config.NumberColumn(format="%.1f")})
with c2:
    st.markdown(f"입항 후 통관 대기 ({len(waiting)} Lot)")
    w = waiting.assign(경과일=[(as_of - d).days for d in waiting["입항일"]]).sort_values("경과일", ascending=False)
    st.dataframe(w[cols + ["경과일"]], hide_index=True, width="stretch",
                 column_config={"중량(톤)": st.column_config.NumberColumn(format="%.1f")})

bad = df[df["날짜 확인"] != ""]
if len(bad):
    st.warning(f"날짜를 확인해야 할 Lot이 {len(bad)}건 있습니다. 연도를 잘못 적었을 수 있습니다.")
    st.dataframe(bad[["공급사", "Lot", "선적일", "입항일", "통관일", "날짜 확인"]], hide_index=True, width="stretch")

# ---------------- 다운로드 ----------------
buf = BytesIO()
with pd.ExcelWriter(buf, engine="openpyxl") as xw:
    ims.monthly_overview(df).to_excel(xw, sheet_name="월별요약", index=False)
    ims.monthly(df, "통관월").to_excel(xw, sheet_name="월별통관_공급사별", index=False)
    ims.lead_times(df).to_excel(xw, sheet_name="리드타임", index=False)
    df.to_excel(xw, sheet_name="Lot목록", index=False)
st.download_button("수입 현황 엑셀 다운로드", buf.getvalue(), file_name=f"월별수입현황_{as_of:%Y%m%d}.xlsx",
                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
