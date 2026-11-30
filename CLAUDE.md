# 페이지빌더 (Claude Code 작업 규칙)

미샵 상세페이지 원고 생성기. 배포: https://mspage.streamlit.app (repo: miya9209-prog/misharp-page-builder, main 자동 배포)

## 규칙
1. 최종 출력 양식(core/templates.py)은 쇼핑몰에 붙여 넣는 형식이다. 바꾸지 말 것. 바꿔야 하면 먼저 사용자에게 확인.
2. HWP 다운로드는 Word 데이터 + .hwp 확장자 방식 유지 (사용자 환경에서 .hwpx는 열리지 않음).
3. 원고 규칙은 core/prompts.py에서 고친다. 특정 상품 하나에 맞춘 정규식 땜질(예전 quality_engine 방식) 금지.
4. 수정 후 `.venv\Scripts\python -m unittest discover -s . -p "test_*.py"` 통과 확인 → commit → push.
5. API 키는 Streamlit Secrets / .streamlit/secrets.toml에만. 코드·로그·커밋에 넣지 않는다.
6. 사용자에게 보이는 오류는 한국어 "원인 + 해결 방법". 원문은 logs/page_builder.log.
