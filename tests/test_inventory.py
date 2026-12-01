from datetime import date

import pandas as pd

from core import inventory as inv


def _data(ledger_rows, opening=0.0, inbound=None, lead=30, safety=1.0):
    led = pd.DataFrame(ledger_rows, columns=["일자", "품목코드", "품목명", "단위", "입고수량", "출고수량"])
    led["일자"] = pd.to_datetime(led["일자"])
    op = pd.DataFrame({"품목코드": ["X"], "기초재고": [opening], "기초일자": [pd.Timestamp("2026-01-01")]})
    items = pd.DataFrame({"품목코드": ["X"], "리드타임(일)": [lead], "안전재고(개월)": [safety]})
    ib = pd.DataFrame(inbound or [], columns=["품목코드", "입고예정일", "수량"])
    ib["입고예정일"] = pd.to_datetime(ib["입고예정일"])
    return inv.InventoryData(led, op, items, ib)


def _monthly(qty, months):
    return [(f"2026-{m:02d}-10", "X", "테스트", "kg", 0, qty) for m in months]


def test_avg_usage_excludes_current_month():
    d = _data(_monthly(1000, [8, 9, 10]) + [("2026-11-02", "X", "테스트", "kg", 0, 50)], opening=10_000)
    avg = inv.avg_monthly_usage(d.ledger, date(2026, 11, 5), months=3)
    assert avg["X"] == 1000


def test_current_stock():
    rows = _monthly(1000, [8, 9, 10]) + [("2026-09-01", "X", "테스트", "kg", 2000, 0)]
    d = _data(rows, opening=5000)
    assert inv.current_stock(d, date(2026, 10, 31))["X"] == 5000 + 2000 - 3000


def test_need_and_order_date():
    # 현재고 4,000 / 월 1,000 소요 / 안전재고 1개월 → 약 3개월 뒤 입고 필요
    d = _data(_monthly(1000, [8, 9, 10]), opening=7000, lead=30)
    s = inv.summarize(d, date(2026, 11, 1)).iloc[0]
    assert round(s["재고 개월"], 1) == 4.0
    assert s["입고 필요일"] == date(2026, 11, 1) + pd.Timedelta(days=92).to_pytimedelta()
    assert (s["입고 필요일"] - s["발주 필요일"]).days == 30
    assert s["상태"] == "정상"


def test_inbound_pushes_need_date():
    base = _data(_monthly(1000, [8, 9, 10]), opening=5000)
    more = _data(_monthly(1000, [8, 9, 10]), opening=5000,
                 inbound=[("X", "2026-11-20", 3000)])
    a = inv.summarize(base, date(2026, 11, 1)).iloc[0]["입고 필요일"]
    b = inv.summarize(more, date(2026, 11, 1)).iloc[0]["입고 필요일"]
    assert (b - a).days > 80


def test_urgent_when_order_date_passed():
    d = _data(_monthly(1000, [8, 9, 10]), opening=4500, lead=60)
    assert inv.summarize(d, date(2026, 11, 1)).iloc[0]["상태"] == "긴급"
