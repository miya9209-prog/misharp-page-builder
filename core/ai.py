"""AI 작업 단위: 문서 읽기 → 원고 생성 → 부분 다시 쓰기 → 점검 문제 고치기 → 상품명 제안."""
from __future__ import annotations

import copy as _copy
import json
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from core import prompts, schemas
from core.llm import call_json
from core.templates import (
    DEFAULT_SIZE,
    DEFAULT_TARGET,
    DEFAULT_WASHING,
    MD_KEYS,
    POINT_KEYS,
    POINT_LIMITS,
    TIP_KEYS,
    compact,
    extract_lines_with_digits,
    normalize_copy,
    split_ai_copy,
)

log = logging.getLogger("page_builder")

# 화면 입력 칸 (키, 라벨). 순서가 곧 화면 순서다.
SPEC_FIELDS: List[Tuple[str, str]] = [
    ("product_name", "상품명"),
    ("category", "카테고리"),
    ("color", "컬러"),
    ("size", "사이즈"),
    ("material", "소재(혼용률)"),
    ("material_desc", "소재 특징"),
    ("country", "제조국"),
    ("measurements", "실측사이즈"),
    ("detail_tip", "디테일 특징"),
    ("fit", "핏/실루엣"),
    ("appeal_points", "주요 어필 포인트"),
    ("wear_notes", "실착 메모"),
    ("etc", "기타 특징"),
    ("target", "타겟"),
    ("washing", "세탁방법"),
]


def empty_spec() -> Dict[str, Any]:
    spec = {key: "" for key, _ in SPEC_FIELDS}
    spec.update(size=DEFAULT_SIZE, washing=DEFAULT_WASHING, target=DEFAULT_TARGET, visual_details=[])
    return spec


# ─────────────────────────────────────────────
# 1. 문서·사진 읽기
# ─────────────────────────────────────────────
def measurement_text(rows: List[Dict[str, Any]]) -> str:
    """[{size_label, items:[{name,value}]}] → 'F 어깨단면 40 / 가슴둘레 112 / 총장 68' 줄들."""
    lines = []
    for row in rows or []:
        items = [f"{compact(i.get('name'))} {compact(i.get('value'))}".strip()
                 for i in row.get("items") or [] if compact(i.get("value"))]
        if not items:
            continue
        label = compact(row.get("size_label"))
        lines.append(((label + " ") if label else "") + " / ".join(items))
    return "\n".join(lines)


_TEMPLATE_LABELS = re.compile(r"○\s*포인트\s*코멘트|^\s*(?:상품명|소재설명|소재|컬러|사이즈|제조국)\s*[:：]?\s*$")


def _strip_template_labels(text: str) -> str:
    """스펙 문서 양식의 칸 제목('○ 포인트 코멘트' 등)이 기타 특징에 섞이지 않게 한다."""
    return compact(_TEMPLATE_LABELS.sub("", text or "")).strip(" -/·,")


def product_to_spec(product: Dict[str, Any], visual_details: List[str]) -> Dict[str, Any]:
    spec = empty_spec()
    colors = [compact(c) for c in product.get("colors") or [] if compact(c)]
    spec.update(
        product_name=compact(product.get("product_name")),
        category=compact(product.get("category")),
        color=" ".join(f"{i} {c}" for i, c in enumerate(colors, 1)) if len(colors) > 1 else (colors[0] if colors else ""),
        size=compact(product.get("size_text")) or DEFAULT_SIZE,
        material=compact(product.get("material")),
        material_desc=", ".join(compact(x) for x in product.get("material_features") or [] if compact(x)),
        country=compact(product.get("country")),
        measurements=measurement_text(product.get("measurements") or []),
        detail_tip=", ".join(compact(x) for x in product.get("details") or [] if compact(x)),
        fit=compact(product.get("fit")),
        appeal_points=", ".join(compact(x) for x in product.get("appeal_points") or [] if compact(x)),
        wear_notes=compact(product.get("wear_notes")),
        etc=_strip_template_labels(compact(product.get("etc"))),
        washing=compact(product.get("washing")) or DEFAULT_WASHING,
        visual_details=[compact(x) for x in visual_details or [] if compact(x)][:10],
    )
    return spec


