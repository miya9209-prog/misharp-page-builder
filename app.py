"""MISHARP PAGE BUILDER — 상품 스펙 문서 + 사진 → 상세페이지 원고 (TXT / HWP 다운로드).

흐름: ① 자료 올리기 → ② 상품 정보 확인 → ③ 원고 확인·수정 → ④ 다운로드
"""
from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from typing import Any, Dict, List

import streamlit as st


def _reload_core_if_changed() -> None:
    """Streamlit Cloud는 새 코드를 받아도 예전에 읽은 core 모듈을 그대로 쓴다(2026-12-02 ImportError).
    core 파일이 처음 읽은 뒤에 바뀌었으면 모두 지우고 새로 읽게 한다."""
    pkg = sys.modules.get("core")
    if pkg is None:
        return
    stamp = getattr(pkg, "IMPORTED_AT", 0)
    names = [n for n in sys.modules if n == "core" or n.startswith("core.")]
    for name in names:
        path = getattr(sys.modules[name], "__file__", None)
        if path and os.path.exists(path) and os.path.getmtime(path) > stamp:
            for n in names:
                sys.modules.pop(n, None)
            return


_reload_core_if_changed()

from core import ai, checks  # noqa: E402
from core.doc_reader import SUPPORTED_EXTENSIONS, DocReadError, read_document  # noqa: E402
from core.exporter import result_to_hwp_bytes, safe_file_stem  # noqa: E402
from core.llm import LLMError, image_to_data_url, make_client  # noqa: E402
from core.templates import (  # noqa: E402
    MD_KEYS, MD_TITLES, POINT_KEYS, POINT_TITLES, TIP_HEADERS, TIP_KEYS, apply_color_count_to_name, render_output,
)

st.set_page_config(page_title="PAGE BUILDER", page_icon="📝", layout="wide")


# ─────────────────────────────────────────────
# 로그 (원문 오류는 파일에만)
# ─────────────────────────────────────────────
def _setup_logging() -> None:
    log = logging.getLogger("page_builder")
    if log.handlers:
        return
    log.setLevel(logging.INFO)
    try:
        os.makedirs("logs", exist_ok=True)
        handler = RotatingFileHandler("logs/page_builder.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    except OSError:
        handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)


_setup_logging()


def _secret(name: str) -> str:
    try:
        return str(st.secrets.get(name, "") or "")
    except Exception:  # secrets.toml이 없는 로컬 실행
        return os.environ.get(name, "")


API_KEY = _secret("OPENAI_API_KEY")
MODEL = ai.resolve_model(_secret("OPENAI_MODEL"))


MAX_PHOTOS = 10  # 디테일 컷(소매 안감, 포켓 등)까지 보도록
MODEL_OPTIONS = ["gpt-5", "gpt-4.1", "gpt-5-mini", "gpt-4o"]


def model() -> str:
    return st.session_state.get("model_choice") or MODEL


@st.cache_resource(show_spinner=False)
def _client(key: str):
    return make_client(key)


# ─────────────────────────────────────────────
# 상태
# ─────────────────────────────────────────────
PARTS_SIMPLE = ["material_desc_lines", "recommend_lines", "review_lines"]
SS = st.session_state
SS.setdefault("nonce", 0)
SS.setdefault("products", [])          # 문서에서 읽은 상품 목록
SS.setdefault("photo_note", "")
SS.setdefault("copy", None)            # 현재 원고
SS.setdefault("names", [])
SS.setdefault("visual_photo_ids", None)
SS.setdefault("flash", [])
if "initialized" not in SS:
    SS.initialized = True
    SS.pending_spec = ai.empty_spec()  # 다음 실행 때 입력 칸에 넣을 값 (apply_pending이 꺼내 씀)


def _lines(text: str) -> List[str]:
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


def apply_pending() -> None:
    """위젯이 그려지기 전에 대기 중인 값을 입력 칸에 넣는다(Streamlit 위젯 규칙)."""
    spec = SS.pop("pending_spec", None)
    if spec is not None:
        for key, _ in ai.SPEC_FIELDS:
            SS[f"spec_{key}"] = spec.get(key, "")
        SS["spec_visual"] = "\n".join(spec.get("visual_details") or [])
    copy = SS.pop("pending_copy", None)
    if copy is not None:
        SS.copy = copy
        for part in PARTS_SIMPLE:
            SS[f"edit_{part}"] = "\n".join(copy[part])
        for key in MD_KEYS:
            SS[f"edit_md_{key}"] = "\n".join(copy["md_sections"][key])
        for key in TIP_KEYS:
            SS[f"edit_tip_{key}"] = "\n".join(copy["size_tips"][key])
        for key in POINT_KEYS:
            SS[f"edit_point_{key}"] = "\n".join(copy.get("point_comment", {}).get(key, []))
        for i in range(4):
            faq = copy["faqs"][i] if i < len(copy["faqs"]) else {"q": "", "a": ""}
            SS[f"edit_faq_q{i}"] = faq["q"]
            SS[f"edit_faq_a{i}"] = faq["a"]


