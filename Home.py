"""수입 실무 자동화 도구 - 시작 화면.

실행:  streamlit run Home.py
"""
import streamlit as st

st.set_page_config(page_title="수입 실무 자동화 도구", page_icon="📦", layout="wide")

st.title("수입 실무 자동화 도구")
st.caption("원자재 수입 업무를 하면서 매달 엑셀로 하던 일 두 가지를 옮겼습니다. 데이터는 모두 가상 샘플입니다.")

st.markdown("반입계획서를 정리하고, 통관한 건의 수입 부가세를 맞춰 보는 순서대로 화면을 나눴습니다.")

c1, c2 = st.columns(2)
with c1:
    with st.container(border=True):
        st.subheader("1. 월별 수입 현황")
        st.write("공급사별 반입계획서를 올리면 월별 수입량과 통관 실적을 보여 줍니다. "
                 "공급사별 리드타임과 아직 운송 중이거나 통관을 기다리는 Lot도 같이 봅니다.")
        st.page_link("pages/1_월별_수입_현황.py", label="월별 수입 현황 열기")
with c2:
    with st.container(border=True):
        st.subheader("2. 수입 부가세 관리")
        st.write("통관 내역(필증 목록)과 UNI-PASS 고지목록을 올리면 부가세를 검산하고 고지 내역과 대조합니다. "
                 "납부기한과 월별 부가세, 월별납부 한도 사용률도 보여 줍니다.")
        st.page_link("pages/2_수입_부가세_관리.py", label="수입 부가세 관리 열기")

st.divider()
st.markdown(
    "왼쪽 메뉴에서 화면을 고른 뒤 사이드바에서 엑셀을 올리면 됩니다. 파일을 올리지 않으면 "
    "샘플 데이터로 실행됩니다. 엑셀 양식은 README의 상세 설명에 있습니다."
)
