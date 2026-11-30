# MISHARP PAGE BUILDER

미샵 4050 여성의류 상세페이지 원고 생성기 (Streamlit). 배포 주소: https://mspage.streamlit.app

## 쓰는 순서
1. **자료 올리기** — 상품 스펙 문서(.hwp / .hwpx / .docx / .pdf / .txt)와 상품 사진을 올리고 `자료 읽기`를 누릅니다.
   문서 대신 내용을 붙여 넣어도 됩니다. 문서에 상품이 여러 개면 원고를 만들 상품을 고릅니다.
2. **상품 정보 확인** — AI가 채운 값을 확인합니다. 혼용률·실측·제조국은 문서 값 그대로인지 꼭 확인합니다.
   `상품명 제안 받기`로 이름 20개를 받아 고를 수 있습니다. 컬러 수 `(N color)`는 자동으로 붙습니다.
3. **원고 확인·수정** — 칸 안의 글을 직접 고치면 바로 다운로드에 반영됩니다.
   섹션마다 `다시 쓰기`로 그 부분만 AI에게 다시 쓰게 할 수 있습니다. 자동 점검이 확인할 항목을 알려줍니다.
4. **다운로드** — TXT / HWP. 출력 양식(텍스트 소스, MD원고 HTML, 사이즈팁)은 기존 페이지빌더와 같습니다.

> HWP 다운로드는 기존 빌더와 같은 방식(Word 문서 데이터를 .hwp 이름으로 저장)입니다. 한글에서 그대로 열립니다.

## 설정 (Streamlit Secrets)
```toml
OPENAI_API_KEY = "sk-..."
# OPENAI_MODEL = "gpt-5"   # 선택. 비워 두면 gpt-5 (빠르게: "gpt-4.1")
```

## AI 호출 횟수 (비용)
- 자료 읽기 1회 (사진 포함), 원고 만들기 1회 (자료 읽기를 건너뛰고 사진만 있으면 +1회)
- 부분 다시 쓰기·점검 항목 고치기·상품명 제안은 누를 때만 1회씩
- 사진은 긴 변 1280px로 줄여 보냅니다.

## 구조
- `app.py` — 화면 (① 자료 → ② 확인 → ③ 수정 → ④ 다운로드)
- `core/doc_reader.py` — 문서에서 글자 꺼내기 (.hwp 바이너리 포함)
- `core/prompts.py` — AI 지시문 (원고 톤·규칙은 여기서 수정)
- `core/ai.py` — 문서 읽기 / 원고 생성 / 부분 다시 쓰기 / 상품명
- `core/checks.py` — 자동 점검 (개수, 입력에 없는 실측 숫자·컬러, 가짜 후기, 금지 표현)
- `core/templates.py` — 최종 출력 양식 (기존 빌더와 동일)
- `core/exporter.py` — HWP 파일

## 개발
```bash
python -m venv .venv && .venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m unittest discover -s . -p "test_*.py"
.venv\Scripts\streamlit run app.py
```
테스트는 가짜 AI 응답으로 돌아가므로 API 키가 필요 없습니다.
