"""원고 자동 점검 (AI 호출 없음). 다운로드를 막지 않고, MD가 볼 '확인할 항목'만 만든다.

예전 빌더처럼 특정 상품에 맞춘 규칙을 쌓지 않는다. 어떤 상품에도 적용되는 것만 둔다:
개수, 입력에 없는 실측 숫자, 입력에 없는 컬러, 가짜 착용 후기, 브랜드 금지 표현, 근거 없는 기능 주장.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from core.templates import MD_KEYS, MD_TITLES, TIP_KEYS, compact, split_colors

TIP_NAMES = {"55": "55", "66": "66", "66half": "66반", "77": "77"}

KNOWN_COLORS = (
    "블랙", "화이트", "아이보리", "크림", "베이지", "카멜", "브라운", "모카", "초코", "카키", "올리브", "그린", "민트",
    "네이비", "블루", "소라", "스카이", "차콜", "그레이", "멜란지", "핑크", "로즈", "레드", "와인", "버건디", "퍼플",
    "라벤더", "옐로우", "머스타드", "오렌지", "코랄", "실버", "골드", "오트밀",
)
COORD_ITEMS = (
    "팬츠", "슬랙스", "바지", "데님", "진", "청바지", "스커트", "치마", "원피스", "티셔츠", "티", "셔츠", "블라우스", "니트", "이너",
    "터틀넥", "가디건", "자켓", "재킷", "코트", "아우터", "운동화", "스니커즈", "로퍼", "구두", "부츠", "샌들", "가방", "백",
    "스카프", "머플러", "모자", "벨트", "레깅스", "조거", "하의", "상의", "삭스", "양말",
)
BANNED = ("무조건", "최저가", "살 빠지는", "살빠지는", "완벽한", "완벽하게")
UNSUPPORTED_CLAIMS = ("방수", "항균", "건조기 사용 가능", "건조기 가능", "비침이 전혀", "절대 비치지", "보풀이 전혀", "자체 제작", "자체제작")
FIRST_PERSON = re.compile(r"입어\s*보니|입었더니|만져\s*보니|착용해\s*보니|저는\s|제가\s|입고\s*나가니")
MEASURE_LABELS = ("어깨단면", "어깨", "가슴둘레", "가슴단면", "암홀", "소매길이", "소매둘레", "소매단", "총장", "허리둘레",
                  "허리단면", "엉덩이둘레", "힙둘레", "허벅지둘레", "밑단둘레", "밑위", "총길이")


def all_text(copy: Dict[str, Any]) -> str:
    parts: List[str] = []
    parts += copy.get("material_desc_lines", []) + copy.get("recommend_lines", []) + copy.get("review_lines", [])
    for faq in copy.get("faqs", []):
        parts += [faq.get("q", ""), faq.get("a", "")]
    for key in MD_KEYS:
        parts += copy.get("md_sections", {}).get(key, [])
    for key in TIP_KEYS:
        parts += copy.get("size_tips", {}).get(key, [])
    return " ".join(map(str, parts))


def _numbers(text: str) -> set:
    return {float(n) for n in re.findall(r"(?<![\d.])(\d{2,3}(?:\.\d)?)(?![\d.])", text or "")}


def check_counts(copy: Dict[str, Any]) -> List[str]:
    issues = []
    expected = {"material_desc_lines": ("소재설명", 3), "recommend_lines": ("추천 문장", 4),
                "review_lines": ("착용 전 체크 포인트", 4), "faqs": ("FAQ", 4)}
    for key, (label, n) in expected.items():
        got = len(copy.get(key, []))
        if got != n:
            issues.append(f"{label}이(가) {got}개입니다. {n}개가 필요합니다.")
    for faq in copy.get("faqs", []):
        if not compact(faq.get("q")) or not compact(faq.get("a")):
            issues.append("질문이나 답변이 비어 있는 FAQ가 있습니다.")
            break
    for key in MD_KEYS:
        if not copy.get("md_sections", {}).get(key):
            issues.append(f"MD원고 {MD_TITLES[key]} 내용이 비어 있습니다.")
    for key in TIP_KEYS:
        got = len(copy.get("size_tips", {}).get(key, []))
        if got != 2:
            issues.append(f"사이즈팁 {TIP_NAMES[key]}이(가) {got}문장입니다. 2문장이 필요합니다.")
    for line in copy.get("recommend_lines", []):
        if not line.endswith("분"):
            issues.append(f"추천 문장이 '~분'으로 끝나지 않습니다: {line}")
    return issues


def check_measurements(copy: Dict[str, Any], spec: Dict[str, Any]) -> List[str]:
    """실측 이름 뒤에 나온 숫자가 입력 실측에 없으면 알린다."""
    allowed = _numbers(spec.get("measurements", "")) | _numbers(spec.get("size", "")) | _numbers(spec.get("wear_notes", ""))
    text = all_text(copy)
    issues = []
    pattern = r"(" + "|".join(MEASURE_LABELS) + r")[^\d.。]{0,8}?(\d{2,3}(?:\.\d)?)\s*(?:cm|센티)"
    for label, value in re.findall(pattern, text):
        if float(value) not in allowed:
            issues.append(f"원고의 '{label} {value}cm'가 입력한 실측에 없습니다. 숫자를 확인해 주세요.")
    return list(dict.fromkeys(issues))


def check_colors(copy: Dict[str, Any], spec: Dict[str, Any]) -> List[str]:
    allowed = " ".join(split_colors(spec.get("color", ""))) + " " + compact(spec.get("product_name"))
    allowed += " " + compact(spec.get("etc")) + " " + compact(spec.get("appeal_points"))
    allowed += " " + " ".join(spec.get("visual_details") or []) + " " + compact(spec.get("detail_tip"))  # 예: 아이보리 퍼 카라
    text = all_text(copy)
    # 코디 아이템 색('블랙 슬랙스', '화이트 티')은 상품 컬러가 아니므로 제외한다.
    item = r"\s*(?:" + "|".join(COORD_ITEMS) + r")"
    extra = [c for c in KNOWN_COLORS if c in text and c not in allowed
             and not any(c in other and c != other for other in KNOWN_COLORS if other in allowed)
             and re.sub(re.escape(c) + r"(?:\s*[·/,와과]\s*[가-힣]{2,4})*(?:\s*(?:톤|계열|컬러))?" + item, "", text).count(c) > 0]
    return [f"입력 컬러에 없는 색이 나옵니다: {', '.join(extra)} — 상품 컬러로 쓰였는지 확인해 주세요."] if extra else []


def check_claims(copy: Dict[str, Any], spec: Dict[str, Any]) -> List[str]:
    text = all_text(copy)
    evidence = " ".join(str(v) for v in spec.values())
    issues = [f"금지 표현 '{w}'이(가) 있습니다." for w in BANNED if w in text]
    issues += [f"입력에 없는 '{w}' 주장이 있습니다. 근거가 있는지 확인해 주세요." for w in UNSUPPORTED_CLAIMS
               if w in text and w not in evidence]
    review = " ".join(copy.get("review_lines", []))
    if FIRST_PERSON.search(review) and not compact(spec.get("wear_notes")):
        issues.append("실착 메모가 없는데 착용 전 체크 포인트에 1인칭 착용 경험이 있습니다.")
    if re.search(r"100\s*%", text) and not re.search(r"100\s*%", spec.get("material", "")):
        issues.append("'100%' 표현이 있습니다(혼용률 외 사용 금지).")
    return issues


def check_spec(spec: Dict[str, Any]) -> List[str]:
    issues = []
    if not compact(spec.get("product_name")):
        issues.append("상품명이 비어 있습니다. '상품명 제안 받기'에서 고르거나 직접 입력해 주세요(비워 두면 출력에 컬러 수만 표시).")
    if not compact(spec.get("country")):
        issues.append("제조국이 비어 있습니다. 출력에 '미입력 (확인 필요)'로 표시됩니다.")
    if not compact(spec.get("material")):
        issues.append("소재(혼용률)가 비어 있습니다.")
    if not re.search(r"\d", spec.get("measurements", "")):
        issues.append("실측사이즈가 비어 있습니다.")
    return issues


# ── MD 실무자 기준 (2026-12-01 '원고 문제점 예시') ─────────────
GENERIC_WORDS = {
    "찾으시는", "원하시는", "선호하시는", "중요하게", "생각하시는", "좋아하시는", "필요하신", "스타일", "디자인", "데일리", "편안한",
    "편안하게", "여유", "여유로운", "사이즈", "추천", "여성", "여성스러운", "부드러운", "실용적인", "고급스러운", "세련된", "자연스러운",
    "깔끔한", "단정한", "느낌", "아이템", "제품", "상품", "착용", "활용", "다양한", "코디", "분위기", "가볍게", "있는", "없는",
}
_JOSA = re.compile(r"(으로|에서|에도|처럼|까지|이나|부터|을|를|이|가|의|에|로|와|과|도|은|는)$")
TIP_SIZE_START = re.compile(r"^\s*(?:55|66반|66|77)\s*(?:사이즈|체형|분)|사이즈\s*(?:분들|의 경우|에게|라면|는)")
TIP_EVASION = re.compile(r"실측\s*(?:을|를)?\s*확인(?:을|해)?\s*(?:권|해\s*주)|체형에\s*따라\s*(?:달라|다를)")


def _words(text: str) -> List[str]:
    out = []
    for w in re.findall(r"[가-힣A-Za-z]{2,}", text or ""):
        w = _JOSA.sub("", w)
        if len(w) >= 2 and w not in GENERIC_WORDS:
            out.append(w)
    return out


PART_WORDS = ("지퍼", "스냅", "플래킷", "단추", "버튼", "포켓", "밴딩", "몸판", "소매", "퀼팅", "카라", "여밈", "절개", "셔링")
ITEM_ALIASES = (
    (r"자켓|재킷|점퍼|코트|패딩|가디건|베스트|아우터|블루종", ("아우터",)),
    (r"팬츠|슬랙스|바지|스커트|데님|하의", ("하의", "팬츠", "바지")),
    (r"니트|블라우스|셔츠|티셔츠|맨투맨|상의|탑", ("상의", "니트", "블라우스")),
    (r"원피스|드레스", ("원피스",)),
)
RECOMMEND_MAX = 40


def check_recommend(copy: Dict[str, Any], spec: Dict[str, Any]) -> List[str]:
    """MD 기준(2026-12-01): 고객이 원하는 것 + 상품 종류 한 마디. 부위·부자재·컬러 나열, 40자 초과는 과하다."""
    fields = ("product_name", "category", "material", "material_desc", "fit", "appeal_points", "wear_notes", "etc")
    product_text = " ".join(compact(spec.get(k)) for k in fields)
    type_text = compact(spec.get("product_name")) + " " + compact(spec.get("category"))
    for pattern, aliases in ITEM_ALIASES:
        if re.search(pattern, type_text):
            product_text += " " + " ".join(aliases)
    vocab = set(_words(product_text))
    colors = set(split_colors(spec.get("color", ""))) | set(KNOWN_COLORS)
    issues = []
    for line in copy.get("recommend_lines", []):
        if not (any(w in product_text for w in _words(line)) or any(v in line for v in vocab)):
            issues.append(f"추천 문장에 상품 종류를 알려주는 말(레더, 니트, 겨울 아우터 등)이 없습니다: {line}")
        parts = [w for w in PART_WORDS if w in line]
        if parts:
            issues.append(f"추천 문장에 부위·부자재 이름({', '.join(parts)})이 있습니다. 디테일은 MD원고에 두고 짧게 써 주세요: {line}")
        named = [c for c in colors if c and c in line]
        if named:
            issues.append(f"추천 문장에 컬러 이름({', '.join(named)})이 있습니다. 컬러는 구매 이유로 쓰지 않습니다: {line}")
        if len(line) > RECOMMEND_MAX:
            issues.append(f"추천 문장이 {len(line)}자로 깁니다({RECOMMEND_MAX}자 이내): {line}")
        # 2026-12-03 MD: '국내 제작을 선호하는 상의를 찾는 분 -> 비문'
        if re.search(r"국내\s*제작|국내\s*생산|국산|한국\s*제작|메이드\s*인|제조", line):
            issues.append(f"추천 문장에 제조국 이야기가 들어갔습니다. 제조국은 상단 표에 나가니 빼 주세요: {line}")
        # '70%', '118cm', 혼용률 표기 '울6 텐셀45'
        if re.search(r"\d+\s*(?:%|cm)|[가-힣]{2,}\d{1,3}(?=[\s,의]|$)", line):
            issues.append(f"추천 문장에 스펙 숫자가 그대로 들어갔습니다(고객 경험으로 풀어 써 주세요): {line}")
    return issues


def check_size_tips(copy: Dict[str, Any]) -> List[str]:
    """사이즈팁: cm·실측 나열, 사이즈 이름 반복, 회피 문장은 MD가 매번 지우는 문장이다."""
    issues = []
    for key in TIP_KEYS:
        name = TIP_NAMES[key]
        for line in copy.get("size_tips", {}).get(key, []):
            if re.search(r"\d+(?:\.\d)?\s*cm", line) or any(label in line for label in MEASURE_LABELS if len(label) > 2):
                issues.append(f"사이즈팁 {name}: cm·실측 항목 대신 착용 모습으로 써 주세요 — {line}")
            if TIP_SIZE_START.search(line):
                issues.append(f"사이즈팁 {name}: 사이즈 이름을 다시 부르지 마세요 — {line}")
            if TIP_EVASION.search(line):
                issues.append(f"사이즈팁 {name}: '실측 확인을 권합니다' 같은 회피 문장입니다 — {line}")
    return issues


# ── 사람이 쓴 것처럼 (2026-12-01 MD 지적: '표기되어 있습니다', '따로 된 구조이며, 건조기 사용은 금지입니다') ──
SPEC_NARRATION = re.compile(r"표기되어|명시되어|명시된|안내된|안내돼|안내됩니다|표기 실측|안내되어\s*있|구성되어|적용되어\s*있|케어\s*라벨\s*기준|사진에서도|입력된|free\s*(?:사이즈)?\s*(?:로|에서)\s*\d+\s*까지\s*추천")
INVENTED_MECHANISM = re.compile(r"설계된|설계되어|따로\s*된\s*구조|구조이며")
MEASURE_VALUE = re.compile(r"(?:어깨단면|어깨|가슴둘레|가슴단면|암홀둘레|암홀|소매길이|소매둘레|소매단둘레|총장|총길이|허리둘레|엉덩이둘레|허벅지둘레|밑단둘레|밑위)\s*[:：]?\s*\d")
CARE_WORDS = re.compile(r"건조기|손세탁|드라이\s*클리닝|세탁")


def _located_lines(copy: Dict[str, Any]) -> List[tuple]:
    """(위치 이름, 문장) 목록."""
    out = [("소재설명", x) for x in copy.get("material_desc_lines", [])]
    out += [("추천", x) for x in copy.get("recommend_lines", [])]
    out += [("체크 포인트", x) for x in copy.get("review_lines", [])]
    for faq in copy.get("faqs", []):
        out += [("FAQ", faq.get("q", "")), ("FAQ", faq.get("a", ""))]
    from core.templates import split_sentences

    for key in MD_KEYS:
        # MD원고는 화면 줄 단위라 문장이 여러 줄에 걸친다. 점검은 문장 단위로 한다.
        text = " ".join(copy.get("md_sections", {}).get(key, []))
        out += [(f"MD원고 {MD_TITLES[key]}", x) for x in split_sentences(text)]
    for key in TIP_KEYS:
        out += [(f"사이즈팁 {TIP_NAMES[key]}", x) for x in copy.get("size_tips", {}).get(key, [])]
    return out


def check_style(copy: Dict[str, Any]) -> List[str]:
    issues = []
    care_places = []
    for where, line in _located_lines(copy):
        if SPEC_NARRATION.search(line):
            issues.append(f"{where}: 스펙표를 읽는 말투입니다(MD의 말로 바꿔 주세요) — {line}")
        if INVENTED_MECHANISM.search(line):
            issues.append(f"{where}: 구조의 목적을 지어낸 표현입니다 — {line}")
        if len(MEASURE_VALUE.findall(line)) >= 4:
            issues.append(f"{where}: 실측을 한 줄로 나열했습니다(핵심 2~3개만 의미와 함께) — {line}")
        if CARE_WORDS.search(line):
            care_places.append(where)
            if where.startswith(("소재설명", "MD원고")):
                issues.append(f"{where}: 세탁 정보는 세탁방법 칸에 따로 나갑니다. 원고에서는 빼 주세요 — {line}")
    if len(set(care_places)) > 1 or len(care_places) > 2:
        issues.append(f"세탁 이야기가 {len(care_places)}번 반복됩니다({', '.join(dict.fromkeys(care_places))}). 한 곳에만 두세요.")
    return issues


def check_repetition(copy: Dict[str, Any], spec: Dict[str, Any]) -> List[str]:
    """같은 디테일 이야기가 원고 전체에 너무 자주 나오면 알린다(예: 소매 퀼팅 안감 6번). 참고용."""
    keywords = set()
    for text in (spec.get("visual_details") or []) + [spec.get("detail_tip", ""), spec.get("material", "")]:
        keywords.update(w for w in re.findall(r"[가-힣]{2,}", text or "") if w not in GENERIC_WORDS and len(w) >= 2)
    keywords -= {"안감", "겉감", "몸판", "소매", "아이보리", "브라운", "블랙", "앞", "처리", "질감", "안쪽", "바깥쪽", "앞쪽", "뒤쪽"}
    keywords -= set(_words(compact(spec.get("product_name"))))  # 상품명 단어(벨벳, 라인 등)는 자주 나오는 게 자연스럽다
    lines = [line for _, line in _located_lines(copy)]
    issues = []
    for word in sorted(keywords):
        count = sum(1 for line in lines if word in line)
        if count >= 6:
            issues.append(f"'{word}' 이야기가 원고 전체에 {count}번 나옵니다. 같은 장점은 2~3곳에만 두면 덜 반복돼 보여요.")
    return issues


def check_material_naming(copy: Dict[str, Any], spec: Dict[str, Any]) -> List[str]:
    """페이크레더를 '가죽'으로 부르면 소재를 오인하게 한다."""
    if re.search(r"페이크|인조|에코\s*레더|PU|폴리", spec.get("material", "")) and "가죽" in all_text(copy):
        return ["소재가 페이크레더인데 원고에 '가죽'이라는 말이 있습니다. '레더'로 바꿔 주세요."]
    return []


# ── 2026-12-01 MD 지적: '겨울에도'(겨울 아우터인데), FAQ의 cm, 중복 문장 ─────────
CM = re.compile(r"\d+(?:\.\d)?\s*cm")
WINTER_CUES = re.compile(r"퍼|패딩|기모|극세사|겨울|덕다운|구스|무스탕|플리스|울\s*\d|캐시미어")
SUMMER_CUES = re.compile(r"린넨|리넨|쿨|시어서커|여름|반팔|민소매|냉감")
CARE_FAQ = re.compile(r"세탁|빨래|건조기|드라이|다림|보관|물세탁|손세탁")
TRIVIAL_FAQ = re.compile(r"(?:포켓|주머니|안감|지퍼|단추|후드|카라|밴딩).{0,8}(?:있나요|있어요\?|있을까요|달려\s*있나요)")


def check_conversational_cm(copy: Dict[str, Any]) -> List[str]:
    """cm는 핏 섹션에서만 2개까지. FAQ·체크 포인트에서는 입었을 때의 느낌으로."""
    issues = []
    for where, line in _located_lines(copy):
        if where in ("FAQ", "체크 포인트") and (CM.search(line) or MEASURE_VALUE.search(line)):
            issues.append(f"{where}: cm·실측 수치 대신 입었을 때의 느낌으로 써 주세요 — {line}")
    fit_cm = sum(len(CM.findall(x)) for x in copy.get("md_sections", {}).get("fit", []))
    if fit_cm > 2:
        issues.append(f"MD원고 [체형과 핏…]에 cm 숫자가 {fit_cm}개입니다. 꼭 필요한 2개만 남겨 주세요.")
    return issues


def check_faq_logic(copy: Dict[str, Any], spec: Dict[str, Any]) -> List[str]:
    """계절·용도에 맞지 않는 질문, '있나요?' 기본정보 질문."""
    cues = " ".join(compact(spec.get(k)) for k in ("product_name", "category", "material", "material_desc", "etc"))
    cues += " " + " ".join(spec.get("visual_details") or [])
    issues = []
    for faq in copy.get("faqs", []):
        q = faq.get("q", "")
        if WINTER_CUES.search(cues) and re.search(r"(?<!한)겨울에도", q):
            issues.append(f"겨울 상품인데 '겨울에도'라고 물었습니다. '한겨울에도'처럼 한 단계 까다로운 조건으로 — Q. {q}")
        if SUMMER_CUES.search(cues) and re.search(r"(?<!한)여름에도", q):
            issues.append(f"여름 상품인데 '여름에도'라고 물었습니다. '한여름에도'처럼 — Q. {q}")
        if TRIVIAL_FAQ.search(q):
            issues.append(f"사진만 봐도 아는 '있나요?' 질문입니다. 실제 망설임으로 바꿔 주세요 — Q. {q}")
        if CARE_FAQ.search(q) and len(compact(spec.get("washing"))) < 40:
            issues.append(f"세탁 정보가 짧은데 관리 질문을 만들었습니다(세탁 안내는 하단 표에 이미 나갑니다). "
                          f"핏·코디·체형 고민으로 바꿔 주세요 — Q. {q}")
    return issues


def check_duplicate_sentences(copy: Dict[str, Any]) -> List[str]:
    """두 곳에 거의 같은 문장(예: 체크 포인트와 핏 섹션의 '숏 자켓 기장이라 하이웨이스트…')."""
    from difflib import SequenceMatcher

    lines = [(w, l) for w, l in _located_lines(copy) if len(l) >= 15]
    issues = []
    for i in range(len(lines)):
        for j in range(i + 1, len(lines)):
            (w1, a), (w2, b) = lines[i], lines[j]
            if w1 != w2 and SequenceMatcher(None, a, b).ratio() >= 0.7:
                issues.append(f"{w1}와 {w2}에 거의 같은 문장이 있습니다 — {b}")
    return issues


# ── 2026-12-02 MD 지적: 사이즈팁 4개가 '허리…맞고' + '곧게 떨어진다'로 반복, 추천 문장 '…분 벨벳 분' ─────
_TIP_IGNORE_STEMS = {"입", "좋", "있", "없", "하", "느", "체형", "정도", "더", "잘", "수", "때", "것", "편", "이", "그", "부담", "여유"}
_TIP_STEM_ENDINGS = re.compile(r"(?:게|은|는|고|며|어|아|이|히|하게|하고|해)$")


def _tip_stem(word: str) -> str:
    word = _JOSA.sub("", word)
    if len(word) >= 3:
        return word[:2]
    return _TIP_STEM_ENDINGS.sub("", word) or word


# 부위 이름은 사이즈팁의 핵심이라 체형마다 반복돼도 된다(MD가 '허리는 안정적으로 맞고'를 4체형 모두 좋다고 표시).
_TIP_BODY_STEMS = {"허리", "허리선", "힙", "힙선", "엉덩", "품", "어깨", "기장", "허벅", "종아", "발목", "밑단", "하체", "사이", "맞"}
# MD가 반복이라고 빨간색 표시한 결론 표현: 2개 체형 이상이면 반복.
_TIP_CONCLUSIONS = {"곧게·곧은": r"곧[게은]", "정돈": r"정돈", "깔끔": r"깔끔", "단정": r"단정"}
# 사이즈 정보가 아닌 상품 디테일 소개(4차 MD: '상세정보를 풀어 쓴 내용이 대부분').
TIP_DETAIL_WORDS = re.compile(r"슬릿|트임|포켓|주머니|지퍼|단추|여밈|벨트\s*고리|텍스처|벨벳|광택|컬러|그레이|원단|소재")


TIP_LENGTH_WORDS = re.compile(r"기장|끝선|밑단|내려오|내려와|종아리|발목|복숭아뼈|무릎")


def _tip_ending(line: str) -> str:
    s = line.strip().rstrip(".!?~ ")
    if s.endswith("니다"):
        return "니다"
    if s.endswith("요"):
        return "요"
    return s[-1:] if s else ""


def check_size_tip_variety(copy: Dict[str, Any]) -> List[str]:
    """결론 표현 반복(곧게 2번 이상 등)과 사이즈 정보 대신 상품 디테일을 쓴 팁."""
    tips = copy.get("size_tips", {})
    stems_per_tip = []
    texts = []
    for key in TIP_KEYS:
        lines = tips.get(key, [])
        texts.append(" ".join(lines))
        words = re.findall(r"[가-힣]{2,}", " ".join(lines))
        stems_per_tip.append({_tip_stem(w) for w in words} - _TIP_IGNORE_STEMS - _TIP_BODY_STEMS)
    issues = []
    counts: Dict[str, int] = {}
    for stems in stems_per_tip:
        for stem in stems:
            counts[stem] = counts.get(stem, 0) + 1
    repeated = {stem for stem, n in counts.items() if n >= 3}
    for label, pattern in _TIP_CONCLUSIONS.items():
        if sum(1 for t in texts if re.search(pattern, t)) >= 2:
            repeated.add(label)
    if repeated:
        issues.append(f"사이즈팁: '{', '.join(sorted(repeated))}' 표현이 여러 체형에 반복됩니다. "
                      "허리·힙이 어떻게 맞는지는 그대로 두고, 겹치는 표현만 다른 말로 바꿔 주세요.")
    for idx, label in ((0, "첫"), (1, "두 번째")):
        starts = []
        for key in TIP_KEYS:
            lines = tips.get(key, [])
            words = re.findall(r"[가-힣]{2,}", lines[idx]) if len(lines) > idx else []
            if words:
                starts.append(_tip_stem(words[0]))
        if starts and max(starts.count(s) for s in set(starts)) >= 2:
            issues.append(f"사이즈팁: {label} 문장이 여러 체형에서 같은 말로 시작합니다('{max(set(starts), key=starts.count)}…'). "
                          "네 사람에게 따로 설명하듯 체형마다 다른 말로 시작해 주세요(허리·힙·기장·체형 고민 등).")
    length_tips = [key for key in TIP_KEYS if len(tips.get(key, [])) > 1 and TIP_LENGTH_WORDS.search(tips[key][1])]
    if len(length_tips) >= 3:
        issues.append("사이즈팁: 둘째 문장이 거의 모두 기장 이야기입니다. 기장은 2개 체형까지만, "
                      "나머지는 앉을 때 여유·상의를 넣어 입을 여유·사이즈 선택 조언으로 바꿔 주세요.")
    endings = {_tip_ending(line) for key in TIP_KEYS for line in tips.get(key, []) if line.strip()}
    if len([1 for key in TIP_KEYS for line in tips.get(key, []) if line.strip()]) >= 6 and len(endings) == 1:
        issues.append("사이즈팁: 모든 문장의 끝맺음이 같습니다. 체형마다 '~해요', '~습니다', '~네요', '~편이에요'처럼 문체를 섞어 주세요.")
    for key in TIP_KEYS:
        for line in tips.get(key, []):
            if TIP_DETAIL_WORDS.search(line):
                issues.append(f"사이즈팁 {TIP_NAMES[key]}: 상품 디테일 소개입니다. 그 체형에서 사이즈가 어떻게 맞는지로 바꿔 주세요 — {line}")
    return issues


def check_recommend_tail(copy: Dict[str, Any]) -> List[str]:
    return [f"추천 문장 끝에 단어가 덧붙었습니다('…분 ○○ 분'): {line}"
            for line in copy.get("recommend_lines", []) if re.search(r"\s분\s+\S+(?:\s+\S+)?\s분$", line)]


FIBER_NAMES = {  # 소재 칸 이름 → 원단컷에서 찾을 표현
    "면": r"(?<![가-힣])면(?=\s|혼방|과|이|의|소재|$)|코튼", "레이온": r"레이온", "폴리": r"폴리", "울": r"(?<![가-힣])울(?![가-힣]{0,1}림)|양모|wool",
    "캐시미어": r"캐시미어", "나일론": r"나일론", "아크릴": r"아크릴", "텐셀": r"텐셀", "모달": r"모달", "린넨": r"린넨|마\s혼방",
    "스판": r"스판", "아세테이트": r"아세테이트", "실크": r"실크", "앙고라": r"앙고라", "알파카": r"알파카", "비스코스": r"비스코스",
}


FABRIC_VAGUE = re.compile(r"기본(?:이|기|을|적)|안정적|안정감|베이스")


def check_fabric_cut(point: Dict[str, Any], spec: Optional[Dict[str, Any]]) -> List[str]:
    """2026-12-04 MD: '원단컷은 상단에 소재와 소재 설명을 충분히 반영해서 좀 더 상세하게'."""
    lines = [x for x in point.get("fabric_cut") or [] if x.strip()]
    if not lines:
        return []
    issues = []
    if len(lines) < 3:
        issues.append("포인트 코멘트 원단컷: 너무 짧습니다. 제목 한 줄 + 소재·소재 특징을 풀어 쓴 2~4줄로 써 주세요.")
    material = (spec or {}).get("material", "")
    fibers = [name for name in FIBER_NAMES if name in material]
    text = " ".join(lines)
    if fibers and not any(re.search(FIBER_NAMES[f], text) for f in fibers):
        issues.append(f"포인트 코멘트 원단컷: 소재({', '.join(fibers)})가 드러나지 않습니다. "
                      "어떤 섬유인지와 소재 특징(결·촉감·두께감)을 풀어 써 주세요.")
    return issues + ratio_issues(lines, material, "포인트 코멘트 원단컷")


def ratio_issues(lines: List[str], material: str, label: str) -> List[str]:
    """2026-12-04 MD: '원단 설명에는 혼용율을 확실하게 어필해 주면 좋겠어'.
    미샵 베스트50처럼 주 섬유든 고객이 반기는 섬유(울6% 등)든, 소재 칸의 함량 하나 이상을 %로 밝힌다."""
    ratios = [(name, int(num)) for name, num in re.findall(r"([가-힣A-Za-z]+)\s*(\d{1,3})(?!\d)", material or "")]
    if not ratios:
        return []
    issues = []
    text = " ".join(lines)
    used = [int(n) for n in re.findall(r"(\d{1,3})\s*%", text)]
    allowed = {r for _, r in ratios}
    if not any(n in allowed for n in used):
        main_name, main_ratio = max(ratios, key=lambda x: x[1])
        issues.append(f"{label}: 혼용률이 드러나지 않습니다. '{main_name} {main_ratio}%'처럼 함량을 밝혀 어필해 주세요.")
    # 2026-12-04 MD: '면 84% 함량으로 기본이 안정적입니다 -> 문장이 이상함'
    vague = [x for x in lines if re.search(r"\d\s*%", x) and FABRIC_VAGUE.search(x)]
    if vague:
        issues.append(f"{label}: 함량 문장이 막연합니다('기본', '안정적' 같은 말). 그 함량이 주는 촉감·질감·두께감으로 "
                      "써 주세요(예: '면 84%라 손끝에 닿는 느낌이 부드럽습니다.') — " + " | ".join(vague))
    wrong = sorted({n for n in used if n not in allowed})
    if wrong:
        issues.append(f"{label}: 소재 칸에 없는 함량입니다({', '.join(f'{n}%' for n in wrong)}). 소재 칸 숫자 그대로 써 주세요.")
    return issues


def check_material_desc(copy: Dict[str, Any], spec: Dict[str, Any]) -> List[str]:
    """2026-12-08 MD: 소재설명을 미샵 베스트50처럼 상세하게 — 혼용률 %가 빠지면 다시 쓰기."""
    return ratio_issues(copy.get("material_desc_lines") or [], (spec or {}).get("material", ""), "소재설명")


def check_point_comment(copy: Dict[str, Any], spec: Optional[Dict[str, Any]] = None) -> List[str]:
    """포인트 코멘트(포토샵 문구)에도 같은 말투 기준을 적용한다."""
    issues = []
    point = copy.get("point_comment") or {}
    issues += check_fabric_cut(point, spec)
    for key, lines in point.items():
        for line in lines:
            if key == "fit_length" and CM.search(line) and re.search(r"\d+\s*[-~]\s*\d+\s*cm\s*(?:체형|키)", line):
                continue  # 길이 옵션의 키 기준 추천('156-162cm 체형은 숏 길이')은 MD 예시대로 허용
            if CM.search(line) or SPEC_NARRATION.search(line) or INVENTED_MECHANISM.search(line) or CARE_WORDS.search(line):
                issues.append(f"포인트 코멘트: cm·스펙표 말투·세탁 이야기는 빼 주세요 — {line}")
            if ODD_WORDS.search(line):
                issues.append(f"포인트 코멘트: '표정', '손이 가는 디테일' 같은 애매한 말은 빼 주세요 — {line}")
            if JARGON.search(line):
                issues.append(f"포인트 코멘트: '리브'처럼 일반 고객이 모르는 말입니다. '시보리', '골지'처럼 쉬운 말로 — {line}")
            # 2026-12-03 MD: '오트베이지·인디핑크·차콜 -> 컬러명만 나열하면 어떡해?'
            if re.search(r"[·,/]", line) and len({c for c in KNOWN_COLORS if c in line}) >= 2:
                issues.append(f"포인트 코멘트: 컬러 이름만 나열했습니다. 컬러가 주는 느낌이나 고르는 재미로 써 주세요 — {line}")
    heads = point.get("headline", [])
    if len(heads) >= 4:
        two_line = sum(1 for h in heads if "/" in h)
        question = sum(1 for h in heads if "?" in h)
        others = {x for k in ("fabric_cut", "detail_cut", "appeal") for x in point.get(k, [])}
        if two_line < len(heads) // 2 or question < 1 or any(h in others for h in heads):
            issues.append("포인트 코멘트 헤드라인: 특징 나열에 가깝습니다. 절반 이상은 ' / ' 두 줄 후킹 문구로, 1개 이상은 질문으로, "
                          "원단컷·디테일컷·어필과 다른 말로 고객의 고민·바람을 건드려 주세요.")
    detail_heads = [h for h in heads if HEADLINE_DETAIL_WORDS.search(h)]
    if detail_heads:
        issues.append("포인트 코멘트 헤드라인: 포켓·리벳·스티치·슬릿 같은 디테일 이름은 디테일컷에 두고, 헤드라인은 고객의 고민·바람을 "
                      "건드리는 문구로 써 주세요 — " + " | ".join(detail_heads))
    for line in heads:
        # 2026-12-02 MD: '무릎 아래로 단정하게 떨어지는' — 꾸미는 말로 끝나 순서가 뒤바뀐 것처럼 읽힘.
        # 후보의 앞줄('다리선이 예뻐지는 / 커브 배럴 와이드핏')은 꾸미는 말로 끝나도 된다 — 마지막 줄만 본다.
        last = re.split(r"\s*/\s*", line.strip())[-1].rstrip(",. ")
        if HEADLINE_DANGLING.search(last):
            issues.append(f"포인트 코멘트 헤드라인: 꾸미는 말로 끝나 다음 줄과 순서가 뒤바뀐 것처럼 읽힙니다 — {line}")
    return issues


ODD_WORDS = re.compile(r"표정|(?:포켓|디테일|단추|여밈)[^.]{0,12}손이\s*가는|손이\s*가는\s*디테일")
# 2026-12-03 MD: '시보리 리브 -> 무슨 단어인지 일반고객이 알기 어려워'
JARGON = re.compile(r"(?<!올)리브")  # '올리브'(컬러)는 제외
THIS_PRODUCT = re.compile(r"^\s*[\"“]?(?:이|본|해당)\s*(?:제품|상품)(?:은|는|이|의)?\s")
# 2026-12-03 MD 표시: '캐주얼 무드 더하는 / 5포켓+리벳 디테일', '앞중심 세로 스티치 / …', '밑단 일자 컷 / …'
HEADLINE_DETAIL_WORDS = re.compile(r"포켓|리벳|스티치|벨트\s*고리|슬릿|트임|지퍼|단추|밑단|시보리|절개|여밈|카라|소매단")
HEADLINE_DANGLING = re.compile(r"(?:는|은|한|된|던|난|진|운|인|운|할|될)$")


SENTENCE_END = re.compile(r"(?:다|요|죠|까|네|세요)[.!?…~]*[\"'”’)]*$")


def check_unfinished_sentences(copy: Dict[str, Any]) -> List[str]:
    """'…단정함이 필요한 날.', '…출근 룩으로 깔끔하게.'처럼 서술어 없이 끝난 문장(2026-12-02 MD 4차).
    추천 문장('~분')과 FAQ 질문은 원래 명사구·의문형이라 제외한다."""
    from core.templates import split_sentences

    issues = []
    for where, line in _located_lines(copy):
        if where == "추천" or (where == "FAQ" and line.rstrip().endswith("?")):
            continue
        for sentence in split_sentences(line):
            if not SENTENCE_END.search(sentence.strip()):
                issues.append(f"{where}: 문장이 '~습니다/~요'로 끝나지 않고 갑자기 끝났습니다 — {sentence}")
    return issues


def check_odd_words(copy: Dict[str, Any]) -> List[str]:
    issues = [f"{where}: '표정', '손이 가는 디테일' 같은 애매한 말입니다(MD 지적) — {line}"
              for where, line in _located_lines(copy) if ODD_WORDS.search(line)]
    issues += [f"{where}: '리브'는 일반 고객이 모르는 말입니다. '시보리', '골지'처럼 쉬운 말로 바꿔 주세요 — {line}"
               for where, line in _located_lines(copy) if JARGON.search(line)]
    # 2026-12-03 MD: '이 제품은 래글런 소매가…' → '…만들어 주는 가디건입니다.'
    issues += [f"{where}: '이 제품은'으로 시작하면 AI 같습니다. '~해 주는 가디건입니다'처럼 상품 종류로 받아 주세요 — {line}"
               for where, line in _located_lines(copy) if THIS_PRODUCT.search(line)]
    return issues


# 자동으로 한 번 더 다듬을 때 기준이 되는 점검. 문장이 겹치는지·자주 나오는지·컬러는 참고 표시만 한다
# (다듬기가 많을수록 문장이 부자연스러워졌다 — 2026-12-02 5차 점검).
def auto_fix_issues(copy: Dict[str, Any], spec: Dict[str, Any]) -> List[str]:
    return (check_counts(copy) + check_measurements(copy, spec) + check_claims(copy, spec)
            + check_recommend(copy, spec) + check_size_tips(copy) + check_style(copy) + check_material_naming(copy, spec) + check_material_desc(copy, spec)
            + check_conversational_cm(copy) + check_faq_logic(copy, spec)
            + check_size_tip_variety(copy) + check_recommend_tail(copy) + check_odd_words(copy)
            + check_unfinished_sentences(copy))


def review_copy(copy: Dict[str, Any], spec: Dict[str, Any]) -> List[str]:
    return (check_counts(copy) + check_measurements(copy, spec) + check_colors(copy, spec) + check_claims(copy, spec)
            + check_recommend(copy, spec) + check_size_tips(copy) + check_style(copy) + check_material_naming(copy, spec) + check_material_desc(copy, spec)
            + check_conversational_cm(copy) + check_faq_logic(copy, spec) + check_duplicate_sentences(copy)
            + check_size_tip_variety(copy) + check_recommend_tail(copy) + check_odd_words(copy) + check_point_comment(copy, spec)
            + check_unfinished_sentences(copy)
            + check_repetition(copy, spec))