def read_spec(client, model: str, doc_text: str, photo_urls: List[str], filename: str = "") -> Dict[str, Any]:
    """문서 텍스트와 사진으로 상품 정보를 정리한다. 반환: {products:[spec...], visual_details, photo_match_note}"""
    result = call_json(
        client,
        model=model,
        system=prompts.EXTRACT_SYSTEM,
        user_text=prompts.extract_user_text(doc_text, bool(photo_urls), filename),
        schema=schemas.EXTRACTION_SCHEMA,
        schema_name="product_specs",
        images=photo_urls or None,
        temperature=0.1,
        effort="minimal",
    )
    visual = result.get("visual_details") or []
    products = [product_to_spec(p, visual) for p in result.get("products") or []]
    if not products:
        products = [product_to_spec({}, visual)]
    return {"products": products, "visual_details": visual, "photo_match_note": compact(result.get("photo_match_note"))}


def read_visual_details(client, model: str, photo_urls: List[str]) -> List[str]:
    if not photo_urls:
        return []
    result = call_json(
        client, model=model, system=prompts.VISUAL_SYSTEM, user_text="상품 사진입니다.",
        schema=schemas.VISUAL_SCHEMA, schema_name="visual_details", images=photo_urls, temperature=0.1, effort="minimal",
    )
    return [compact(x) for x in result.get("visual_details") or [] if compact(x)][:10]


# ─────────────────────────────────────────────
# 2. 원고 생성
# ─────────────────────────────────────────────
def spec_for_prompt(spec: Dict[str, Any]) -> str:
    labels = dict(SPEC_FIELDS)
    data: Dict[str, Any] = {}
    for key, label in SPEC_FIELDS:
        value = spec.get(key, "")
        if key == "measurements":
            value = extract_lines_with_digits(value)
        if key == "wear_notes" and not compact(value):
            value = "없음 (실제 착용 후기·체감을 지어내지 말 것)"
        if value:
            data[labels[key]] = value
    if spec.get("visual_details"):
        data["사진에서 보이는 외관 (MD 확인)"] = spec["visual_details"]
    return json.dumps(data, ensure_ascii=False, indent=2)


LIMITS = {"material_desc_lines": 3, "recommend_lines": 4, "review_lines": 4, "faqs": 4}


def trim_copy(copy: Dict[str, Any]) -> Dict[str, Any]:
    """AI 응답 정리: 몰아 쓴 문장을 나누고, 정해진 개수보다 많으면 자른다. 모자라면 채우지 않고 점검에서 알린다."""
    out = split_ai_copy(_copy.deepcopy(copy))
    for key, n in LIMITS.items():
        out[key] = out[key][:n]
    out["size_tips"] = {k: v[:2] for k, v in out["size_tips"].items()}
    point = out.get("point_comment") or {}
    out["point_comment"] = {k: (point.get(k) or [])[: POINT_LIMITS[k]] for k in POINT_KEYS}
    return out


def generate_copy(client, model: str, spec: Dict[str, Any], additional_request: str = "") -> Dict[str, Any]:
    raw = call_json(
        client,
        model=model,
        system=prompts.GENERATE_SYSTEM,
        user_text=prompts.generate_user_text(spec_for_prompt(spec), spec.get("category", ""), additional_request),
        schema=schemas.COPY_SCHEMA,
        schema_name="detail_page_copy",
        temperature=0.5,
    )
    return trim_copy(normalize_copy(raw))