def current_spec() -> Dict[str, Any]:
    spec = {key: SS.get(f"spec_{key}", "") for key, _ in ai.SPEC_FIELDS}
    spec["visual_details"] = _lines(SS.get("spec_visual", ""))
    return spec


def current_copy() -> Dict[str, Any]:
    from core.templates import normalize_copy

    raw = {part: _lines(SS.get(f"edit_{part}", "")) for part in PARTS_SIMPLE}
    raw["md_sections"] = {k: _lines(SS.get(f"edit_md_{k}", "")) for k in MD_KEYS}
    raw["size_tips"] = {k: _lines(SS.get(f"edit_tip_{k}", "")) for k in TIP_KEYS}
    raw["point_comment"] = {k: _lines(SS.get(f"edit_point_{k}", "")) for k in POINT_KEYS}
    raw["faqs"] = [{"q": SS.get(f"edit_faq_q{i}", ""), "a": SS.get(f"edit_faq_a{i}", "")} for i in range(4)]
    return normalize_copy(raw)


def flash(kind: str, text: str) -> None:
    SS.flash.append((kind, text))


def photo_urls(files) -> List[str]:
    urls = []
    for f in files or []:
        try:
            urls.append(image_to_data_url(f.getvalue()))
        except Exception:
            flash("warning", f"사진 '{f.name}'을(를) 열 수 없어 제외했습니다. JPG/PNG로 다시 저장해 올려 주세요.")
    return urls


def run_ai(label: str, fn):
    """AI 작업 공통 처리: 스피너 + 한국어 오류."""
    if not API_KEY:
        st.error("OpenAI 키가 없습니다. Streamlit 앱 Settings → Secrets에 OPENAI_API_KEY를 넣어 주세요.")
        return None
    try:
        with st.spinner(label):
            return fn(_client(API_KEY))
    except LLMError as exc:
        st.error(str(exc))
    except Exception:
        logging.getLogger("page_builder").exception("예상하지 못한 오류")
        st.error("처리 중 예상하지 못한 문제가 생겼습니다. 다시 시도해 주세요. 반복되면 logs/page_builder.log를 전달해 주세요.")
    return None


def reset_all() -> None:
    SS.nonce += 1
    SS.products, SS.photo_note, SS.names, SS.visual_photo_ids = [], "", [], None
    SS.copy = None
    SS.pending_spec = ai.empty_spec()
    for key in [k for k in SS.keys() if str(k).startswith(("edit_", "doc_text_", "additional_"))]:
        del SS[key]


apply_pending()

# ─────────────────────────────────────────────
# 화면
# ─────────────────────────────────────────────
st.markdown(
    "<style>div[data-testid='stButton'] > button, div[data-testid='stDownloadButton'] > button {min-height: 44px;}</style>",
    unsafe_allow_html=True,
)
head_l, head_r = st.columns([4, 1], vertical_alignment="bottom")
with head_l:
    st.title("MISHARP PAGE BUILDER")
    st.caption("상품 스펙 문서와 사진을 올리면 상세페이지 원고를 만들어 드립니다.")
with head_r:
    st.button("새 상품 시작", on_click=reset_all, width="stretch")

if not API_KEY:
    st.warning("OpenAI 키가 아직 연결되지 않았습니다. share.streamlit.io → 이 앱 ⋮ → Settings → Secrets에 "
               '`OPENAI_API_KEY = "sk-..."` 를 넣고 저장해 주세요. (입력 화면은 미리 볼 수 있습니다)')

for kind, text in SS.flash:
    getattr(st, kind)(text)
SS.flash = []

nonce = SS.nonce

