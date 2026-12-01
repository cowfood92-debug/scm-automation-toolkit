"""통관 월납 정리 (수입 부가세 관리) - 계산 로직.

실제 업무 흐름을 그대로 옮겼다.
  1) 통관 내역(수입신고필증에서 옮겨 적은 목록)으로 부가세를 검산한다.
       과세표준 = 결제금액(USD) × 과세환율 + 보험료 + 운임 + 관세
       부가세   = 과세표준 × 10%, 10원 미만 절사
  2) UNI-PASS '월별납부 개별고지목록'과 신고번호로 대사한다.
  3) 고지 전인 건은 납부기한과 들어갈 고지월을 예측한다.
  4) 월별 관세·부가세를 집계하고 월납 한도 사용률을 본다.
  5) 전표 적요 문구를 만든다.

[납부기한 규칙 - 관세법 기준, 단순화]
  * 건별납부: 수리일부터 15일 이내 (관세법 제9조 제1항 제1호)
  * 월별납부: 위 기한이 속하는 달의 말일 (관세법 제9조 제3항)
  * 기한이 토·일요일, 공휴일(대체공휴일 포함), 근로자의 날이면 그 다음 날 (관세법 제8조 제3항)
  예) 9월 말일 납부분 = 8/17 ~ 9/15 수리분
  ※ 실무 참고용 도구이며, 실제 기한은 UNI-PASS 고지 내역을 기준으로 확인할 것.
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from functools import lru_cache

import holidays
import pandas as pd

VAT_RATE = 0.10
PAY_BY_CASE = "건별납부"
PAY_MONTHLY = "월별납부"

# 통관 내역(필증 목록) 필수 열
DECL_COLS = ["오더넘버", "신고번호", "신고일자", "인도조건", "결제금액(USD)", "환율",
             "운임(KRW)", "보험료(KRW)", "수입부가세"]
# UNI-PASS 월별납부 개별고지목록에서 쓰는 열
NOTICE_COLS = ["납부(고지)번호", "신고번호", "수입신고일자", "고지일자", "납부기한",
               "부가세과세과표", "관세", "부가가치세", "고지금액"]

# 인도조건별로 '운임을 따로 더해야 하는지'
#  - E/F조건(EXW·FCA·FOB 등): 운임이 물품가에 없음 → 운임 더해야 함
#  - C/D조건(CFR·CPT·CIF·CIP·DAP·DPU·DDP): 운임이 물품가에 포함 → 보통 0
FREIGHT_REQUIRED = {"EXW", "FCA", "FAS", "FOB"}
FREIGHT_INCLUDED = {"CFR", "CPT", "CIF", "CIP", "DAP", "DPU", "DDP"}


# ---------------------------------------------------------------- 날짜
@lru_cache(maxsize=None)
def _kr_holidays(year: int) -> frozenset[date]:
    days = set(holidays.KR(years=year).keys())
    days.add(date(year, 5, 1))  # 근로자의 날
    return frozenset(days)


def is_non_business_day(d: date) -> bool:
    return d.weekday() >= 5 or d in _kr_holidays(d.year)


def next_business_day(d: date) -> date:
    while is_non_business_day(d):
        d += timedelta(days=1)
    return d


def month_end(d: date) -> date:
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def due_date(accepted: date, method: str = PAY_MONTHLY) -> date:
    """수리일과 납부방식으로 납부기한을 구한다."""
    base = accepted + timedelta(days=15)
    if method == PAY_MONTHLY:
        return next_business_day(month_end(base))
    return next_business_day(base)


def pay_month(accepted: date) -> str:
    """월별납부 묶음(고지월). 말일이 주말이라 기한이 다음 달 초로 밀려도 원래 달로 본다."""
    return (accepted + timedelta(days=15)).strftime("%Y-%m")


# ---------------------------------------------------------------- 읽기
def _to_date(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s).dt.date


def _to_money(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s.astype(str).str.replace(",", "").str.strip(),
                         errors="coerce").fillna(0)


def load_declarations(file) -> pd.DataFrame:
    df = pd.read_excel(file, sheet_name=0)
    missing = [c for c in DECL_COLS if c not in df.columns]
    if missing:
        raise ValueError(f"통관 내역에 필요한 열이 없습니다: {missing}")
    df = df.dropna(subset=["신고번호"]).copy()
    df["신고번호"] = df["신고번호"].astype(str).str.strip()
    df["신고일자"] = _to_date(df["신고일자"])
    df["인도조건"] = df["인도조건"].astype(str).str.upper().str.strip()
    df["결제금액(USD)"] = _to_money(df["결제금액(USD)"]).astype(float)
    df["환율"] = _to_money(df["환율"]).astype(float)
    for c in ("운임(KRW)", "보험료(KRW)", "수입부가세"):
        df[c] = _to_money(df[c]).astype("int64")
    df["관세"] = _to_money(df["관세"]).astype("int64") if "관세" in df else 0
    if "납부방식" not in df:
        df["납부방식"] = PAY_MONTHLY
    df["납부방식"] = df["납부방식"].fillna(PAY_MONTHLY)
    return df.reset_index(drop=True)


def load_notices(files) -> pd.DataFrame:
    """UNI-PASS 월별납부 개별고지목록(엑셀) 여러 개를 합친다."""
    frames = []
    for f in files:
        df = pd.read_excel(f, sheet_name=0, dtype={"납부(고지)번호": str, "신고번호": str})
        missing = [c for c in NOTICE_COLS if c not in df.columns]
        if missing:
            raise ValueError(f"고지목록에 필요한 열이 없습니다: {missing}")
        frames.append(df[NOTICE_COLS])
    if not frames:
        return pd.DataFrame(columns=NOTICE_COLS)
    n = pd.concat(frames, ignore_index=True).drop_duplicates("납부(고지)번호")
    n["신고번호"] = n["신고번호"].str.strip()
    for c in ("수입신고일자", "고지일자", "납부기한"):
        n[c] = _to_date(n[c])
    for c in ("부가세과세과표", "관세", "부가가치세", "고지금액"):
        n[c] = _to_money(n[c]).astype("int64")
    return n


# ---------------------------------------------------------------- 1) 검산
def calc_vat(usd: float, rate: float, insurance: int, freight: int, duty: int = 0) -> tuple[int, int]:
    """(과세표준, 부가세). 과세표준은 원 미만 절사, 부가세는 10원 미만 절사."""
    base = int(usd * rate + insurance + freight + duty)
    vat = int(base * VAT_RATE) // 10 * 10
    return base, vat


def incoterm_note(term: str, freight: int) -> str:
    if term in FREIGHT_REQUIRED and freight == 0:
        return f"{term}인데 운임 0 (누락 확인)"
    if term in FREIGHT_INCLUDED and freight > 0:
        return f"{term}인데 운임 있음 (서차지 등 확인)"
    if term not in FREIGHT_REQUIRED | FREIGHT_INCLUDED:
        return f"인도조건 '{term}' 확인"
    return ""


def memo(r) -> str:
    """전표 적요. 예) A26-001-500 통관부가세 월납 [$1,234.56 * 1,400.00 + 20,000 + 3,000,000 ] * 10%"""
    parts = f"${r['결제금액(USD)']:,.2f} * {r['환율']:,.2f}"
    if r["보험료(KRW)"] or r["운임(KRW)"]:
        parts += f" + {r['보험료(KRW)']:,} + {r['운임(KRW)']:,}"
    if r["관세"]:
        parts += f" + {r['관세']:,}"
    kind = "월납" if r["납부방식"] == PAY_MONTHLY else "건별"
    return f"{r['오더넘버']} 통관부가세 {kind} [{parts} ] * 10%"


def verify(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    calc = [calc_vat(u, x, i, f, d) for u, x, i, f, d in
            zip(out["결제금액(USD)"], out["환율"], out["보험료(KRW)"], out["운임(KRW)"], out["관세"])]
    out["과세표준(계산)"] = [b for b, _ in calc]
    out["부가세(계산)"] = [v for _, v in calc]
    out["검산 차이"] = out["수입부가세"] - out["부가세(계산)"]
    out["검산"] = out["검산 차이"].eq(0).map({True: "동일", False: "차이"})
    out["조건 확인"] = [incoterm_note(t, f) for t, f in zip(out["인도조건"], out["운임(KRW)"])]
    out["적요"] = out.apply(memo, axis=1)
    return out


# ---------------------------------------------------------------- 2) 대사
def reconcile(decl: pd.DataFrame, notices: pd.DataFrame, as_of: date) -> pd.DataFrame:
    """통관 내역 ↔ 고지목록 대사.

    대사 결과
      일치          : 고지 부가세 = 필증 부가세
      금액 차이     : 둘 다 있는데 금액이 다름
      고지 전       : 아직 고지일 전 (다음 고지에 들어갈 예정)
      고지 누락 확인 : 이미 나왔어야 할 고지에 없음 (건별납부 처리됐는지 등 확인)
      목록 누락     : 고지에는 있는데 내 통관 내역에 없음 (특송·샘플 건 등)
    """
    v = verify(decl)
    n = notices.rename(columns={"관세": "고지 관세", "부가가치세": "고지 부가세"})
    m = v.merge(n, on="신고번호", how="outer", indicator=True)

    # 고지목록에만 있는 건은 고지 쪽 값으로 채운다
    only_n = m["_merge"] == "right_only"
    m.loc[only_n, "신고일자"] = m.loc[only_n, "수입신고일자"]
    m.loc[only_n, "납부방식"] = PAY_MONTHLY
    m["관세"] = m["관세"].fillna(m["고지 관세"]).fillna(0).astype("int64")
    m["수입부가세"] = m["수입부가세"].fillna(m["고지 부가세"]).fillna(0).astype("int64")

    m["예상 납부기한"] = [due_date(d, p) for d, p in zip(m["신고일자"], m["납부방식"])]
    m["납부기한"] = m["납부기한"].where(m["납부기한"].notna(), m["예상 납부기한"])
    m["납부월"] = [pay_month(d) if p == PAY_MONTHLY else due.strftime("%Y-%m")
                   for d, p, due in zip(m["신고일자"], m["납부방식"], m["납부기한"])]
    # 고지일 = 고지월 16일 무렵 (실제 고지가 있으면 그 날짜)
    exp_notice = [next_business_day(date(int(pm[:4]), int(pm[5:]), 16)) for pm in m["납부월"]]
    m["고지일자"] = m["고지일자"].where(m["고지일자"].notna(), pd.Series(exp_notice, index=m.index))

    def status(r) -> str:
        if r["_merge"] == "right_only":
            return "목록 누락"
        if r["_merge"] == "both":
            return "일치" if r["고지 부가세"] == r["수입부가세"] else "금액 차이"
        if r["납부방식"] != PAY_MONTHLY:
            return "건별납부"
        return "고지 전" if r["고지일자"] > as_of else "고지 누락 확인"

    m["대사"] = m.apply(status, axis=1)
    m["조건 확인"] = m["조건 확인"].fillna("")
    m["검산"] = m["검산"].fillna("-")  # 목록 누락 건은 검산할 원자료가 없음
    m["세액합계"] = m["관세"] + m["수입부가세"]
    m["D-day"] = [(d - as_of).days for d in m["납부기한"]]
    m["납부 완료"] = m["납부기한"] < as_of
    keep = ["대사", "검산", "조건 확인", "오더넘버", "HBL", "신고번호", "신고일자", "세관", "인도조건",
            "결제금액(USD)", "환율", "보험료(KRW)", "운임(KRW)", "관세", "수입부가세", "부가세(계산)",
            "검산 차이", "고지 부가세", "납부(고지)번호", "고지일자", "납부기한", "납부월", "D-day",
            "납부방식", "납부 완료", "세액합계", "통관주차", "적요"]
    m = m[[c for c in keep if c in m.columns]]
    return m.sort_values(["신고일자", "신고번호"]).reset_index(drop=True)


# ---------------------------------------------------------------- 3) 집계·한도
def monthly_summary(rec: pd.DataFrame) -> pd.DataFrame:
    g = rec.groupby("납부월").agg(
        건수=("신고번호", "count"), 관세=("관세", "sum"), 부가세=("수입부가세", "sum"),
        세액합계=("세액합계", "sum"), 납부기한=("납부기한", "max"))
    noticed = rec[rec["납부(고지)번호"].notna()].groupby("납부월")["고지 부가세"].sum()
    g["고지 부가세"] = noticed.reindex(g.index).fillna(0).astype("int64")
    return g.sort_index().reset_index()


def outstanding_balance(rec: pd.DataFrame) -> pd.DataFrame:
    """월별납부 미납 잔액의 일별 추이.

    수리일에 세액이 쌓이고 납부기한(월말)에 그 달 묶음이 빠진다.
    이번 달 묶음을 내기 전에 다음 달 묶음(16일 이후 수리분)이 쌓이므로
    월말 직전에 잔액이 가장 커진다.
    """
    m = rec[rec["납부방식"] == PAY_MONTHLY]
    if m.empty:
        return pd.DataFrame(columns=["일자", "미납잔액"])
    plus = m.groupby("신고일자")["세액합계"].sum()
    minus = m.groupby("납부기한")["세액합계"].sum()
    days = pd.date_range(min(plus.index), max(minus.index)).date
    flow = pd.Series(0, index=days, dtype="int64").add(plus, fill_value=0).sub(minus, fill_value=0)
    bal = flow.cumsum().astype("int64")
    return pd.DataFrame({"일자": bal.index, "미납잔액": bal.values})


def limit_usage(rec: pd.DataFrame, limit: int) -> pd.DataFrame:
    """월별 한도 사용률 두 가지.
    - 고지액 기준: 그 달 월납 고지액 ÷ 한도
    - 잔액 기준  : 그 달 중 미납 잔액 최고치 ÷ 한도 (실제 담보 한도와 비교할 값)
    """
    bal = outstanding_balance(rec)
    m = rec[rec["납부방식"] == PAY_MONTHLY]
    billed = m.groupby("납부월")["세액합계"].sum()
    if bal.empty:
        return pd.DataFrame()
    bal["월"] = pd.to_datetime(bal["일자"]).dt.strftime("%Y-%m")
    idx = bal.groupby("월")["미납잔액"].idxmax()
    peak = bal.loc[idx].set_index("월").rename(columns={"미납잔액": "최고 미납잔액", "일자": "최고잔액일"})
    out = pd.DataFrame({"월납 고지액": billed}).join(peak, how="outer")
    out["월납 고지액"] = out["월납 고지액"].fillna(0).astype("int64")
    out["최고 미납잔액"] = out["최고 미납잔액"].fillna(0).astype("int64")
    out = out[out.index >= billed.index.min()]  # 첫 고지월 이전(데이터 시작 전 잔액)은 제외
    out["한도"] = limit
    out["고지액 사용률"] = out["월납 고지액"] / limit if limit else 0.0
    out["잔액 사용률"] = out["최고 미납잔액"] / limit if limit else 0.0
    out.index.name = "월"
    return out.reset_index()


def limit_breach(rec: pd.DataFrame, limit: int) -> pd.DataFrame:
    """미납 잔액이 한도를 처음 넘는 날과 그날 수리된 건.
    한도를 넘은 뒤 신고 건은 월별납부가 안 되고 건별납부(15일 이내)로 내야 한다."""
    bal = outstanding_balance(rec)
    if bal.empty:
        return pd.DataFrame()
    over = bal["미납잔액"] > limit
    starts = bal[over & ~over.shift(1, fill_value=False)]
    m = rec[rec["납부방식"] == PAY_MONTHLY]
    rows = []
    for d, v in zip(starts["일자"], starts["미납잔액"]):
        orders = m.loc[m["신고일자"] == d, "오더넘버"].fillna("(목록 누락)").tolist()
        rows.append({"초과 시작일": d, "미납잔액": int(v), "초과액": int(v - limit),
                     "그날 통관 건": ", ".join(orders)})
    return pd.DataFrame(rows)


def upcoming(rec: pd.DataFrame, as_of: date, days: int = 45) -> pd.DataFrame:
    win = rec[(rec["납부기한"] >= as_of) & (rec["납부기한"] <= as_of + timedelta(days=days))]
    g = win.groupby(["납부기한", "납부방식"]).agg(
        건수=("신고번호", "count"), 부가세=("수입부가세", "sum"), 세액합계=("세액합계", "sum"),
        고지=("납부(고지)번호", lambda s: f"{s.notna().sum()}/{len(s)}건 고지")).reset_index()
    g["D-day"] = [(d - as_of).days for d in g["납부기한"]]
    return g.sort_values("납부기한").reset_index(drop=True)
