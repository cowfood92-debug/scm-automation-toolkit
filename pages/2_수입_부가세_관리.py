"""수입 부가세 관리 (통관 월납 정리)."""
from datetime import date
from io import BytesIO
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core import import_tax as tx
from core.ui import BLUE, GRAY, INK_2, ORANGE, STATUS, style, won

ROOT = Path(__file__).parents[1] / "sample_data"
SAMPLE_DECL = ROOT / "sample_통관내역.xlsx"
SAMPLE_NOTICE = ROOT / "sample_월별납부고지목록.xlsx"
SAMPLE_AS_OF = date(2026, 12, 1)  # 샘플 데이터 기준일 (화면 캡처와 같게 고정)

st.set_page_config(page_title="수입 부가세 관리", page_icon="🧾", layout="wide")
st.title("🧾 수입 부가세 관리 (통관 월납 정리)")

RECON_ICON = {"일치": "🟢 일치", "고지 전": "⚪ 고지 전", "건별납부": "⚪ 건별납부",
              "금액 차이": "🔴 금액 차이", "고지 누락 확인": "🔴 고지 누락 확인", "목록 누락": "🟡 목록 누락"}


@st.cache_data
def load(decl_bytes, notice_bytes_list, sample_mtime: float = 0):
    decl = tx.load_declarations(BytesIO(decl_bytes) if decl_bytes else SAMPLE_DECL)
    if notice_bytes_list is None:
        notices = tx.load_notices([SAMPLE_NOTICE])
    else:
        notices = tx.load_notices([BytesIO(b) for b in notice_bytes_list])
    return decl, notices


# ---------------- 사이드바 ----------------
with st.sidebar:
    st.header("설정")
    up_decl = st.file_uploader("① 통관 내역 (필증 목록)", type=["xlsx"],
                               help="오더넘버·신고번호·신고일자·인도조건·USD·환율·운임·보험료·수입부가세")
    up_notice = st.file_uploader("② UNI-PASS 월별납부 개별고지목록", type=["xlsx"],
                                 accept_multiple_files=True,
                                 help="UNI-PASS에서 내려받은 엑셀 그대로. 여러 달 파일을 한 번에 올려도 됩니다.")
    using_sample = not up_decl
    try:
        decl, notices = load(up_decl.getvalue() if up_decl else None,
                             None if using_sample else [f.getvalue() for f in up_notice],
                             SAMPLE_DECL.stat().st_mtime)
    except ValueError as e:
        st.error(str(e))
        st.stop()
    if using_sample:
        st.info("샘플 데이터로 표시 중입니다.")
    as_of = st.date_input("기준일", value=SAMPLE_AS_OF if using_sample else date.today())
    limit = st.number_input("월별납부 한도 (원)", min_value=0, value=600_000_000,
                            step=50_000_000, format="%d")
    st.caption(f"= {won(limit)}")

rec = tx.reconcile(decl, notices, as_of)
cur_month = as_of.strftime("%Y-%m")
usage = tx.limit_usage(rec, limit)
cur_usage = usage[usage["월"] == cur_month]
need_check = rec[rec["대사"].isin(["금액 차이", "고지 누락 확인", "목록 누락"]) | (rec["검산"] == "차이")]

# ---------------- 요약 지표 ----------------
this_month = rec[rec["납부월"] == cur_month]
k1, k2, k3, k4 = st.columns(4)
k1.metric(f"{as_of.month}월 납부 예정 세액", won(this_month["세액합계"].sum()),
          help=f"{cur_month} 고지분 (고지 전 건 포함). 수리일 + 15일이 이번 달인 건")
k2.metric("납부기한", f"{this_month['납부기한'].max():%m/%d} (D-{(this_month['납부기한'].max() - as_of).days})"
          if len(this_month) else "-")
if len(cur_usage):
    k3.metric("이번 달 한도 사용률 (잔액 기준)", f"{cur_usage['잔액 사용률'].iloc[0]:.0%}",
              help="이번 달 중 미납 잔액 최고치 ÷ 한도")