# ① 자료 올리기 ─────────────────────────────────
st.subheader("① 자료 올리기")
up_l, up_r = st.columns(2)
with up_l:
    doc_file = st.file_uploader(
        "상품 스펙 문서 (한글 .hwp/.hwpx, 워드, PDF, 텍스트)", type=list(SUPPORTED_EXTENSIONS), key=f"doc_{nonce}"
    )
    with st.expander("문서 대신 내용을 직접 붙여넣기"):
        pasted = st.text_area("스펙 내용", height=160, key=f"doc_text_{nonce}", label_visibility="collapsed",
                              placeholder="상품명, 컬러, 소재 혼용률, 실측, 특징 등을 붙여 넣으세요.")
with up_r:
    photos = st.file_uploader("상품 사진 (여러 장 가능, 최대 10장 사용)", type=["jpg", "jpeg", "png", "webp"],
                              accept_multiple_files=True, key=f"photos_{nonce}")
    if photos:
        st.image([p.getvalue() for p in photos[:MAX_PHOTOS]], width=90)

if st.button("자료 읽기 → 상품 정보 채우기", type="primary", width="stretch",
             disabled=not (doc_file or (pasted or "").strip() or photos)):
    doc_text = ""
    try:
        if doc_file:
            doc_text = read_document(doc_file.name, doc_file.getvalue())
        if (pasted or "").strip():
            doc_text = (doc_text + "\n\n" + pasted).strip()
    except DocReadError as exc:
        st.error(str(exc))
        st.stop()
    urls = photo_urls(photos[:MAX_PHOTOS] if photos else [])

    def _read(client):
        found = ai.read_spec(client, model(), doc_text, urls, doc_file.name if doc_file else "")
        first = found["products"][0]
        # 스펙 문서에 상품명이 비어 있는 경우가 많다(예: '/ 상품명 : (2 color)'). 바로 이름 후보를 띄운다.
        found["names"] = [] if first.get("product_name") else ai.suggest_names(client, model(), ai.naming_features(first))
        return found

    result = run_ai("문서와 사진을 읽는 중입니다... (20~40초)", _read)
    if result:
        SS.names = result["names"] or SS.names
        SS.products = result["products"]
        SS.photo_note = result["photo_match_note"]
        SS.visual_photo_ids = tuple(p.file_id for p in photos[:MAX_PHOTOS]) if photos else None
        SS.pending_spec = SS.products[0]
        flash("success", f"상품 정보를 채웠습니다. 아래 ② 내용을 확인하고 틀린 부분을 고쳐 주세요."
              + (f" (문서에서 상품 {len(SS.products)}개를 찾았습니다)" if len(SS.products) > 1 else "")
              + (" 문서에 상품명이 없어 이름 후보 20개를 만들어 두었습니다." if result["names"] else ""))
        st.rerun()

if len(SS.products) > 1:
    names = [p.get("product_name") or f"상품 {i + 1}" for i, p in enumerate(SS.products)]
    pick = st.selectbox("문서에 상품이 여러 개 있습니다. 원고를 만들 상품을 고르세요.", range(len(names)),
                        format_func=lambda i: names[i], key="product_pick")
    if SS.photo_note:
        st.info("사진-상품 매칭: " + SS.photo_note)
    if st.button("이 상품으로 바꾸기"):
        SS.pending_spec = SS.products[pick]
        SS.copy = None
        st.rerun()

st.divider()

# ② 상품 정보 확인 ───────────────────────────────
st.subheader("② 상품 정보 확인")
st.caption("문서에서 읽은 값입니다. 혼용률·실측·제조국은 꼭 확인해 주세요. 빈 칸은 원고에 쓰이지 않습니다.")
f_l, f_r = st.columns(2)
with f_l:
    st.text_input("상품명 (컬러 수는 자동으로 붙습니다)", key="spec_product_name")
    st.text_input("카테고리", key="spec_category", placeholder="예: 니트, 자켓, 팬츠, 원피스")
    st.text_input("컬러", key="spec_color", placeholder="예: 1 아이보리 2 연그레이 3 블랙")
    st.text_area("사이즈", key="spec_size", height=68)
    st.text_input("소재(혼용률)", key="spec_material", placeholder="예: 울6 텐셀45 레이온37 나일론12")
    st.text_area("소재 특징", key="spec_material_desc", height=80, placeholder="예: 부드러운 촉감, 은은한 광택, 구김 적음")
    st.text_input("제조국", key="spec_country")
    st.text_area("실측사이즈 (사이즈별 한 줄)", key="spec_measurements", height=110,
                 placeholder="예: F 어깨단면 40 / 가슴둘레 112 / 소매길이 58 / 총장 66")
