"""최종 출력 양식. 기존 페이지빌더(V5)의 출력 순서·HTML·구분선·사이즈팁 표기를 그대로 옮겼다.

양식을 바꾸면 쇼핑몰에 붙여 넣는 소스가 달라지므로, 문구·태그를 수정할 때는
tests/test_templates.py의 기준 출력도 함께 확인한다.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

MD_KEYS = ("choice", "fabric", "fit", "occasion")
MD_TITLES = {
    "choice": "[이 상품을 초이스한 이유입니다.]",
    "fabric": "[원단과 두께 체감에 대하여]",
    "fit": "[체형과 핏, 사이즈 선택 가이드]",
    "occasion": "[이렇게 입는 날이 많아집니다]",
}
TIP_KEYS = ("55", "66", "66half", "77")
TIP_HEADERS = {
    "55": "ㅇ55 (90) 160cm 50kg",
    "66": "ㅇ66 (95) 162cm 55kg",
    "66half": "ㅇ66반 (95) 163cm 59kg",
    "77": "ㅇ77 (100) 161cm 62kg",
}
TIP_PROFILES = {
    "55": "55(90), 160cm 50kg",
    "66": "66(95), 162cm 55kg",
    "66half": "66반(95), 163cm 59kg",
    "77": "77(100), 161cm 62kg",
}

DEFAULT_SIZE = "FREE 사이즈로 77까지 추천드립니다."
DEFAULT_WASHING = "드라이클리닝, 단독 울세탁, 손세탁 권장. 건조기 사용 금지"
DEFAULT_TARGET = "4050 여성"

DIVIDER_MARKER = "────────────────────────────────────────"

FIXED_HTML_HEAD = (
    '<meta http-equiv="X-UA-Compatible" content="IE=edge,chrome=1">\n'
    '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
    '<link href="http://fonts.googleapis.com/css?family=Roboto" rel="stylesheet" type="text/css">\n'
    '<link href="http://netdna.bootstrapcdn.com/font-awesome/4.3.0/css/font-awesome.min.css" rel="stylesheet" type="text/css">\n'
    '<link href="/SRC2/cssmtmenu/style.css" rel="stylesheet" type="text/css">\n'
    '<link href="//spoqa.github.io/spoqa-han-sans/css/SpoqaHanSans-kr.css" rel="stylesheet" type="text/css">\n'
    '<link href="//misharp.co.kr/subtap.css" rel="stylesheet" type="text/css">'
)


# ─────────────────────────────────────────────
# 입력값 정리
# ─────────────────────────────────────────────
def compact(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def split_colors(color_text: str) -> List[str]:
    """'1 블랙 2 네이비', '블랙/네이비', '블랙, 네이비' 모두 지원."""
    if not (color_text or "").strip():
        return []
    text = color_text.replace(" / ", "\n").replace("/", "\n").replace(",", "\n")
    result = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        for part in re.split(r"(?=\s*\d+\s+[가-힣a-zA-Z])", line):
            part = re.sub(r"^\s*\d+\s*", "", part).strip()
            if part:
                result.append(part)
    return result


def count_colors(color_text: str) -> int:
    return len(split_colors(color_text))


def apply_color_count_to_name(product_name: str, color_text: str) -> str:
    """상품명 끝에 '(N color)'를 붙인다. 이미 붙어 있으면 개수만 고친다."""
    name = compact(product_name)
    name = re.sub(r"\(\s*\d*\s*color\s*\)", "", name, flags=re.I).strip()
    count = count_colors(color_text)
    suffix = f"({count} color)" if count > 0 else ""
    if not name:
        return suffix  # 스펙 문서 양식처럼 상품명 자리를 비워 두고 컬러 수만 표시
    return f"{name} {suffix}".strip()


def extract_lines_with_digits(text: str) -> List[str]:
    return [line.strip() for line in (text or "").splitlines() if line.strip() and re.search(r"\d", line)]


def format_measurement_lines(lines: List[str]) -> str:
    if not lines:
        return "실측사이즈 정보를 입력해 주세요."
    formatted = []
    for line in lines:
        line = re.sub(r"\s*\(?\s*단위\s*[:：]?\s*cm\s*\)?$", "", line).strip()
        for label in ["XL", "L", "M", "S", "F"]:
            line = re.sub(rf"\s+{label}\s+", f"<br>{label} ", line)
        line = re.sub(r"\s+", " ", line)
        formatted.append(line)
    return "<br>".join(formatted) + " (단위: cm)"


def natural_wrap(text: str, max_chars: int = 24) -> List[str]:
    """MD원고 HTML용 줄바꿈. 내용을 지우지 않고 공백 위치에서만 24자 안팎으로 끊는다."""
    lines = []
    for paragraph in str(text or "").split("\n"):
        current = ""
        for word in paragraph.split():
            candidate = word if not current else current + " " + word
            if current and len(candidate) > max_chars:
                lines.append(current)
                current = word
            else:
                current = candidate
        if current:
            lines.append(current)
    return lines


# ─────────────────────────────────────────────
# 원고 데이터 정리
# ─────────────────────────────────────────────
def normalize_recommend_line(text: str) -> str:
    text = re.sub(r"^\s*[▪•\-]\s*", "", compact(text)).rstrip(".。 ")
    if text.endswith("분"):
        return text
    text = re.sub(r"\s*(분께|추천합니다|추천드립니다|권해드립니다|적합합니다|잘 어울립니다|좋습니다)$", "", text).strip()
    return text if text.endswith("분") else text + " 분"


def clean_sentence(text: str) -> str:
    text = compact(text).strip('"“”')
    text = re.sub(r"^[\-•▪\s]+", "", text)
    return re.sub(r",\.+$", ".", text)


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=\S)")


def split_sentences(text: str) -> List[str]:
    return [s.strip() for s in _SENTENCE_END.split(compact(text)) if s.strip()]


def split_ai_copy(copy: Dict[str, Any]) -> Dict[str, Any]:
    """AI가 여러 문장을 한 항목에 몰아 쓴 경우 출력 양식(한 줄 = 한 문장/문단)에 맞게 나눈다.

    MD가 직접 고친 값에는 쓰지 않는다(사용자가 정한 줄바꿈 존중).
    """
    out = dict(copy)
    out["material_desc_lines"] = [s for x in copy["material_desc_lines"] for s in split_sentences(x)]
    out["size_tips"] = {k: [s for x in v for s in split_sentences(x)] for k, v in copy["size_tips"].items()}
    md = {}
    for key, paragraphs in copy["md_sections"].items():
        if len(paragraphs) == 1 and len(split_sentences(paragraphs[0])) >= 3:
            sentences = split_sentences(paragraphs[0])
            paragraphs = [" ".join(sentences[i:i + 2]) for i in range(0, len(sentences), 2)]
        md[key] = paragraphs
    out["md_sections"] = md
    return out


def normalize_copy(raw: Dict[str, Any]) -> Dict[str, Any]:
    """LLM 응답(또는 사용자가 편집한 값)을 출력용 구조로 정리한다. 없는 내용을 채워 넣지 않는다."""
    raw = raw if isinstance(raw, dict) else {}

    def as_list(value) -> List[str]:
        if isinstance(value, str):
            value = value.splitlines()
        return [clean_sentence(x) for x in (value or []) if clean_sentence(x)]

    faqs = []
    for item in raw.get("faqs") or []:
        if not isinstance(item, dict):
            continue
        q = re.sub(r"^(?:Q\.\s*)+", "", compact(item.get("q")), flags=re.I)
        a = re.sub(r"^(?:A\.\s*)+", "", compact(item.get("a")), flags=re.I)
        if q or a:
            faqs.append({"q": q, "a": a})

    md_raw = raw.get("md_sections") if isinstance(raw.get("md_sections"), dict) else {}
    tips_raw = raw.get("size_tips") if isinstance(raw.get("size_tips"), dict) else {}
    return {
        "material_desc_lines": as_list(raw.get("material_desc_lines")),
        "recommend_lines": [normalize_recommend_line(x) for x in as_list(raw.get("recommend_lines"))],
        "review_lines": as_list(raw.get("review_lines")),
        "faqs": faqs,
        "md_sections": {k: as_list(md_raw.get(k)) for k in MD_KEYS},
        "size_tips": {k: as_list(tips_raw.get(k)) for k in TIP_KEYS},
    }


# ─────────────────────────────────────────────
# HTML 블록
# ─────────────────────────────────────────────
def render_text_source(copy: Dict[str, Any]) -> str:
    rec_lines = "".join(f"▪ {x}<br>\n" for x in copy["recommend_lines"])
    review_lines = "".join(f"{x}<br>\n" for x in copy["review_lines"])
    faq_parts = []
    for idx, faq in enumerate(copy["faqs"]):
        faq_parts.append(f"Q. {faq['q']}<br>\n")
        faq_parts.append(f"A. {faq['a']}<br>\n")
        if idx < len(copy["faqs"]) - 1:
            faq_parts.append("<br>\n")
    return (
        '<div style="text-align:center;">\n'
        '<h3 style="margin-bottom:0;">\n'
        "✓ 이런 분께 추천해요!</h3>\n"
        "<br>\n"
        '<p><span style="font-size:14px; line-height:1.8;">\n'
        + rec_lines
        + "</span></p></div>\n"
        "<br><br><br><br>\n\n"
        '<div style="text-align:center;">\n'
        '<h3 style="margin-bottom:0;">\n'
        "✓ 착용 전 체크 포인트 (모델/스텝/MD 참고)</h3>\n"
        "<br>\n"
        '<p><span style="font-size:14px; line-height:1.8;">\n'
        + review_lines
        + "</span></p></div>\n"
        "<br><br><br>\n\n"
        + DIVIDER_MARKER + "\n\n"
        '<div style="text-align:center;">\n'
        '<h3 style="margin-bottom:0;">\n'
        "✓ (FAQ) 이 상품, 이게 궁금해요!</h3>\n"
        "<br>\n"
        '<p><span style="font-size:14px; line-height:1.4;">\n'
        + "".join(faq_parts)
        + "</span></p></div>\n"
        "<br><br><br><br>"
    )


def render_subsc_html(display_name: str, copy: Dict[str, Any]) -> str:
    md = copy["md_sections"]

    def join_md(lines):
        return "".join(part + "<br>\n" for x in lines for part in natural_wrap(x, max_chars=24))

    blocks = []
    for idx, key in enumerate(MD_KEYS):
        block = f'<strong style="font-weight:700 !important;">{MD_TITLES[key]}</strong><br>\n' + join_md(md[key])
        blocks.append(block)
    return (
        '<div id="subsc">\n'
        "<h3>" + display_name + "</h3>\n"
        "<p>\n"
        + "<br>\n".join(blocks)
        + "\n</p></div>"
    )


def build_subtap_html(spec: Dict[str, Any], material_desc_lines: List[str]) -> str:
    material_line = compact(spec.get("material"))
    washing = compact(spec.get("washing")) or "상품 케어라벨의 세탁 안내를 확인해 주세요."
    size_tip = (spec.get("size") or "").strip() or DEFAULT_SIZE
    measurement_html = format_measurement_lines(spec.get("measurement_lines") or [])
    desc_html = "<br>\n\t\t\t\t\t\t\t\t\t".join(material_desc_lines) + "<br>"
    return (
        '<div id="Subtap">\n'
        '\t<div id="header2" role="banner">\n'
        '\t\t<nav class="nav" role="navigation">\n'
        '\t\t\t<ul class="nav__list">\n'
        "\t\t\t\t<li>\n"
        '\t\t\t\t\t<input id="group-1" type="checkbox" hidden="">\n'
        '\t\t\t\t\t<label for="group-1" style="border-top-color: rgb(204, 204, 204); border-top-width: 1px; border-top-style: solid;">\n'
        '\t\t\t\t\t\t<p class="fa fa-angle-right"></p>소재 정보</label>\n'
        '\t\t\t\t\t<ul class="group-list">\n'
        "\t\t\t\t\t\t<li>\n"
        '\t\t\t\t\t\t\t<a href="#">\n'
        "\t\t\t\t\t\t\t\t<h3>소재 : " + material_line + "</h3>\n"
        "\t\t\t\t\t\t\t\t<p>\n"
        "\t\t\t\t\t\t\t\t\t" + desc_html + "\n"
        "\t\t\t\t\t\t\t\t</p>\n"
        "\t\t\t\t\t\t\t\t<h3>세탁방법</h3>\n"
        "\t\t\t\t\t\t\t\t<p>" + washing + "</p>\n"
        "\t\t\t\t\t\t\t</a>\n"
        "\t\t\t\t\t\t</li>\n"
        "\t\t\t\t\t</ul>\n"
        "\t\t\t\t</li>\n"
        "\t\t\t\t<li>\n"
        '\t\t\t\t\t<input id="group-2" type="checkbox" hidden="">\n'
        '\t\t\t\t\t<label for="group-2">\n'
        '\t\t\t\t\t\t<p class="fa fa-angle-right"></p>사이즈 정보</label>\n'
        '\t\t\t\t\t<ul class="group-list gray">\n'
        "\t\t\t\t\t\t<li>\n"
        '\t\t\t\t\t\t\t<a href="#">\n'
        "\t\t\t\t\t\t\t\t<h3>사이즈 TIP</h3>\n"
        "\t\t\t\t\t\t\t\t<p>" + size_tip + "</p>\n"
        "\t\t\t\t\t\t\t\t<h3>길이 TIP</h3>\n"
        "\t\t\t\t\t\t\t\t<p>실제 기장감은 키와 체형에 따라 달라집니다.\n"
        "<br> 입력된 상품의 총장 및 실측사이즈를 참고해 주세요.</p>\n"
        "\t\t\t\t\t\t\t</a>\n"
        "\t\t\t\t\t\t</li>\n"
        "\t\t\t\t\t</ul>\n"
        "\t\t\t\t</li>\n"
        "\t\t\t\t<li>\n"
        '\t\t\t\t\t<input id="group-3" type="checkbox" hidden="">\n'
        '\t\t\t\t\t<label for="group-3">\n'
        '\t\t\t\t\t\t<p class="fa fa-angle-right"></p>실측 사이즈</label>\n'
        '\t\t\t\t\t<ul class="group-list">\n'
        "\t\t\t\t\t\t<li>\n"
        '\t\t\t\t\t\t\t<a href="#">\n'
        "\t\t\t\t\t\t\t\t<p>" + measurement_html + "</p>\n"
        "\t\t\t\t\t\t\t</a>\n"
        "\t\t\t\t\t\t</li>\n"
        "\t\t\t\t\t</ul>\n"
        "\t\t\t\t</li>\n"
        "\t\t\t\t<li>\n"
        '\t\t\t\t\t<input id="group-5" type="checkbox" hidden="">\n'
        '\t\t\t\t\t<label for="group-5"><span class="fa fa-angle-right"></span>\n'
        '\t\t\t\t\t\t<a href="#crema-product-fit-1" style="padding: 0px; box-shadow:none; background:#f7f7f7;">실측사이즈 재는방법</a></label>\n'
        "\t\t\t\t</li>\n"
        "\t\t\t</ul>\n"
        "\t\t</nav>\n"
        "\t</div>\n"
        "</div>"
    )


# ─────────────────────────────────────────────
# 최종 원고
# ─────────────────────────────────────────────
def render_output(spec: Dict[str, Any], copy: Dict[str, Any]) -> str:
    """화면 입력값(spec)과 원고(copy)로 최종 TXT를 만든다."""
    out_spec = dict(spec)
    out_spec["display_name"] = apply_color_count_to_name(spec.get("product_name", ""), spec.get("color", ""))
    out_spec["measurement_lines"] = extract_lines_with_digits(spec.get("measurements", ""))
    return assemble_final_output(out_spec, copy)


def assemble_final_output(spec: Dict[str, Any], copy: Dict[str, Any]) -> str:
    display_name = spec.get("display_name") or compact(spec.get("product_name"))
    material_line = compact(spec.get("material"))
    source_block = (
        FIXED_HTML_HEAD + "\n\n"
        + render_subsc_html(display_name, copy) + "\n\n"
        + build_subtap_html(spec, copy["material_desc_lines"])
    )

    lines = [
        "상품명 : " + display_name,
        "",
        "컬러 : " + compact(spec.get("color")),
        "사이즈 : " + compact(spec.get("size")),
        "소재 : " + material_line,
        "소재설명 : " + " ".join(copy["material_desc_lines"]),
        "제조국 : " + (compact(spec.get("country")) or "미입력 (확인 필요)"),
        "",
        "○ 포인트 코멘트",
        "-",
    ]
    lines += [""] * 9
    lines += [
        "-",
        "",
        "---------------------------------",
        "텍스트 소스",
        "---------------------------------",
        "",
        render_text_source(copy),
        "",
        "----------------------------------",
        "MD원고(상품 설명 소스)",
        "----------------------------------",
        source_block,
        "",
        "-----------------",
        "사이즈 팁",
        "-----------------",
        "",
    ]
    for idx, key in enumerate(TIP_KEYS):
        lines.append(TIP_HEADERS[key])
        lines.extend(copy["size_tips"][key])
        if idx < len(TIP_KEYS) - 1:
            lines.append("")
    return "\n".join(lines).strip()