else:
    k3.metric("이번 달 한도 사용률", "-")
k4.metric("확인 필요", f"{len(need_check)}건", help="검산 차이 + 고지 대사 불일치")

# ---------------- 확인 필요 ----------------
if len(need_check):
    st.subheader("⚠️ 확인 필요")
    reason = []
    for _, r in need_check.iterrows():
        msgs = []
        if r["검산"] == "차이":
            msgs.append(f"검산 {int(r['검산 차이']):+,}원")
        if r["조건 확인"]:
            msgs.append(r["조건 확인"])
        if r["대사"] in ("금액 차이", "고지 누락 확인", "목록 누락"):
            msgs.append(r["대사"])
        reason.append(" · ".join(msgs))
    show = need_check.assign(사유=reason).fillna({"오더넘버": "(목록에 없음)", "인도조건": "-"})[
        ["사유", "오더넘버", "신고번호", "신고일자", "인도조건", "운임(KRW)", "수입부가세",
         "부가세(계산)", "고지 부가세", "납부기한"]]
    st.dataframe(show, hide_index=True, width="stretch", column_config={
        c: st.column_config.NumberColumn(format="localized")
        for c in ("운임(KRW)", "수입부가세", "부가세(계산)", "고지 부가세")})

# ---------------- 다가오는 납부 ----------------
st.subheader("다가오는 납부 (45일)")
up = tx.upcoming(rec, as_of)
if up.empty:
    st.write("기준일부터 45일 안에 납부기한이 있는 건이 없습니다.")
else:
    st.dataframe(up, hide_index=True, width="stretch", column_config={
        "부가세": st.column_config.NumberColumn(format="localized"),
        "세액합계": st.column_config.NumberColumn(format="localized")})

# ---------------- 월별 집계 ----------------
st.subheader("월별 관세·부가세")
ms = tx.monthly_summary(rec)
fig = go.Figure()
fig.add_bar(x=ms["납부월"], y=ms["부가세"] / 1e8, name="부가세",
            marker=dict(color=BLUE, cornerradius=4), customdata=ms["부가세"],
            hovertemplate="%{x}<br>부가세 %{customdata:,.0f}원<extra></extra>")
if ms["관세"].sum() > 0:
    fig.add_bar(x=ms["납부월"], y=ms["관세"] / 1e8, name="관세", marker=dict(color=ORANGE, cornerradius=4),
                customdata=ms["관세"], hovertemplate="%{x}<br>관세 %{customdata:,.0f}원<extra></extra>")
    fig.update_layout(barmode="stack")
for _, r in ms.iterrows():
    fig.add_annotation(x=r["납부월"], y=r["세액합계"] / 1e8, text=f"{r['세액합계'] / 1e8:.2f}",
                       showarrow=False, yshift=10, font=dict(size=11, color=INK_2))
style(fig, height=340, y_title="억원")
fig.update_xaxes(dtick="M1", tickformat="%y.%m")
fig.update_yaxes(tickformat=".1f")
fig.update_layout(showlegend=bool(ms["관세"].sum() > 0),
                  title=dict(text="납부월별 세액 (수리일 + 15일 기준 고지월)", font=dict(size=14)))
st.plotly_chart(fig, width="stretch")
with st.expander("월별 집계표"):
    st.dataframe(ms, hide_index=True, width="stretch", column_config={
        c: st.column_config.NumberColumn(format="localized")
        for c in ("관세", "부가세", "세액합계", "고지 부가세")})

# ---------------- 한도 ----------------
st.subheader("월별납부 한도 사용률")
st.caption("월말에 이번 달 묶음을 내기 전에 다음 달 묶음(16일 이후 수리분)이 이미 쌓이므로, "
           "**미납 잔액 최고치**가 한도보다 커지는지 봐야 합니다. 한도를 넘은 뒤 신고 건은 건별납부(15일)로 내야 합니다.")
