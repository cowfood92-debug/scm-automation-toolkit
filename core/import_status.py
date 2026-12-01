"""월별 수입 현황 (반입계획서 기준) - 계산 로직.

공급사별 시트로 관리하는 반입계획서 엑셀을 읽어서
  - 선적월과 입항월 기준 월별 수입량 (중량, ROLL, 금액)
  - 월별 통관 실적
  - 공급사별 리드타임 (선적에서 입항까지, 입항에서 통관까지)
  - Lot별 진행 상태(선적 예정 / 운송 중 / 통관 대기 / 통관 완료)
를 계산한다.

실제 반입계획서는 사람이 쓰는 엑셀이라 형식이 깔끔하지 않다. 그래서
  - 시트마다 열 순서가 달라도 헤더 이름으로 찾고
  - 제목 줄과 메모 줄, 중간에 다시 나오는 헤더 줄, TOTAL 줄은 건너뛰고
  - '27년 2월 초' 같은 글자 날짜는 날짜 없음(미정)으로 본다.
"""
from __future__ import annotations

import re
from datetime import date

import pandas as pd

# 반입계획서 헤더를 표준 열 이름으로 바꾼다 (공백과 줄바꿈을 지우고 비교)
HEADER_MAP = {
    "lot": "Lot",
    "선적일": "선적일",
    "입항일": "입항일",
    "roll": "ROLL",
    "중량": "중량(kg)",
    "금액": "금액(USD)",
    "통관": "통관일",
}
STATUS_ORDER = ["선적 예정", "운송 중", "통관 대기", "통관 완료"]


def _norm(v) -> str:
    return re.sub(r"\s+", "", str(v)).lower() if v is not None else ""


def _header_key(cell) -> str | None:
    n = _norm(cell)
    if not n:
        return None
    if n.startswith("lot"):
        return "Lot"
    for k, v in HEADER_MAP.items():
        if n == k:
            return v
    return None


def _supplier_name(sheet: str) -> str:
    m = re.search(r"\((.+?)\)", sheet)
    return m.group(1).strip() if m else sheet.strip()


def parse_sheet(raw: pd.DataFrame, supplier: str) -> pd.DataFrame:
    """header=None으로 읽은 시트 하나를 표준 형식으로 바꾼다."""
    cols: dict[str, int] | None = None
    rows = []
    for _, r in raw.iterrows():
        vals = r.tolist()
        keys = {_header_key(v): i for i, v in enumerate(vals) if _header_key(v)}
        if "Lot" in keys and len(keys) >= 3:  # 헤더 줄 (중간에 다시 나와도 다시 매핑)
            cols = keys
            continue
        if cols is None:
            continue
        lot = vals[cols["Lot"]]
        if lot is None or (isinstance(lot, float) and pd.isna(lot)):
            continue
        lot = str(lot).strip()
        if not lot or _norm(lot).startswith(("total", "합계", "lot")):
            continue
        rows.append({k: vals[i] for k, i in cols.items()} | {"Lot": lot, "공급사": supplier})
    df = pd.DataFrame(rows)
    for c in ["Lot", "선적일", "입항일", "ROLL", "중량(kg)", "금액(USD)", "통관일"]:
        if c not in df:
            df[c] = None
    return df


def load_plan(file) -> pd.DataFrame:
    """반입계획서 엑셀 읽기. 이름에 '반입계획서'가 들어간 시트를 모두 읽는다
    (없으면 전체 시트). 시트 이름 괄호 안이 공급사명이 된다."""
    sheets = pd.read_excel(file, sheet_name=None, header=None)
    names = [s for s in sheets if "반입계획서" in s] or list(sheets)
    frames = [parse_sheet(sheets[s], _supplier_name(s)) for s in names]
    frames = [f for f in frames if len(f)]
    if not frames:
        raise ValueError("반입계획서에서 'Lot' 헤더가 있는 표를 찾지 못했습니다.")
    df = pd.concat(frames, ignore_index=True)
    for c in ("선적일", "입항일", "통관일"):
        d = pd.to_datetime(df[c], errors="coerce")  # 글자로 적힌 날짜는 미정
        df[c] = [x.date() if pd.notna(x) else None for x in d]
    for c in ("ROLL", "중량(kg)", "금액(USD)"):
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    df["중량(톤)"] = df["중량(kg)"] / 1000
    return df[["공급사", "Lot", "선적일", "입항일", "통관일", "ROLL", "중량(kg)", "중량(톤)", "금액(USD)"]]


