"""가짜 샘플 데이터 생성기.

실제 회사 데이터(거래처명, 단가, B/L·신고번호 등)는 하나도 쓰지 않았다.
공급사는 A사·B사·C사(가상)이고, 날짜·수량·금액·환율은 모두 난수다.
실무 파일 흐름을 그대로 따라간다.

  반입계획서(공급사별 시트) → 통관된 Lot → 통관 내역(필증 목록) → UNI-PASS 월별납부 고지목록

실행:  python sample_data/generate_samples.py
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font

OUT = Path(__file__).parent
sys.path.insert(0, str(OUT.parent))
from core.import_tax import calc_vat, due_date, next_business_day, pay_month  # noqa: E402

rng = np.random.default_rng(3)
AS_OF = date(2026, 12, 1)       # 샘플 기준일
CUTOFF = date(2026, 11, 30)     # 이 날까지 통관 완료

# 공급사: 접두어, 월 평균 선적 Lot 수, 해상 운송일(범위), 입항→통관(범위), 톤당 USD,
#         인도조건, 운임(원) 범위, 보험료(원) 범위, 선사 후보
SUPPLIERS = {
    "A사": ("A", 9.0, (14, 28), (3, 16), 1_600, "FCA", (1_200_000, 7_800_000), (14_000, 36_000), ["LINE-1", "LINE-2"]),
    "B사": ("B", 4.5, (2, 5), (2, 8), 1_400, "FOB", (2_300_000, 3_900_000), (19_000, 21_000), ["LINE-3", "LINE-4"]),
    "C사": ("C", 4.5, (55, 80), (5, 28), 1_520, "DAP", (0, 0), (0, 0), ["LINE-5", "LINE-6"]),
}


# ------------------------------------------------------------------ 반입계획서
def make_lots() -> pd.DataFrame:
    lots = []
    for sup, (px, per_month, sea, clr, usd_t, term, frt, ins, lines) in SUPPLIERS.items():
        seq = 1
        d = date(2025, 10, 1)
        while d <= date(2027, 2, 28):
            for _ in range(int(rng.poisson(per_month))):
                ship = d + timedelta(days=int(rng.integers(0, 28)))
                kg = int(rng.uniform(80_000, 105_000))
                roll = int(kg / rng.uniform(820, 900))
                arrive = ship + timedelta(days=int(rng.integers(*sea)))
                clear = next_business_day(arrive + timedelta(days=int(rng.integers(*clr))))  # 통관은 영업일
                lots.append({
                    "공급사": sup, "Lot": f"{px}{ship:%y}-{seq:03d}-{int(rng.choice([500, 1000]))}",
                    "선적일": ship, "입항일": arrive, "통관일": clear,
                    "ROLL": roll, "중량": kg, "SQ": int(kg * rng.uniform(2.7, 3.0)),
                    "금액": round(kg / 1000 * usd_t * rng.uniform(0.97, 1.03), 2),
                    "선사": str(rng.choice(lines)), "B/L": f"SMPL{px}{ship:%y}{seq:05d}",
                    "발주월": f"{(ship - timedelta(days=60)).month}월",
                    "인도조건": term,
                })
                seq += 1
            d = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    df = pd.DataFrame(lots).sort_values(["공급사", "선적일"]).reset_index(drop=True)

    # 기준일 기준으로 아직 일어나지 않은 날짜는 비운다 (실제 계획서처럼)
    df.loc[df["통관일"] > CUTOFF, "통관일"] = None
    # 선적 전 Lot: 선적일·입항일 미정, 입항은 '27년 1월 중순' 같은 글자로 적어 둔다
    future = df["선적일"] > AS_OF + timedelta(days=20)
    df["입항일"] = df["입항일"].astype(object)
    for i in df.index[future]:
        a = df.at[i, "입항일"]
        part = "초" if a.day <= 10 else ("중순" if a.day <= 20 else "말")
        df.at[i, "입항일"] = f"{a:%y}년 {a.month}월 {part}"
        df.at[i, "선적일"] = None
        df.at[i, "금액"] = None
        df.at[i, "B/L"] = None
    # 실무에서 흔한 오기: 연도를 잘못 적은 선적일 (12월 → 다음 해로)
    typo = df.index[(df["공급사"] == "A사") & (df["선적일"].map(lambda x: isinstance(x, date) and x.month == 12 and x.year == 2025))][:2]
    for i in typo:
        df.at[i, "선적일"] = df.at[i, "선적일"].replace(year=2026)
    return df


def write_plan(df: pd.DataFrame) -> None:
    wb = Workbook()
    wb.remove(wb.active)
    cols = ["Lot (서류발송)", "선적일", "입항일", "선사", "B/L NO.\n(BOOKING NO.)", "ROLL", "중 량", "S Q",
            "금 액", "발주월", "LC OPEN", "보세", "배차", "통관"]
    for sup in SUPPLIERS:
        ws = wb.create_sheet(f"반입계획서({sup})")
        ws["A1"] = "2026 반입계획서 (샘플)"
        ws["A1"].font = Font(bold=True, size=14)
        ws.append([])
        ws.append(cols)
        part = df[df["공급사"] == sup]
        for _, r in part.iterrows():
            lc = r["선적일"] - timedelta(days=40) if isinstance(r["선적일"], date) else None
            ws.append([r["Lot"], r["선적일"], r["입항일"], r["선사"], r["B/L"], r["ROLL"], r["중량"], r["SQ"],
                       r["금액"], r["발주월"], lc, "보세" if r["인도조건"] != "FOB" else "육송",
                       r["입항일"] if isinstance(r["입항일"], date) else None, r["통관일"]])
        ws.append(["T O T A L", None, None, None, None, int(part["ROLL"].sum()), int(part["중량"].sum()),
                   int(part["SQ"].sum()), round(float(pd.to_numeric(part["금액"]).sum()), 2)])
        for row in ws.iter_rows(min_row=4):
            for c in row:
                if isinstance(c.value, date):
                    c.number_format = "yyyy-mm-dd"
    wb.save(OUT / "sample_반입계획서.xlsx")
    print(f"sample_반입계획서.xlsx: {len(df)} Lot")


# ------------------------------------------------------------------ 통관 내역·고지목록
def make_customs(lots: pd.DataFrame) -> None:
    cleared = lots[lots["통관일"].map(lambda x: isinstance(x, date))].copy()
    cleared = cleared[cleared["통관일"] >= date(2025, 12, 17)].sort_values("통관일").reset_index(drop=True)

    # 과세환율: 주 단위로 움직이는 난수
    rates, rate, d = {}, 1_430.0, date(2025, 12, 1)
    while d <= CUTOFF:
        if d.weekday() == 0:
            rate = round(min(1_490, max(1_330, rate + rng.normal(0, 9))), 2)
        rates[d] = rate
        d += timedelta(days=1)

    customs = ["가상세관(가)", "가상세관(나)", "가상세관(다)"]
    rows = []
    for i, r in cleared.iterrows():
        term = SUPPLIERS[r["공급사"]][5]
        frt_r, ins_r = SUPPLIERS[r["공급사"]][6], SUPPLIERS[r["공급사"]][7]
        frt = int(rng.uniform(*frt_r)) if frt_r[1] else 0
        ins = int(rng.uniform(*ins_r) // 10 * 10) if ins_r[1] else 0
        if term == "FCA" and rng.random() < 0.15:
            ins = 0
        acc = r["통관일"]
        x = rates[acc]
        _, vat = calc_vat(r["금액"], x, ins, frt)
        rows.append({
            "오더넘버": r["Lot"], "HBL": r["B/L"], "신고번호": f"00000-26-{101 + i:06d}M",
            "신고일자": acc, "세관": str(rng.choice(customs)), "인도조건": term,
            "결제금액(USD)": r["금액"], "환율": x, "운임(KRW)": frt, "보험료(KRW)": ins,
            "수입부가세": vat, "통관주차": f"{acc:%Y년 %m월} {(acc.day - 1) // 7 + 1}주 통관 요청",
        })
    df = pd.DataFrame(rows)

    # UNI-PASS 고지목록 (11월 고지분까지 발급됐다고 가정 → 12월분은 아직 고지 전)
    nrows = []
    for i, r in df.iterrows():
        ym = pay_month(r["신고일자"])
        if ym > "2026-11":
            continue
        base, vat = calc_vat(r["결제금액(USD)"], r["환율"], r["보험료(KRW)"], r["운임(KRW)"])
        nrows.append({"납부(고지)번호": f"000-11-26-{50000 + i:08d}", "신고번호": r["신고번호"],
                      "수입신고일자": r["신고일자"].isoformat(),
                      "고지일자": next_business_day(date(int(ym[:4]), int(ym[5:]), 16)).isoformat(),
                      "납부기한": due_date(r["신고일자"]).isoformat(),
                      "부가세과세과표": base, "관세": 0, "부가가치세": vat})
    nt = pd.DataFrame(nrows)

    # 실무에서 생기는 예외 (화면 시연용)
    i1 = df.index[df["신고일자"] >= date(2026, 9, 1)][3]          # 1) 필증 옮겨 적다가 부가세 오기
    df.loc[i1, "수입부가세"] += 90
    i2 = df.index[(df["인도조건"] == "FOB") & (df["신고일자"] >= date(2026, 10, 1))][0]
    df.loc[i2, "운임(KRW)"] = 0                                   # 2) FOB인데 운임 누락
    extra = {"납부(고지)번호": "000-11-26-00059999", "신고번호": "00000-26-999001M",  # 3) 특송 샘플 건
             "수입신고일자": "2026-10-23", "고지일자": "2026-11-16", "납부기한": "2026-11-30",
             "부가세과세과표": 7_851_214, "관세": 0, "부가가치세": 785_120}
    nt = pd.concat([nt, pd.DataFrame([extra])], ignore_index=True)

    # UNI-PASS 엑셀과 같은 열 구성 (원자재라 관세·기타 세목은 0)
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
    lots = make_lots()
    write_plan(lots)
    make_customs(lots)
