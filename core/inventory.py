"""재고 추이 관리 - 계산 로직.

수불부(입·출고 원장) 엑셀을 읽어서 품목별로
  - 월별 소요량(출고량)
  - 현재고
  - 재고 개월(현재고 ÷ 월평균 소요량)
  - 다음 입고 필요일 / 발주 필요일
을 계산한다. Streamlit 화면과 분리해 두어 테스트하기 쉽게 했다.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

DAYS_PER_MONTH = 30.4  # 일 소요량 환산용 (365 / 12)

# 엑셀 시트 이름
SHEET_LEDGER = "수불부"
SHEET_OPENING = "기초재고"
SHEET_ITEMS = "품목정보"
SHEET_INBOUND = "입고예정"

LEDGER_COLS = ["일자", "품목코드", "품목명", "단위", "입고수량", "출고수량"]


@dataclass
class InventoryData:
    ledger: pd.DataFrame          # 일자, 품목코드, 품목명, 단위, 입고수량, 출고수량
    opening: pd.DataFrame         # 품목코드, 기초재고, 기초일자
    items: pd.DataFrame           # 품목코드, 리드타임(일), 안전재고(개월)
    inbound: pd.DataFrame         # 품목코드, 입고예정일, 수량


def load_workbook(file) -> InventoryData:
    """수불부 엑셀을 읽는다. '수불부' 시트만 필수, 나머지는 선택."""
    sheets = pd.read_excel(file, sheet_name=None)
    if SHEET_LEDGER not in sheets:
        raise ValueError(f"'{SHEET_LEDGER}' 시트가 없습니다. 시트 목록: {list(sheets)}")

    ledger = sheets[SHEET_LEDGER].copy()
    missing = [c for c in LEDGER_COLS if c not in ledger.columns]
    if missing:
        raise ValueError(f"수불부 시트에 필요한 열이 없습니다: {missing}")
    ledger["일자"] = pd.to_datetime(ledger["일자"]).dt.normalize()
    for c in ("입고수량", "출고수량"):
        ledger[c] = pd.to_numeric(ledger[c], errors="coerce").fillna(0.0)
    ledger["품목코드"] = ledger["품목코드"].astype(str).str.strip()

    codes = ledger["품목코드"].unique()

    opening = sheets.get(SHEET_OPENING)
    if opening is None:
        opening = pd.DataFrame({"품목코드": codes, "기초재고": 0.0,
                                "기초일자": ledger["일자"].min()})
    opening = opening.copy()
    opening["품목코드"] = opening["품목코드"].astype(str).str.strip()
    opening["기초일자"] = pd.to_datetime(opening["기초일자"]).dt.normalize()

    items = sheets.get(SHEET_ITEMS)
    if items is None:
        items = pd.DataFrame({"품목코드": codes})
    items = items.copy()
    items["품목코드"] = items["품목코드"].astype(str).str.strip()
    if "리드타임(일)" not in items:
        items["리드타임(일)"] = 30
    if "안전재고(개월)" not in items:
        items["안전재고(개월)"] = 1.0
    items["리드타임(일)"] = items["리드타임(일)"].fillna(30).astype(int)
    items["안전재고(개월)"] = items["안전재고(개월)"].fillna(1.0).astype(float)

    inbound = sheets.get(SHEET_INBOUND)
    if inbound is None:
        inbound = pd.DataFrame(columns=["품목코드", "입고예정일", "수량"])
    inbound = inbound.copy()
    inbound["품목코드"] = inbound["품목코드"].astype(str).str.strip()
    inbound["입고예정일"] = pd.to_datetime(inbound["입고예정일"]).dt.normalize()

    return InventoryData(ledger, opening, items, inbound)


def monthly_usage(ledger: pd.DataFrame, as_of: date | None = None) -> pd.DataFrame:
    """품목 × 월 출고량(소요량) 피벗. 기준일 이후 거래는 제외."""
    df = ledger
    if as_of is not None:
        df = df[df["일자"] <= pd.Timestamp(as_of)]
    df = df.assign(월=df["일자"].dt.to_period("M"))
    pivot = df.pivot_table(index="월", columns="품목코드", values="출고수량",
                           aggfunc="sum", fill_value=0.0)
    if len(pivot):  # 거래가 없는 달도 0으로 채운다
        full = pd.period_range(pivot.index.min(), pivot.index.max(), freq="M")
        pivot = pivot.reindex(full, fill_value=0.0)
    pivot.index.name = "월"
    return pivot


def avg_monthly_usage(ledger: pd.DataFrame, as_of: date, months: int = 3) -> pd.Series:
    """기준일 직전 '완료된' N개월의 평균 소요량.

    기준일이 속한 달은 아직 끝나지 않았으므로 평균에서 뺀다
    (월초에 보면 소요량이 작게 잡혀 재고 개월이 부풀려지는 걸 막기 위해).
    """
    pivot = monthly_usage(ledger, as_of)
    cur = pd.Period(as_of, freq="M")
    window = pd.period_range(cur - months, cur - 1, freq="M")
    pivot = pivot.reindex(window, fill_value=0.0)
    return pivot.mean(axis=0)


def current_stock(data: InventoryData, as_of: date) -> pd.Series:
    """현재고 = 기초재고 + 기초일자 이후 ~ 기준일까지 입고 - 출고."""
    ts = pd.Timestamp(as_of)
    led = data.ledger.merge(data.opening[["품목코드", "기초일자"]], on="품목코드", how="left")
    led["기초일자"] = led["기초일자"].fillna(led["일자"].min())
    led = led[(led["일자"] >= led["기초일자"]) & (led["일자"] <= ts)]
    moves = led.groupby("품목코드")[["입고수량", "출고수량"]].sum()
    opening = data.opening.set_index("품목코드")["기초재고"]
    codes = data.ledger["품목코드"].unique()
    opening = opening.reindex(codes, fill_value=0.0)
    moves = moves.reindex(codes, fill_value=0.0)
    return opening + moves["입고수량"] - moves["출고수량"]


def project_stock(stock: float, daily_use: float, start: date,
                  inbound: list[tuple[date, float]], horizon_days: int = 365) -> pd.DataFrame:
    """기준일부터 일 단위로 재고를 예측한다 (일평균 소요 차감 + 입고예정 가산)."""
    inbound_map: dict[date, float] = {}
    for d, q in inbound:
        inbound_map[d] = inbound_map.get(d, 0.0) + q
    rows, level = [], stock
    for i in range(horizon_days + 1):
        d = start + timedelta(days=i)
        if i > 0:
            level -= daily_use
        level += inbound_map.get(d, 0.0)
        rows.append((d, level))
    return pd.DataFrame(rows, columns=["일자", "예상재고"])


def first_date_below(projection: pd.DataFrame, threshold: float) -> date | None:
    hit = projection[projection["예상재고"] < threshold]
    return None if hit.empty else hit.iloc[0]["일자"]


def summarize(data: InventoryData, as_of: date, months: int = 3,
              warn_days: int = 14) -> pd.DataFrame:
    """품목별 요약표.

    - 입고 필요일: 예상재고(입고예정 반영)가 안전재고 아래로 내려가는 첫 날
    - 발주 필요일: 입고 필요일 - 리드타임
    - 상태: 발주 필요일이 지났으면 '긴급', warn_days 이내면 '주의', 아니면 '정상'
    """
    avg = avg_monthly_usage(data.ledger, as_of, months)
    stock = current_stock(data, as_of)
    names = data.ledger.drop_duplicates("품목코드").set_index("품목코드")[["품목명", "단위"]]
    items = data.items.set_index("품목코드")

    rows = []
    for code in names.index:
        use_m = float(avg.get(code, 0.0))
        cur = float(stock.get(code, 0.0))
        lead = int(items["리드타임(일)"].get(code, 30))
        safety_m = float(items["안전재고(개월)"].get(code, 1.0))
        safety_qty = safety_m * use_m
        months_left = cur / use_m if use_m > 0 else float("inf")

        ib = data.inbound[(data.inbound["품목코드"] == code) &
                          (data.inbound["입고예정일"] > pd.Timestamp(as_of))]
        ib_list = [(d.date(), float(q)) for d, q in zip(ib["입고예정일"], ib["수량"])]

        need_date = order_date = None
        if use_m > 0:
            proj = project_stock(cur, use_m / DAYS_PER_MONTH, as_of, ib_list)
            need_date = first_date_below(proj, safety_qty)
            if need_date is not None:
                order_date = need_date - timedelta(days=lead)

        if order_date is None:
            status = "정상"
        elif order_date <= as_of:
            status = "긴급"
        elif (order_date - as_of).days <= warn_days:
            status = "주의"
        else:
            status = "정상"

        rows.append({
            "품목코드": code,
            "품목명": names.at[code, "품목명"],
            "단위": names.at[code, "단위"],
            "월평균 소요량": use_m,
            "현재고": cur,
            "재고 개월": months_left,
            "입고예정 수량": sum(q for _, q in ib_list),
            "안전재고": safety_qty,
            "리드타임(일)": lead,
            "입고 필요일": need_date,
            "발주 필요일": order_date,
            "상태": status,
        })
    out = pd.DataFrame(rows)
    order = {"긴급": 0, "주의": 1, "정상": 2}
    return out.sort_values(by=["상태", "재고 개월"], key=lambda s: s.map(order) if s.name == "상태" else s
                           ).reset_index(drop=True)


def stock_history(data: InventoryData, code: str) -> pd.DataFrame:
    """품목 하나의 일별 재고 추이 (실적)."""
    led = data.ledger[data.ledger["품목코드"] == code]
    op = data.opening[data.opening["품목코드"] == code]
    base = float(op["기초재고"].iloc[0]) if len(op) else 0.0
    start = op["기초일자"].iloc[0] if len(op) else led["일자"].min()
    led = led[led["일자"] >= start]
    daily = led.groupby("일자")[["입고수량", "출고수량"]].sum()
    daily = daily.reindex(pd.date_range(start, led["일자"].max()), fill_value=0.0)
    daily["재고"] = base + (daily["입고수량"] - daily["출고수량"]).cumsum()
    daily.index.name = "일자"
    return daily.reset_index()