def _is_date(d) -> bool:
    return isinstance(d, date) and not pd.isna(d)  # NaT도 date로 잡히므로 따로 거른다


def _month(d) -> str | None:
    return d.strftime("%Y-%m") if _is_date(d) else None


def enrich(df: pd.DataFrame, as_of: date) -> pd.DataFrame:
    out = df.copy()
    for c in ("선적", "입항", "통관"):
        out[f"{c}월"] = out[f"{c}일"].map(_month)

    def status(r) -> str:
        if _is_date(r["통관일"]) and r["통관일"] <= as_of:
            return "통관 완료"
        if _is_date(r["입항일"]) and r["입항일"] <= as_of:
            return "통관 대기"
        if _is_date(r["선적일"]) and r["선적일"] <= as_of:
            return "운송 중"
        return "선적 예정"

    out["상태"] = out.apply(status, axis=1)

    def days(a, b):
        return (b - a).days if _is_date(a) and _is_date(b) else None

    out["해상(일)"] = [days(a, b) for a, b in zip(out["선적일"], out["입항일"])]
    out["통관 소요(일)"] = [days(a, b) for a, b in zip(out["입항일"], out["통관일"])]

    def check(r) -> str:
        msgs = []
        if r["해상(일)"] is not None and r["해상(일)"] < 0:
            msgs.append("입항일이 선적일보다 빠름")
        if r["통관 소요(일)"] is not None and r["통관 소요(일)"] < 0:
            msgs.append("통관일이 입항일보다 빠름")
        if _is_date(r["통관일"]) and r["통관일"] > as_of:
            msgs.append("통관일이 기준일 이후")
        return ", ".join(msgs)

    out["날짜 확인"] = out.apply(check, axis=1)
    return out


def monthly(df: pd.DataFrame, by: str, suppliers: list[str] | None = None) -> pd.DataFrame:
    """by = '선적월' | '입항월' | '통관월'. 월과 공급사별 Lot 수, 중량, ROLL, 금액."""
    d = df[df[by].notna()]
    if suppliers:
        d = d[d["공급사"].isin(suppliers)]
    g = d.groupby([by, "공급사"]).agg(Lot=("Lot", "count"), ROLL=("ROLL", "sum"),
                                       중량톤=("중량(톤)", "sum"), 금액USD=("금액(USD)", "sum"))
    return g.reset_index().rename(columns={by: "월", "중량톤": "중량(톤)", "금액USD": "금액(USD)"})


def monthly_overview(df: pd.DataFrame, suppliers: list[str] | None = None) -> pd.DataFrame:
    """월별 선적, 입항, 통관을 한 표로 (중량 톤, Lot 수)."""
    parts = []
    for by, label in (("선적월", "선적"), ("입항월", "입항"), ("통관월", "통관")):
        m = monthly(df, by, suppliers).groupby("월")[["Lot", "중량(톤)"]].sum()
        m.columns = [f"{label} Lot", f"{label}(톤)"]
        parts.append(m)
    out = pd.concat(parts, axis=1).fillna(0).sort_index()
    for c in out.columns:
        if "Lot" in c:
            out[c] = out[c].astype(int)
    cleared = monthly(df, "통관월", suppliers).groupby("월")["금액(USD)"].sum()
    out["통관 금액(USD)"] = cleared.reindex(out.index).fillna(0)
    out.index.name = "월"
    return out.reset_index()


def lead_times(df: pd.DataFrame) -> pd.DataFrame:
    """공급사별 평균 리드타임.
    해상 운송은 입항한 Lot, 통관 소요는 통관 완료 Lot만 계산한다 (예정일과 날짜 오류 Lot 제외)."""
    ok = df[df["날짜 확인"] == ""]
    sea = ok[ok["상태"].isin(["통관 대기", "통관 완료"])].groupby("공급사")["해상(일)"]
    clr = ok[ok["상태"] == "통관 완료"].groupby("공급사")["통관 소요(일)"]
    out = pd.DataFrame({
        "입항 Lot": sea.count(), "해상 운송 평균(일)": sea.mean(), "해상 운송 최대(일)": sea.max(),
        "통관 Lot": clr.count(), "통관 소요 평균(일)": clr.mean(), "통관 소요 최대(일)": clr.max(),
    })
    out.index.name = "공급사"
    return out.round(1).reset_index()