def generate_reviewed(client, model: str, spec: Dict[str, Any], additional_request: str = "", on_draft=None) -> Dict[str, Any]:
    """원고를 쓰고, 자동 점검에 걸리면 한 번만 다듬는다. 다듬은 결과가 더 나을 때만 바꾼다.
    on_draft: 첫 원고가 나오면 불린다(포인트 코멘트가 소재설명을 받아 다듬기와 동시에 돌도록)."""
    from core import checks

    copy = generate_copy(client, model, spec, additional_request)
    if on_draft:
        on_draft(copy)
    issues = checks.auto_fix_issues(copy, spec)
    if not issues:
        return copy
    try:
        fixed = fix_issues(client, model, spec, copy, issues)
    except Exception:  # 다듬기 실패는 원고를 버릴 이유가 아니다
        return copy
    best = fixed if len(checks.auto_fix_issues(fixed, spec)) < len(issues) else copy
    return best


def generate_point_comment(client, model: str, spec: Dict[str, Any],
                           material_lines: Optional[List[str]] = None,
                           photo_urls: Optional[List[str]] = None) -> Dict[str, List[str]]:
    """'○ 포인트 코멘트'(예전 '포인트 원고(포토샵 작업)'). 본문 원고와 따로 만든다.
    점검(어색한 말, 꾸미는 말로 끝나는 헤드라인 등)에 걸리면 한 번만 다시 쓴다.

    2026-12-08 MD: 예전에 Claude에 원본 사진과 상품 정보를 함께 넣었을 때 포인트 원고가 더 좋았다 —
    상품 사진을 함께 보여 주고(원단 클로즈업·디테일), 생각 시간을 한 단계 늘린다(본문 다듬기와 동시에 돈다)."""
    from core import checks

    def ask(extra: str = "") -> Dict[str, List[str]]:
        raw = call_json(
            client,
            model=model,
            system=prompts.GENERATE_SYSTEM,
            user_text=prompts.point_user_text(spec_for_prompt(spec), material_lines, bool(photo_urls)) + extra,
            schema=schemas.POINT_SCHEMA,
            schema_name="point_comment",
            images=photo_urls or None,
            temperature=0.6,
            effort="medium",
        )
        return trim_copy(normalize_copy({"point_comment": raw}))["point_comment"]

    point = ask()
    issues = checks.check_point_comment({"point_comment": point}, spec)
    if not issues:
        return point
    try:
        retry = ask("\n[지난번 결과의 문제 — 이번에는 고쳐서 다시 쓴다]\n" + "\n".join("- " + x for x in issues))
    except Exception:
        return point
    return retry if len(checks.check_point_comment({"point_comment": retry}, spec)) < len(issues) else point


def generate_full(client, model: str, spec: Dict[str, Any], additional_request: str = "",
                  photo_urls: Optional[List[str]] = None) -> Dict[str, Any]:
    """본문 원고(자동 점검·다듬기 포함) + 포인트 코멘트. 포인트 코멘트가 실패해도 본문은 그대로 돌려준다.

    포인트 코멘트는 첫 원고의 소재설명을 받아, 본문 다듬기와 동시에 만든다(전체 시간 단축).
    """
    from concurrent.futures import ThreadPoolExecutor

    futures = []

    def start_point(draft: Dict[str, Any]) -> None:
        # 2026-12-04 MD: 원단컷은 상단 소재·소재설명을 충분히 반영 — 첫 원고의 소재설명을 넘긴다.
        futures.append(pool.submit(generate_point_comment, client, model, spec, draft.get("material_desc_lines"),
                                   photo_urls))

    with ThreadPoolExecutor(max_workers=1) as pool:
        copy = generate_reviewed(client, model, spec, additional_request, on_draft=start_point)
        try:
            copy["point_comment"] = (futures[0].result() if futures
                                     else generate_point_comment(client, model, spec, copy.get("material_desc_lines"),
                                                                 photo_urls))
        except Exception:
            log.warning("포인트 코멘트 생성 실패", exc_info=True)
    return copy


