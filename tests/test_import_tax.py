from datetime import date

import pandas as pd

from core import import_tax as tx


def test_due_date_monthly_rule():
    # 9월 말일 납부분 = 8/17 ~ 9/15 수리분
    assert tx.due_date(date(2026, 8, 17)) == date(2026, 9, 30)
    assert tx.due_date(date(2026, 9, 15)) == date(2026, 9, 30)
    assert tx.pay_month(date(2026, 9, 16)) == "2026-10"  # 9/16 수리분부터 10월 고지
    assert tx.pay_month(date(2026, 8, 16)) == "2026-08"


def test_due_date_holiday_shift():
    # 2026-10-31(토) → 11-02(월)
    assert tx.due_date(date(2026, 10, 10)) == date(2026, 11, 2)
    # 건별납부: 수리일 + 15일, 주말이면 다음 영업일
    assert tx.due_date(date(2026, 9, 1), tx.PAY_BY_CASE) == date(2026, 9, 16)
    assert tx.due_date(date(2026, 9, 5), tx.PAY_BY_CASE) == date(2026, 9, 21)  # 9/20 일
    # 근로자의 날(5/1)도 기한 연장
    assert tx.next_business_day(date(2026, 5, 1)) == date(2026, 5, 4)


def test_calc_vat_truncates_under_10_won():
    # (USD × 환율 + 보험료 + 운임) × 10%, 10원 미만 절사
    base, vat = tx.calc_vat(100_000.00, 1_400.00, 20_000, 3_000_005)
    assert base == 143_020_005
    assert vat == 14_302_000


def test_incoterm_note():
    assert tx.incoterm_note("FOB", 0).startswith("FOB인데 운임 0")
    assert tx.incoterm_note("DAP", 0) == ""
    assert tx.incoterm_note("FCA", 1_000_000) == ""


def _decl(**kw):
    row = {"오더넘버": "X-1", "신고번호": "00000-26-000001M", "신고일자": date(2026, 8, 20),
           "인도조건": "FCA", "결제금액(USD)": 100_000.0, "환율": 1_400.0,
           "운임(KRW)": 3_000_000, "보험료(KRW)": 20_000, "수입부가세": 14_302_000,
           "관세": 0, "납부방식": tx.PAY_MONTHLY}
    row.update(kw)
    return pd.DataFrame([row])


def _notice(vat, no="00000-26-000001M"):
    return pd.DataFrame([{"납부(고지)번호": "N-1", "신고번호": no, "수입신고일자": date(2026, 8, 20),
                          "고지일자": date(2026, 9, 16), "납부기한": date(2026, 9, 30),
                          "부가세과세과표": 0, "관세": 0, "부가가치세": vat, "고지금액": vat}])


def test_reconcile_statuses():
    as_of = date(2026, 10, 1)
    assert tx.reconcile(_decl(), _notice(14_302_000), as_of)["대사"].iloc[0] == "일치"
    assert tx.reconcile(_decl(), _notice(14_302_090), as_of)["대사"].iloc[0] == "금액 차이"
    # 고지일(9/16)이 지났는데 고지에 없음
    assert tx.reconcile(_decl(), _notice(1, no="other"), as_of).set_index("신고번호").loc[
        "00000-26-000001M", "대사"] == "고지 누락 확인"
    # 기준일이 고지일 전이면 '고지 전'
    empty = _notice(1).iloc[0:0]
    assert tx.reconcile(_decl(), empty, date(2026, 9, 1))["대사"].iloc[0] == "고지 전"
    # 고지에만 있는 건
    r = tx.reconcile(_decl(), pd.concat([_notice(14_302_000), _notice(785_120, "extra")]), as_of)
    assert "목록 누락" in set(r["대사"])


def test_outstanding_balance_peaks_before_month_end():
    # 8/20 수리 → 9/30 납부, 9/20 수리 → 10/30 납부: 9/20~9/29 동안 두 건이 겹친다
    d = pd.concat([_decl(), _decl(신고번호="00000-26-000002M", 신고일자=date(2026, 9, 20))])
    rec = tx.reconcile(d, _notice(14_302_000).iloc[0:0], date(2026, 8, 1))
    bal = tx.outstanding_balance(rec).set_index("일자")["미납잔액"]
    assert bal[date(2026, 9, 25)] == 2 * 14_302_000
    assert bal[date(2026, 9, 30)] == 14_302_000
    assert tx.limit_breach(rec, 20_000_000)["초과 시작일"].iloc[0] == date(2026, 9, 20)