with f_r:
    st.text_input("디테일 특징", key="spec_detail_tip", placeholder="예: 브이넥, 타이 탈부착, 앞 절개라인")
    st.text_input("핏/실루엣", key="spec_fit", placeholder="예: 여유 있는 박스핏")
    st.text_area("주요 어필 포인트", key="spec_appeal_points", height=80)
    st.text_area("실착 메모 (모델·직원이 실제로 입어본 내용이 있을 때만)", key="spec_wear_notes", height=68)
    st.text_area("기타 특징", key="spec_etc", height=68)
    st.text_input("타겟", key="spec_target")
    st.text_input("세탁방법", key="spec_washing")
    st.text_area("사진에서 보이는 외관 (한 줄에 하나, 틀린 줄은 지워 주세요)", key="spec_visual", height=110)

spec = current_spec()
display_name = apply_color_count_to_name(spec["product_name"], spec["color"])
if display_name:
    st.caption(f"출력 상품명: **{display_name}**")

with st.expander("상품명 제안 받기 (20개)", expanded=bool(SS.names) and not spec["product_name"].strip()):
    features = st.text_area("상품 주요 특징", value=ai.naming_features(spec), height=80)
    if st.button("상품명 제안"):
        names = run_ai("상품명을 만드는 중입니다...", lambda c: ai.suggest_names(c, model(), features))
        if names:
            SS.names = names
    if SS.names:
        chosen = st.radio("마음에 드는 이름을 고르세요", SS.names, key="name_pick")
        if st.button("이 이름을 상품명으로 쓰기"):
            SS.pending_spec = dict(current_spec(), product_name=chosen)
            st.rerun()

additional = st.text_area("추가 요청 (선택)", height=68, key=f"additional_{nonce}",
                          placeholder="예: 출근룩보다 주말 나들이 느낌으로, FAQ에 세탁 질문 넣어 주세요")

spec_issues = checks.check_spec(spec)
if spec_issues:
    st.warning("확인해 주세요: " + " / ".join(spec_issues))

if st.button("원고 만들기" if SS.copy is None else "원고 처음부터 다시 만들기", type="primary",
             width="stretch"):
    def _generate(client):
        work_spec = dict(spec)
        photo_ids = tuple(p.file_id for p in photos[:MAX_PHOTOS]) if photos else None
        if photos and not work_spec["visual_details"] and SS.visual_photo_ids != photo_ids:
            work_spec["visual_details"] = ai.read_visual_details(client, model(), photo_urls(photos[:MAX_PHOTOS]))
            SS.visual_photo_ids = photo_ids
        # 2026-12-08 MD: 포인트 원고는 원본 사진을 함께 보고 쓴다(예전 Claude 작업 방식).
        point_photos = photo_urls(photos[:MAX_PHOTOS]) if photos else None
        return work_spec, ai.generate_full(client, model(), work_spec, additional, point_photos)

    result = run_ai("원고를 쓰고 자동 점검 후 다듬는 중입니다... (40초~1분 30초)", _generate)
    if result:
        work_spec, new_copy = result
        if work_spec["visual_details"] != spec["visual_details"]:
            SS.pending_spec = work_spec
        SS.pending_copy = new_copy
        flash("success", "원고를 만들었습니다. ③에서 확인하고 필요한 부분만 고쳐 주세요.")
        st.rerun()

