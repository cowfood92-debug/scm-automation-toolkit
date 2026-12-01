"""SCM 업무 자동화 도구 모음 - 시작 화면.

실행:  streamlit run Home.py
"""
import streamlit as st

st.set_page_config(page_title="SCM 업무 자동화 도구", page_icon="📦", layout="wide")

st.title("📦 SCM 업무 자동화 도구")
st.caption("수입 구매·재고 담당자가 매주 엑셀로 하던 반복 작업을 화면 두 개로 옮겼습니다. "
           "모든 데이터는 가상의 샘플입니다.")

c1, c2 = st.columns(2)
with c1:
    with st.container(border=True):
        st.subheader("1. 재고 추이 관리")
        st.write("수불부 엑셀을 올리면 품목별 **월 소요량, 현재고, 재고 개월, 다음 입고 필요일**을 "
                 "계산하고, 발주가 급한 품목부터 보여 줍니다.")
        st.page_link("pages/1_재고_추이_관리.py", label="재고 추이 관리 열기", icon="📈")
with c2:
    with st.container(border=True):
        st.subheader("2. 수입 부가세 관리")
        st.write("수입신고 내역을 올리면 **수리일 기준 납부기한**을 계산하고, 월별 관세·부가세와 "
                 "**월별납부 한도 사용률**을 보여 줍니다.")
        st.page_link("pages/2_수입_부가세_관리.py", label="수입 부가세 관리 열기", icon="🧾")

st.divider()
st.markdown(
    "**사용 방법**  \n"
    "왼쪽 메뉴에서 화면을 고르고, 사이드바에서 엑셀을 올리세요. 파일을 올리지 않으면 "
    "`sample_data/` 폴더의 샘플 데이터로 바로 동작합니다. 엑셀 양식은 README를 참고하세요."
)
