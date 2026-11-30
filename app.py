import streamlit as st

st.set_page_config(page_title="PAGE BUILDER", layout="wide")
st.title("MISHARP PAGE BUILDER")
st.info("새 버전을 준비 중입니다. 곧 업데이트됩니다.")
st.write("OpenAI 키 연결: " + ("완료" if st.secrets.get("OPENAI_API_KEY", "") else "아직 없음 (Settings → Secrets)"))