bal = tx.outstanding_balance(rec)
bal = bal[pd.to_datetime(bal["일자"]) >= pd.Timestamp(ms["납부월"].min() + "-01")]
f2 = go.Figure()
f2.add_scatter(x=bal["일자"], y=bal["미납잔액"] / 1e8, name="미납 잔액", mode="lines",
               line=dict(color=BLUE, width=2, shape="hv"), customdata=bal["미납잔액"],
               hovertemplate="%{x|%Y-%m-%d}<br>미납 잔액 %{customdata:,.0f}원<extra></extra>")
f2.add_hline(y=limit / 1e8, line=dict(color=STATUS["긴급"]["color"], width=1.5, dash="dash"),
             annotation_text=f"한도 {won(limit)}", annotation_position="top left",
             annotation_font_color=INK_2)
f2.add_vline(x=pd.Timestamp(as_of).timestamp() * 1000, line=dict(color=GRAY, width=1),
             annotation_text="기준일", annotation_font_color=INK_2)
style(f2, height=320, y_title="억원")
f2.update_yaxes(tickformat=".1f")
f2.update_layout(showlegend=False)
st.plotly_chart(f2, width="stretch")

st.dataframe(usage[["월", "월납 고지액", "고지액 사용률", "최고 미납잔액", "최고잔액일", "잔액 사용률"]],
             hide_index=True, width="stretch", column_config={
                 "월납 고지액": st.column_config.NumberColumn(format="localized"),
                 "최고 미납잔액": st.column_config.NumberColumn(format="localized"),
                 "고지액 사용률": st.column_config.ProgressColumn(format="percent", min_value=0, max_value=1.5),
                 "잔액 사용률": st.column_config.ProgressColumn(format="percent", min_value=0, max_value=1.5),
             })
br = tx.limit_breach(rec, limit)
if br.empty:
    st.success(f"{STATUS['정상']['icon']} 미납 잔액이 한도를 넘은 날이 없습니다.")
else:
    st.error(f"{STATUS['긴급']['icon']} 미납 잔액이 한도를 넘은 구간 {len(br)}번")
    st.dataframe(br, hide_index=True, width="stretch", column_config={
        "미납잔액": st.column_config.NumberColumn(format="localized"),
        "초과액": st.column_config.NumberColumn(format="localized")})

# ---------------- 전체 내역 ----------------
st.subheader("통관 월납 정리표")
months = sorted(rec["납부월"].unique(), reverse=True)
sel = st.selectbox("납부월", months, index=months.index(cur_month) if cur_month in months else 0)
table = rec[rec["납부월"] == sel].copy()
table["대사"] = table["대사"].map(RECON_ICON)
cols = ["대사", "검산", "오더넘버", "HBL", "신고번호", "신고일자", "세관", "인도조건", "결제금액(USD)", "환율",
        "보험료(KRW)", "운임(KRW)", "수입부가세", "고지 부가세", "납부(고지)번호", "납부기한", "통관주차", "적요"]
st.dataframe(table[[c for c in cols if c in table]], hide_index=True, width="stretch",
             column_config={
                 "결제금액(USD)": st.column_config.NumberColumn(format="%.2f"),
                 "환율": st.column_config.NumberColumn(format="%.2f"),
                 **{c: st.column_config.NumberColumn(format="localized")
                    for c in ("보험료(KRW)", "운임(KRW)", "수입부가세", "고지 부가세")}})
st.caption(f"{sel} 합계: {len(table)}건 · 부가세 {table['수입부가세'].sum():,}원 · "
           f"고지 {int(table['고지 부가세'].fillna(0).sum()):,}원")

buf = BytesIO()
with pd.ExcelWriter(buf, engine="openpyxl") as xw:
    rec[rec["납부월"] == sel].to_excel(xw, sheet_name=f"월납정리_{sel}", index=False)
    rec.to_excel(xw, sheet_name="전체", index=False)
    ms.to_excel(xw, sheet_name="월별집계", index=False)
    usage.to_excel(xw, sheet_name="한도사용률", index=False)
st.download_button("📥 월납 정리 엑셀 다운로드", buf.getvalue(), file_name=f"통관월납정리_{sel}.xlsx",
                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