# ③ 원고 확인·수정 ───────────────────────────────
if SS.copy is not None:
    st.divider()
    st.subheader("③ 원고 확인·수정")
    st.caption("칸 안의 글을 직접 고치면 바로 다운로드에 반영됩니다. MD원고는 칸의 한 줄이 출력의 한 줄 그대로입니다(줄바꿈도 그대로). FAQ 답은 문장마다 한 줄로 나갑니다.")

    def rewrite_box(part: str, key_suffix: str) -> None:
        c1, c2 = st.columns([4, 1], vertical_alignment="bottom")
        with c1:
            instruction = st.text_input("AI에게 이 부분만 다시 쓰게 하기 (요청사항, 선택)", key=f"rw_{key_suffix}",
                                        placeholder="예: 더 짧게, 출근룩 위주로, 77 체형 이야기를 넣어서")
        with c2:
            if st.button("다시 쓰기", key=f"rwbtn_{key_suffix}", width="stretch"):
                new_copy = run_ai("이 부분을 다시 쓰는 중입니다...",
                                  lambda c: ai.rewrite_part(c, model(), current_spec(), current_copy(), part, instruction))
                if new_copy:
                    SS.pending_copy = new_copy
                    st.rerun()

    tab_point, tab_md, tab_rec, tab_faq, tab_mat = st.tabs(["포인트 코멘트", "MD원고", "추천·체크포인트", "FAQ", "소재설명·사이즈팁"])
    with tab_point:
        st.caption("포토샵 이미지에 올라가는 짧은 문구입니다. 헤드라인은 후킹 문구 후보(한 줄에 하나, ' / '는 줄바꿈 자리)이니 "
                   "골라 쓰세요. 상품명은 자동으로 붙습니다. '6. 길이·핏'은 비어 있으면 출력되지 않습니다. '1. 동영상'은 빈칸으로 나갑니다.")
        for key in POINT_KEYS:
            st.markdown(f"**{POINT_TITLES[key]}**")
            st.text_area(POINT_TITLES[key], key=f"edit_point_{key}", height=80, label_visibility="collapsed")
        rewrite_box("point_comment", "point")
    with tab_md:
        for key in MD_KEYS:
            st.markdown(f"**{MD_TITLES[key]}**")
            st.text_area(MD_TITLES[key], key=f"edit_md_{key}", height=150, label_visibility="collapsed")
            rewrite_box(f"md_sections.{key}", f"md_{key}")
    with tab_rec:
        st.markdown("**✓ 이런 분께 추천해요!** (4줄, '~분'으로 끝)")
        st.text_area("추천", key="edit_recommend_lines", height=130, label_visibility="collapsed")
        rewrite_box("recommend_lines", "rec")
        st.markdown("**✓ 착용 전 체크 포인트** (4줄, 출력할 때 따옴표가 붙습니다)")
        st.text_area("체크포인트", key="edit_review_lines", height=150, label_visibility="collapsed")
        rewrite_box("review_lines", "rev")
    with tab_faq:
        for i in range(4):
            st.text_input(f"Q{i + 1}", key=f"edit_faq_q{i}")
            st.text_area(f"A{i + 1}", key=f"edit_faq_a{i}", height=80)
        rewrite_box("faqs", "faq")
    with tab_mat:
        st.markdown("**소재설명** (3문장)")
        st.text_area("소재설명", key="edit_material_desc_lines", height=110, label_visibility="collapsed")
        rewrite_box("material_desc_lines", "mat")
        st.markdown("**사이즈 팁** (체형별 2문장)")
        for key in TIP_KEYS:
            st.text_area(TIP_HEADERS[key], key=f"edit_tip_{key}", height=80)
        rewrite_box("size_tips", "tip")

    copy_now = current_copy()
    issues = checks.review_copy(copy_now, current_spec())
    if issues:
        with st.expander(f"자동 점검: 확인할 항목 {len(issues)}개 (다운로드는 가능합니다)", expanded=True):
            for issue in issues:
                st.write("• " + issue)
            if st.button("AI로 이 항목들 고치기"):
                fixed = run_ai("점검 항목을 고치는 중입니다...",
                               lambda c: ai.fix_issues(c, model(), current_spec(), copy_now, issues))
                if fixed:
                    SS.pending_copy = fixed
                    flash("info", "점검 항목을 고쳤습니다. 바뀐 내용을 다시 확인해 주세요.")
                    st.rerun()
    else:
        st.success("자동 점검 통과: 개수·실측 숫자·컬러·금지 표현에 문제가 없습니다.")

    # ④ 다운로드 ─────────────────────────────────
    st.divider()
    st.subheader("④ 다운로드")
    output = render_output(current_spec(), copy_now)
    stem = safe_file_stem(apply_color_count_to_name(current_spec()["product_name"], current_spec()["color"]))
    d1, d2 = st.columns(2)
    with d1:
        st.download_button("TXT 다운로드", data=output.encode("utf-8"), file_name=f"{stem}_output.txt",
                           mime="text/plain", width="stretch")
    with d2:
        st.download_button("HWP 다운로드", data=result_to_hwp_bytes(output), file_name=f"{stem}_output.hwp",
                           mime="application/x-hwp", width="stretch")
    with st.expander("최종 출력 미리보기", expanded=False):
        st.code(output, language=None, wrap_lines=True)

st.divider()
with st.expander("관리자 설정"):
    options = MODEL_OPTIONS if MODEL in MODEL_OPTIONS else [MODEL] + MODEL_OPTIONS
    st.selectbox("AI 모델 (이 화면에서만 적용, 기본값은 Secrets의 OPENAI_MODEL)", options,
                 index=options.index(MODEL), key="model_choice")
st.caption("© made by MISHARP, MIYAWA. All rights reserved.")
