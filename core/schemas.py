"""OpenAI 구조화 출력용 JSON 스키마 (strict 모드: 모든 키 필수, 추가 키 금지)."""
from __future__ import annotations

from typing import Any, Dict, List

from core.templates import MD_KEYS, POINT_KEYS, TIP_KEYS


def _str() -> Dict[str, Any]:
    return {"type": "string"}


def _str_list() -> Dict[str, Any]:
    return {"type": "array", "items": {"type": "string"}}


def _obj(props: Dict[str, Any]) -> Dict[str, Any]:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


# ── 문서·사진 읽기 ─────────────────────────────
MEASUREMENT_ROW = _obj({
    "size_label": _str(),  # F, FREE, S, M, L ... 없으면 ""
    "items": {"type": "array", "items": _obj({"name": _str(), "value": _str()})},
})

PRODUCT = _obj({
    "product_name": _str(),
    "category": _str(),
    "colors": _str_list(),
    "size_text": _str(),
    "material": _str(),
    "material_features": _str_list(),
    "country": _str(),
    "measurements": {"type": "array", "items": MEASUREMENT_ROW},
    "details": _str_list(),
    "fit": _str(),
    "appeal_points": _str_list(),
    "washing": _str(),
    "wear_notes": _str(),
    "etc": _str(),
})

EXTRACTION_SCHEMA = _obj({
    "products": {"type": "array", "items": PRODUCT},
    "visual_details": _str_list(),
    "photo_match_note": _str(),
})

VISUAL_SCHEMA = _obj({"visual_details": _str_list()})

# ── 원고 ──────────────────────────────────────
FAQ = _obj({"q": _str(), "a": _str()})

COPY_PARTS: Dict[str, Dict[str, Any]] = {
    "material_desc_lines": _str_list(),
    "recommend_lines": _str_list(),
    "review_lines": _str_list(),
    "faqs": {"type": "array", "items": FAQ},
    "md_sections": _obj({k: _str_list() for k in MD_KEYS}),
    "size_tips": _obj({k: _str_list() for k in TIP_KEYS}),
}

# 원고를 쓰기 전에 근거를 먼저 정리하게 하는 메모(출력에는 쓰지 않음). 키 순서상 맨 앞에 둔다.
WRITER_NOTES = _obj({
    "customer_worries": _str_list(),      # 이 상품을 살 때 4050 고객이 망설일 지점 3~4개
    "evidence_for_each_worry": _str_list(),  # 각 고민을 덜어 줄 입력 근거(디테일·소재·실측·실착 메모)
    "choice_angle": _str(),               # 선택 이유 섹션의 한 가지 핵심 각도
    "claims_to_avoid": _str_list(),       # 입력에 근거가 없어 쓰면 안 되는 주장
})

COPY_SCHEMA = _obj({"writer_notes": WRITER_NOTES, **COPY_PARTS})

# '○ 포인트 코멘트'(예전 '포인트 원고(포토샵 작업)')는 본문 원고에 영향을 주지 않도록 따로 만든다.
POINT_SCHEMA = _obj({k: _str_list() for k in POINT_KEYS})


def part_schema(part: str) -> Dict[str, Any]:
    """섹션 하나만 다시 쓸 때 쓰는 스키마. part 예: 'faqs', 'md_sections.choice'."""
    if part.startswith("md_sections."):
        return _obj({"value": _str_list()})
    if part == "point_comment":
        return _obj({"value": POINT_SCHEMA})
    return _obj({"value": COPY_PARTS[part]})


NAMES_SCHEMA = _obj({"names": _str_list()})


def schema_keys(schema: Dict[str, Any]) -> List[str]:
    return list(schema.get("properties", {}))