def copy_to_raw(copy: Dict[str, Any], with_point: bool = False) -> Dict[str, Any]:
    raw = {
        "material_desc_lines": copy["material_desc_lines"],
        "recommend_lines": copy["recommend_lines"],
        "review_lines": copy["review_lines"],
        "faqs": copy["faqs"],
        "md_sections": {k: copy["md_sections"][k] for k in MD_KEYS},
        "size_tips": {k: copy["size_tips"][k] for k in TIP_KEYS},
    }
    if with_point:
        raw["point_comment"] = copy.get("point_comment") or {}
    return raw


def get_part(copy: Dict[str, Any], part: str):
    if part.startswith("md_sections."):
        return copy["md_sections"][part.split(".", 1)[1]]
    return copy[part]


def set_part(copy: Dict[str, Any], part: str, value) -> Dict[str, Any]:
    out = _copy.deepcopy(copy_to_raw(copy, with_point=True))
    if part.startswith("md_sections."):
        out["md_sections"][part.split(".", 1)[1]] = value
    else:
        out[part] = value
    return trim_copy(normalize_copy(out))


def rewrite_part(client, model: str, spec: Dict[str, Any], copy: Dict[str, Any], part: str, instruction: str) -> Dict[str, Any]:
    result = call_json(
        client,
        model=model,
        system=prompts.REWRITE_SYSTEM,
        user_text=prompts.rewrite_user_text(
            spec_for_prompt(spec), part,
            json.dumps(get_part(copy, part), ensure_ascii=False),
            json.dumps(copy_to_raw(copy), ensure_ascii=False),
            instruction,
            spec.get("category", ""),
        ),
        schema=schemas.part_schema(part),
        schema_name="rewrite_part",
        temperature=0.6,
    )
    return set_part(copy, part, result.get("value"))


def fix_issues(client, model: str, spec: Dict[str, Any], copy: Dict[str, Any], issues: List[str]) -> Dict[str, Any]:
    raw = call_json(
        client,
        model=model,
        system=prompts.FIX_SYSTEM,
        user_text=prompts.fix_user_text(spec_for_prompt(spec), json.dumps(copy_to_raw(copy), ensure_ascii=False), issues),
        schema=schemas.COPY_SCHEMA,
        schema_name="detail_page_copy",
        temperature=0.3,
    )
    fixed = trim_copy(normalize_copy(raw))
    fixed["point_comment"] = copy.get("point_comment") or fixed["point_comment"]  # 포인트 코멘트는 그대로 둔다
    return fixed


# ─────────────────────────────────────────────
# 3. 상품명 제안
# ─────────────────────────────────────────────
def naming_features(spec: Dict[str, Any]) -> str:
    from core.templates import count_colors

    parts = [spec.get(k, "") for k in ("category", "material", "detail_tip", "fit", "material_desc", "appeal_points")]
    parts += spec.get("visual_details") or []
    text = ", ".join(compact(p) for p in parts if compact(p))
    colors = count_colors(spec.get("color", ""))
    return text + (f" / 컬러 {colors}개(상품명에 색 이름 넣지 말 것)" if colors > 1 else "")


def suggest_names(client, model: str, features: str) -> List[str]:
    result = call_json(
        client, model=model, system=prompts.NAME_SYSTEM, user_text="상품 주요 특징: " + features,
        schema=schemas.NAMES_SCHEMA, schema_name="product_names", temperature=0.8,
    )
    names = []
    for name in result.get("names") or []:
        name = compact(name)
        if name.split(" ", 1)[0] in prompts.USED_NICKNAMES:  # 이미 쓰는 애칭 그대로는 기존 상품과 겹친다
            continue
        if name and name not in names and len(name) <= 22:  # 미샵 베스트 상품명 길이(공백 포함 10~20자)
            names.append(name)
    return names[:20]


def resolve_model(secrets_model: Optional[str]) -> str:
    from core.llm import DEFAULT_MODEL

    return compact(secrets_model) or DEFAULT_MODEL
