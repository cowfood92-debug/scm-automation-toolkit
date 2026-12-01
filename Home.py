"""수입 실무 자동화 도구 - 시작 화면.

실행:  streamlit run Home.py
"""
import streamlit as st

st.set_page_config(page_title="수입 실무 자동화 도구", page_icon="📦", layout="wide")

st.title("📦 수입 실무 자동화 도구")
st.caption("원자재 수입을 맡으면서 매달 엑셀로 하던 반복 작업을 화면 두 개로 옮겼습니다. "
           "모든 데이터는 가상의 샘플입니다.")

st.markdown("**반입계획서 → 통관 → 수입 부가세 월납**으로 이어지는 실무 흐름을 그대로 따릅니다.")

c1, c2 = st.columns(2)
with c1:
    with st.container(border=True):
        st.subheader("1. 월별 수입 현황")
        st.write("공급사별 **반입계획서**를 올리면 선적월·입항월 기준 수입량, **월별 통관 실적**, "
                 "공급사별 리드타임, 운송 중·통관 대기 Lot을 보여 줍니다.")
        st.page_link("pages/1_월별_수입_현황.py", label="월별 수입 현황 열기", icon="🚢")
with c2:
    with st.container(border=True):
        st.subheader("2. 수입 부가세 관리")
        st.write("통관 내역(필증 목록)과 UNI-PASS 고지목록을 올리면 **부가세 검산, 고지 대사, 납부기한**, "
                 "월별 부가세와 **월별납부 한도 사용률**을 보여 줍니다.")
        st.page_link("pages/2_수입_부가세_관리.py", label="수입 부가세 관리 열기", icon="🧾")

st.divider()
st.markdown(
    "**사용 방법**  \n"
    "왼쪽 메뉴에서 화면을 고르고, 사이드바에서 엑셀을 올리세요. 파일을 올리지 않으면 "
    "`sample_data/` 폴더의 샘플 데이터로 바로 동작합니다. 엑셀 양식은 README를 참고하세요."
)
