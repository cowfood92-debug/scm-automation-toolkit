"""가짜 샘플 데이터 생성기.

실제 회사 데이터(거래처명, 단가, B/L·신고번호 등)는 하나도 쓰지 않았다.
품목명·거래처는 'Supplier A' 같은 가상 이름이고, 수량·금액은 난수로 만들었다.

실행:  python sample_data/generate_samples.py
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).parent
rng = np.random.default_rng(42)

START = date(2025, 12, 1)
END = date(2026, 11, 30)

# 품목코드, 품목명, 단위, 영업일 평균 소요, 리드타임(일), 안전재고(개월), 입고 주기(일), 입고/소요 비율
# 입고/소요 비율이 1보다 작으면 재고가 서서히 줄어든다 (상태별 예시를 만들기 위한 값)
ITEMS = [
    ("RM-PB-01", "카톤 원지 A (샘플)", "kg", 5800, 60, 1.5, 28, 1.03),
    ("RM-PB-02", "카톤 원지 B (샘플)", "kg", 3600, 60, 1.5, 30, 1.00),
    ("RM-PP-01", "PP 수지 사출용 (샘플)", "kg", 2500, 14, 0.5, 14, 1.06),
    ("RM-EV-01", "EVOH 수지 (샘플)", "kg", 460, 45, 1.0, 30, 0.90),
    ("RM-SE-01", "SEBS 컴파운드 (샘플)", "kg", 720, 45, 1.0, 30, 1.12),
    ("SP-PR-01", "인쇄기 예비부품 (샘플)", "EA", 0.35, 90, 2.0, 60, 1.25),
]
SEASON = {12: 0.9, 1: 0.85, 2: 0.9, 3: 1.0, 4: 1.05, 5: 1.1,
          6: 1.1, 7: 1.0, 8: 0.95, 9: 1.05, 10: 1.1, 11: 1.15}


def make_inventory() -> None:
    ledger, opening, info, inbound = [], [], [], []
    for code, name, unit, daily, lead, safety, cycle, ratio in ITEMS:
        monthly = daily * 21.7  # 영업일 기준 월 소요
        lot = round(monthly * cycle / 30.4 * ratio, -1 if unit == "EA" else -3) or 1
        if unit == "EA":
            lot = max(1, round(monthly * cycle / 30.4 * ratio))
        op = round(monthly * (safety + 0.8), -1 if unit == "EA" else -3)
        if unit == "EA":
            op = round(monthly * (safety + 0.8))
        opening.append({"품목코드": code, "기초재고": op, "기초일자": START})
        info.append({"품목코드": code, "품목명": name, "리드타임(일)": lead, "안전재고(개월)": safety})
        # 입고일: 일정 주기로 로트 단위 입고
        in_days, d = set(), START + timedelta(days=int(rng.integers(3, cycle)))
        while d <= END:
            in_days.add(d)
            d += timedelta(days=cycle + int(rng.integers(-3, 4)))
        # 날짜 순으로 입고 → 출고. 재고보다 많이 출고하지 않는다 (마이너스 재고 방지)
        stock, d = op, START
        while d <= END:
            if d in in_days:
                stock += lot
                ledger.append({"일자": d, "품목코드": code, "품목명": name, "단위": unit,
                               "입고수량": lot, "출고수량": 0})
            if d.weekday() < 5:
                if unit == "EA":
                    q = int(rng.random() < daily * SEASON[d.month])
                else:
                    q = round(daily * SEASON[d.month] * rng.uniform(0.7, 1.3), -1)
                q = min(q, stock)
                if q:
                    stock -= q
                    ledger.append({"일자": d, "품목코드": code, "품목명": name, "단위": unit,
                                   "입고수량": 0, "출고수량": q})
            d += timedelta(days=1)

    # 입고예정(오픈 PO) - 일부 품목만
    inbound = [
        {"품목코드": "RM-PB-01", "입고예정일": date(2026, 12, 22), "수량": 120_000, "비고": "선적 완료"},
        {"품목코드": "RM-PB-01", "입고예정일": date(2027, 1, 20), "수량": 120_000, "비고": "발주 완료"},
        {"품목코드": "RM-PP-01", "입고예정일": date(2026, 12, 10), "수량": 25_000, "비고": "국내 발주"},
        {"품목코드": "RM-EV-01", "입고예정일": date(2027, 1, 5), "수량": 10_000, "비고": "선적 대기"},
        {"품목코드": "RM-SE-01", "입고예정일": date(2026, 12, 14), "수량": 17_000, "비고": "입항 예정"},
    ]

    led = pd.DataFrame(ledger).sort_values(["일자", "품목코드"]).reset_index(drop=True)
    with pd.ExcelWriter(OUT / "sample_수불부.xlsx", engine="openpyxl") as xw:
        led.to_excel(xw, sheet_name="수불부", index=False)
        pd.DataFrame(opening).to_excel(xw, sheet_name="기초재고", index=False)
        pd.DataFrame(info).to_excel(xw, sheet_name="품목정보", index=False)
        pd.DataFrame(inbound).to_excel(xw, sheet_name="입고예정", index=False)
    print(f"sample_수불부.xlsx: {len(led)}행")


def make_customs() -> None:
    """통관 내역(필증 목록) + UNI-PASS 월별납부 개별고지목록 형식의 가짜 데이터.

    공급사는 A·B·C 세 곳(가상), 오더넘버·HBL·신고번호·세관명·금액·환율 모두 난수.
    월 고지액이 3억 중반쯤 되도록 규모만 맞췄다.
    """
    import sys
    sys.path.insert(0, str(OUT.parent))
    from core.import_tax import due_date, pay_month, next_business_day, calc_vat
    rng = np.random.default_rng(int(__import__("os").environ.get("CUSTOMS_SEED", 3)))  # 재고 샘플과 독립된 난수

    # 공급사 접두어, 인도조건, USD 범위, 운임 범위(원), 보험료 범위(원)
    sup = {
        "A": ("FCA", (35_000, 220_000), (1_200_000, 7_800_000), (14_000, 36_000)),
        "B": ("FOB", (60_000, 125_000), (2_300_000, 3_900_000), (19_000, 21_000)),
        "C": ("DAP", (60_000, 160_000), (0, 0), (0, 0)),
    }
    customs = ["가상세관(가)", "가상세관(나)", "가상세관(다)"]
    rows, seq, lot = [], 101, {"A": 1, "B": 1, "C": 1}
    rate = 1_430.0
    d = date(2025, 12, 17)
    end = date(2026, 11, 30)
    while d <= end:
        if d.weekday() == 0:  # 매주 월요일 과세환율 변동
            rate = round(min(1_490, max(1_330, rate + rng.normal(0, 9))), 2)
        if d.weekday() < 5:
            for _ in range(int(rng.poisson(0.95))):
                k = str(rng.choice(["A", "B", "C"], p=[0.5, 0.3, 0.2]))
                term, usd_r, frt_r, ins_r = sup[k]
                usd = round(float(rng.uniform(*usd_r)), 2)
                frt = int(rng.uniform(*frt_r)) if frt_r[1] else 0
                ins = int(rng.uniform(*ins_r) // 10 * 10) if ins_r[1] else 0
                if k == "A" and rng.random() < 0.15:
                    ins = 0
                _, vat = calc_vat(usd, rate, ins, frt)
                week = (d.day - 1) // 7 + 1
                rows.append({
                    "오더넘버": f"{k}26-{lot[k]:03d}-{int(rng.choice([500, 1000]))}",
                    "HBL": f"SMPL{k}26{seq:05d}",
                    "신고번호": f"00000-26-{seq:06d}M",
                    "신고일자": d, "세관": str(rng.choice(customs)), "인도조건": term,
                    "결제금액(USD)": usd, "환율": rate, "운임(KRW)": frt, "보험료(KRW)": ins,
                    "관세": 0, "수입부가세": vat,
                    "통관주차": f"{d:%Y년 %m월} {week}주 통관 요청",
                })
                seq += 1
                lot[k] += 1
        d += timedelta(days=1)
    df = pd.DataFrame(rows)

    # ---- UNI-PASS 고지목록 (11월 고지분까지 발급됐다고 가정 → 12월분은 아직 고지 전)
    notice = df.copy()
    notice["납부월"] = notice["신고일자"].map(pay_month)
    notice = notice[notice["납부월"] <= "2026-11"]
    nrows = []
    for i, (_, r) in enumerate(notice.iterrows()):
        ym = r["납부월"]
        y, m = int(ym[:4]), int(ym[5:])
        base, vat = calc_vat(r["결제금액(USD)"], r["환율"], r["보험료(KRW)"], r["운임(KRW)"])
        nrows.append({"납부(고지)번호": f"000-11-26-{50000 + i:08d}", "신고번호": r["신고번호"],
                      "수입신고일자": r["신고일자"].isoformat(),
                      "고지일자": next_business_day(date(y, m, 16)).isoformat(),
                      "납부기한": due_date(r["신고일자"]).isoformat(),
                      "부가세과세과표": base, "관세": 0, "부가가치세": vat})
    nt = pd.DataFrame(nrows)

    # ---- 실무에서 실제로 생기는 예외를 몇 건 심어 둔다 (화면 시연용)
    # 1) 필증 옮겨 적다가 부가세 오기
    i1 = df.index[(df["신고일자"] >= date(2026, 9, 1))][3]
    df.loc[i1, "수입부가세"] += 90
    # 2) FOB인데 운임을 빠뜨림 → 검산 차이 + 조건 경고
    i2 = df.index[(df["인도조건"] == "FOB") & (df["신고일자"] >= date(2026, 10, 1))][0]
    df.loc[i2, "운임(KRW)"] = 0
    # 3) 특송 샘플 건: 고지목록에는 있는데 통관 내역에 안 적음
    extra = {"납부(고지)번호": "000-11-26-00059999", "신고번호": "00000-26-999001M",
             "수입신고일자": "2026-10-23", "고지일자": "2026-11-16", "납부기한": "2026-11-30",
             "부가세과세과표": 7_851_214, "관세": 0, "부가가치세": 785_120}
    nt = pd.concat([nt, pd.DataFrame([extra])], ignore_index=True)

    for c in ["교통에너지환경세", "교육세", "개별소비세", "농어촌특별세", "주세", "관세가산세",
              "부가가치가산세", "신고지연가산세", "미신고가산세", "가산금"]:
        nt[c] = 0
    nt["고지금액"] = nt["관세"] + nt["부가가치세"]
    nt["총잔액"] = nt["고지금액"]
    cols = ["납부(고지)번호", "신고번호", "수입신고일자", "고지일자", "납부기한", "부가세과세과표", "관세",
            "교통에너지환경세", "부가가치세", "교육세", "개별소비세", "농어촌특별세", "주세", "관세가산세",
            "부가가치가산세", "신고지연가산세", "미신고가산세", "가산금", "고지금액", "총잔액"]
    df.to_excel(OUT / "sample_통관내역.xlsx", index=False, sheet_name="통관내역")
    nt[cols].to_excel(OUT / "sample_월별납부고지목록.xlsx", index=False, sheet_name="월별납부 개별고지목록")
    print(f"sample_통관내역.xlsx: {len(df)}건 / sample_월별납부고지목록.xlsx: {len(nt)}건")


if __name__ == "__main__":
    make_inventory()
    make_customs()
