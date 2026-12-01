from datetime import date

import pandas as pd

from core import import_status as ims


def _raw(rows):
    """실제 반입계획서처럼 제목 줄, 빈 줄, 헤더, TOTAL 줄이 섞인 시트."""
    header = ["Lot (서류발송)", "선적일", "입항일", "선사", "ROLL", "중 량", "금 액", "통관"]
    data = [["2026 반입계획서"] + [None] * 7, [None] * 8, header] + rows
    data.append(["T O T A L", None, None, None, 999, 999_999, 999_999, None])
    return pd.DataFrame(data)


def test_parse_skips_title_total_and_text_dates():
    raw = _raw([
        ["A26-001-500", date(2026, 1, 5), date(2026, 1, 25), "L1", 100, 90_000, 140_000, date(2026, 2, 2)],
        ["A26-002-500", None, "27년 2월 초", "L1", 0, 90_000, None, None],
    ])
    df = ims.parse_sheet(raw, "A사")
    assert list(df["Lot"]) == ["A26-001-500", "A26-002-500"]
    assert (df["공급사"] == "A사").all()


def test_header_reappearing_mid_sheet_remaps_columns():
    header2 = [None, "Lot", "선적일", "입항일", "ROLL", "중량", "금액", "통관"]
    raw = pd.concat([_raw([["A26-001-500", date(2026, 1, 5), date(2026, 1, 25), "L1", 100, 90_000, 1, None]]),
                     pd.DataFrame([header2, [None, "A26-009-500", date(2026, 3, 1), date(2026, 3, 20), 50, 45_000, 2, None]])],
                    ignore_index=True)
    df = ims.parse_sheet(raw, "A사")
    assert df.set_index("Lot").loc["A26-009-500", "ROLL"] == 50


def _df(rows, as_of=date(2026, 6, 1)):
    raw = pd.DataFrame(rows, columns=["공급사", "Lot", "선적일", "입항일", "통관일", "ROLL", "중량(kg)", "금액(USD)"])
    raw["중량(톤)"] = raw["중량(kg)"] / 1000
    return ims.enrich(raw, as_of)


def test_status_and_lead_time():
    df = _df([
        ["A사", "L1", date(2026, 4, 1), date(2026, 4, 21), date(2026, 4, 30), 100, 90_000, 1],
        ["A사", "L2", date(2026, 5, 10), date(2026, 5, 28), None, 100, 90_000, 1],
        ["A사", "L3", date(2026, 5, 25), date(2026, 6, 15), None, 100, 90_000, 1],
        ["A사", "L4", None, None, None, 100, 90_000, 1],
    ])
    assert list(df["상태"]) == ["통관 완료", "통관 대기", "운송 중", "선적 예정"]
    lt = ims.lead_times(df).iloc[0]
    assert lt["해상 운송 평균(일)"] == 19.0   # L1(20일)과 L2(18일) 평균, 아직 입항 전인 L3는 제외
    assert lt["통관 소요 평균(일)"] == 9.0    # 통관 완료 L1만


def test_date_typo_flagged_and_excluded_from_lead_time():
    df = _df([
        ["A사", "OK", date(2026, 4, 1), date(2026, 4, 21), date(2026, 4, 30), 1, 1, 1],
        ["A사", "TYPO", date(2026, 12, 3), date(2026, 1, 5), date(2026, 1, 10), 1, 1, 1],  # 2025를 2026으로 오기
    ])
    assert df.set_index("Lot").loc["TYPO", "날짜 확인"] == "입항일이 선적일보다 빠름"
    assert ims.lead_times(df).iloc[0]["입항 Lot"] == 1


def test_monthly_overview_by_ship_arrival_clearance():
    df = _df([
        ["A사", "L1", date(2026, 3, 25), date(2026, 4, 12), date(2026, 4, 20), 10, 90_000, 100],
        ["B사", "L2", date(2026, 4, 2), date(2026, 4, 6), date(2026, 5, 8), 10, 80_000, 200],
    ])
    ov = ims.monthly_overview(df).set_index("월")
    assert ov.loc["2026-03", "선적(톤)"] == 90 and ov.loc["2026-04", "선적(톤)"] == 80
    assert ov.loc["2026-04", "입항 Lot"] == 2
    assert ov.loc["2026-05", "통관 금액(USD)"] == 200
