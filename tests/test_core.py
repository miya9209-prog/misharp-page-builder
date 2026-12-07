"""API 키 없이 도는 점검: 문서 읽기, 출력 양식, 자동 점검, AI 응답 처리(가짜 클라이언트), HWP 파일."""
import io
import json
import os
import struct
import sys
import unittest
import zipfile
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import ai, checks, prompts  # noqa: E402
from core.doc_reader import DocReadError, _hwp_records_text, read_document  # noqa: E402
from core.exporter import result_to_hwp_bytes, safe_file_stem  # noqa: E402
from core.templates import (  # noqa: E402
    DIVIDER_MARKER,
    apply_color_count_to_name,
    format_measurement_lines,
    normalize_copy,
    render_output,
)

SPEC = dict(ai.empty_spec(), product_name="보송 라운드 니트", category="니트", color="1 아이보리 2 블랙",
            material="울6 텐셀45 레이온37 나일론12", country="한국",
            measurements="F 어깨단면 40 / 가슴둘레 112 / 소매길이 58 / 총장 66")

COPY_RAW = {
    "material_desc_lines": ["텐셀45% 울 혼용의 부드러운 촉감입니다.", "은은한 광택이 있습니다.", "구김이 적은 편입니다."],
    "recommend_lines": ["출근룩 니트를 찾으시는 분", "울 텐셀 혼방의 은은한 광택을 원하는 분께", "구김 적은 니트를 중시하시는 분", "라운드 니트 하나로 코디를 끝내고 싶은 분."],
    "review_lines": ["품이 넉넉해 셔츠를 받쳐 입기 좋아요.", "엉덩이 윗선에서 끝나는 기장이에요.", "라운드넥이라 목선이 깔끔해 보여요.", "소매 끝이 손목을 살짝 덮어요."],
    "faqs": [{"q": "Q. 부해 보일까요?", "a": "A. 품이 넉넉하지만 어깨선이 정돈돼 부해 보이지 않는 편입니다."},
             {"q": "Q. 출근룩으로도 단정할까요?", "a": "A. 네, 차분한 광택 덕분에 슬랙스와 잘 어울려요."},
             {"q": "Q. 니트 위에도 입을 수 있나요?", "a": "A. 네, 얇은 니트까지는 무리 없이 겹쳐 입을 수 있어요."},
             {"q": "Q. 구김이 잘 가나요?", "a": "A. 구김이 적은 편이라 하루 종일 깔끔하게 입기 좋아요."}],
    "md_sections": {"choice": ["선택 이유 문단입니다."], "fabric": ["원단 문단입니다."], "fit": ["핏 문단입니다."], "occasion": ["코디 문단입니다."]},
    "size_tips": {"55": ["어깨선이 살짝 내려와요.", "기장이 엉덩이를 덮어요."], "66": ["품에 여유가 있어요.", "셔츠를 받쳐 입기 좋아요."],
                  "66half": ["팔둘레가 편안해요.", "니트 위에도 걸치기 좋아요."], "77": ["앞을 여며도 답답하지 않습니다.", "단독으로 입어도 단정해요."]},
}


class FakeClient:
    """chat.completions.create 응답을 차례로 돌려준다.

    포인트 코멘트는 본문과 동시에 요청되므로, 포인트 코멘트 요청에는 'headline' 키가 있는 응답을 골라 준다.
    """

    def __init__(self, *payloads):
        import threading

        self.payloads = list(payloads)
        self.calls = []
        self._lock = threading.Lock()
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        with self._lock:
            self.calls.append(kwargs)
            is_point = kwargs.get("response_format", {}).get("json_schema", {}).get("name") == "point_comment"
            index = next((i for i, p in enumerate(self.payloads)
                          if isinstance(p, dict) and ("headline" in p) == is_point), 0)
            content = json.dumps(self.payloads.pop(index), ensure_ascii=False)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content, refusal=None))])


class TemplateTests(unittest.TestCase):
    def test_color_count_name(self):
        self.assertEqual(apply_color_count_to_name("보송 니트", "1 아이보리 2 블랙"), "보송 니트 (2 color)")
        self.assertEqual(apply_color_count_to_name("보송 니트 (3 color)", "블랙/네이비"), "보송 니트 (2 color)")
        self.assertEqual(apply_color_count_to_name("보송 니트 ( color)", ""), "보송 니트")
        self.assertEqual(apply_color_count_to_name("", "브라운, 블랙"), "(2 color)")  # 상품명이 빈 스펙 문서

    def test_normalize_copy(self):
        copy = normalize_copy(COPY_RAW)
        self.assertTrue(all(x.endswith("분") for x in copy["recommend_lines"]))
        self.assertEqual(copy["faqs"][0]["q"], "부해 보일까요?")
        self.assertEqual(copy["faqs"][0]["a"], "품이 넉넉하지만 어깨선이 정돈돼 부해 보이지 않는 편입니다.")

    def test_output_layout(self):
        out = render_output(SPEC, normalize_copy(COPY_RAW))
        for marker in ("상품명 : 보송 라운드 니트 (2 color)", "제조국 : 한국", "텍스트 소스", "MD원고(상품 설명 소스)",
                       DIVIDER_MARKER, "✓ 이런 분께 추천해요!", "Q. 부해 보일까요?<br>", "[이 상품을 초이스한 이유입니다.]",
                       '<div id="Subtap">', "ㅇ66반 (95) 163cm 59kg", "F 어깨단면 40"):
            self.assertIn(marker, out)
        self.assertLess(out.index("착용 전 체크 포인트"), out.index(DIVIDER_MARKER))
        self.assertLess(out.index(DIVIDER_MARKER), out.index("(FAQ)"))

    def test_missing_country_is_visible(self):
        out = render_output(dict(SPEC, country=""), normalize_copy(COPY_RAW))
        self.assertIn("제조국 : 미입력 (확인 필요)", out)

    def test_measurement_format(self):
        html = format_measurement_lines(["S 어깨 38 M 어깨 40 L 어깨 42 단위:cm"])
        self.assertIn("<br>M 어깨 40", html)
        self.assertTrue(html.endswith("(단위: cm)"))


class VelvetFeedbackTests(unittest.TestCase):
    """2026-12-02 벨벳 스커트 MD 빨간 글씨 수정사항."""

    def test_checkpoint_lines_are_quoted(self):
        out = render_output(SPEC, normalize_copy(COPY_RAW))
        self.assertIn('"품이 넉넉해 셔츠를 받쳐 입기 좋아요."<br>', out)

    def test_point_comment_block(self):
        raw = json.loads(json.dumps(COPY_RAW))
        raw["point_comment"] = {"headline": ["차분한 벨벳의 결", "롱 H라인의 단정함"], "fabric_cut": ["결이 은은한 벨벳"],
                                "detail_cut": ["앞 5포켓 디테일"], "appeal": ["출근부터 모임까지"]}
        out = render_output(SPEC, normalize_copy(raw))
        block = out[out.index("○ 포인트 코멘트"):out.index("텍스트 소스")]
        for marker in ("1. 동영상", "2. 헤드라인\n보송 라운드 니트 (2 color)\n※ 헤드라인 후보 2개 — 하나를 골라 쓰세요 (' / '는 줄바꿈 자리)\n1안) 차분한 벨벳의 결", "3. (원단컷)\n결이 은은한 벨벳",
                       "4. (디테일컷)", "5. (핵심어필 포인트)\n출근부터 모임까지"):
            self.assertIn(marker, block)
        empty = render_output(SPEC, normalize_copy(COPY_RAW))
        self.assertIn("○ 포인트 코멘트\n-\n" + "\n" * 9 + "-", empty)  # 비어 있으면 예전처럼 빈 줄 9개

    def test_natural_wrap_keeps_phrases(self):
        from core.templates import natural_wrap
        lines = natural_wrap("H라인이라 보폭이 걱정될 수 있어요. 뒷중심 트임을 넣어 롱 기장에서도 걸음에 여유를 챙겼습니다.")
        self.assertEqual(lines[0], "H라인이라 보폭이 걱정될 수 있어요.")  # 새 문장은 새 줄
        self.assertTrue(any("뒷중심 트임" in l for l in lines))
        lines = natural_wrap("하루 종일 입을 스커트라면 실용성도 중요합니다. 앞 지퍼와 단추 여밈, 5포켓과 벨트고리까지 갖춰 출근부터 저녁 모임까지 손이 자주 갈 구성입니다.")
        self.assertEqual(lines[0], "하루 종일 입을 스커트라면 실용성도 중요합니다.")
        self.assertTrue(all(len(l) <= 28 for l in lines))
        self.assertEqual(" ".join(lines).replace("  ", " "), "하루 종일 입을 스커트라면 실용성도 중요합니다. 앞 지퍼와 단추 여밈, 5포켓과 벨트고리까지 갖춰 출근부터 저녁 모임까지 손이 자주 갈 구성입니다.")

    def test_hwp_header_is_table(self):
        out = render_output(SPEC, normalize_copy(COPY_RAW))
        xml = zipfile.ZipFile(io.BytesIO(result_to_hwp_bytes(out))).read("word/document.xml").decode("utf-8")
        self.assertEqual(xml.count("<w:tbl>"), 1)
        self.assertEqual(xml.count("<w:tr"), 5)  # 컬러·사이즈·소재·소재설명·제조국
        self.assertIn("텐셀45% 울 혼용의 부드러운 촉감입니다.", xml)

    def test_size_tip_variety(self):
        velvet = {"size_tips": {
            "55": ["허리는 안정적으로 맞고 H라인이 다리 라인을 따라 곧게 떨어집니다.", "톤 다운된 그레이가 차분합니다."],
            "66": ["허리와 힙에 과한 끼임 없이 단정히 맞고, 곧은 실루엣이 깔끔합니다.", "뒤 트임 덕분에 계단 오를 때도 편합니다."],
            "66half": ["허리선은 안정적으로 감기고, 힙선은 H라인을 따라 매끈하게 내려옵니다.", "니트를 넣어 입어도 깔끔합니다."],
            "77": ["허리를 안정감 있게 잡아 주고 전체 실루엣은 곧게 떨어집니다.", "긴 이동에도 보폭에 여유가 있습니다."]}}
        joined = " ".join(checks.check_size_tip_variety(velvet))
        self.assertIn("곧", joined)
        self.assertIn("'허리…'", joined)  # 5차 MD: 4개 모두 '허리…'로 시작하면 반복
        self.assertIn("그레이", joined)    # 상품 디테일 소개
        self.assertEqual(checks.check_size_tip_variety(normalize_copy(COPY_RAW)), [])

    def test_size_tip_second_sentence_same_topic(self):
        """라이브: 4체형 둘째 문장이 모두 '기장은 …'으로 시작 → 반복."""
        tips = {"55": ["허리는 안정적으로 맞아요.", "기장은 종아리 아래로 내려와요."],
                "66": ["허리는 딱 맞고 힙은 살짝 여유 있어요.", "기장은 종아리선에 걸쳐요."],
                "66half": ["허리선이 편하게 감겨요.", "기장은 발목 위에서 멈춰요."],
                "77": ["허리가 알맞게 맞아요.", "앉을 때 허리가 조이지 않아요."]}
        joined = " ".join(checks.check_size_tip_variety({"size_tips": tips}))
        self.assertIn("두 번째 문장", joined)
        self.assertIn("첫 문장", joined)  # 5차 MD: 4개 모두 '허리는…'으로 시작하는 것도 문제
        self.assertIn("기장 이야기", joined)  # 둘째 문장 3개가 기장

    def test_fabric_cut_reflects_material(self):
        # 2026-12-04 MD: 원단컷은 소재와 소재 설명을 충분히 반영해서 더 상세하게.
        spec = {"material": "면84+레이온8+폴리에스터11 (건조기 사용 금지)"}
        short = {"fabric_cut": ["세로 결이 고운 벨벳 텍스처", "차분함이 도는 그레이 톤", "표면에 은근한 입체감이"]}
        issues = checks.check_fabric_cut(short, spec)
        self.assertTrue(any("소재" in x for x in issues))
        self.assertTrue(any("너무 짧" in x for x in checks.check_fabric_cut({"fabric_cut": ["벨벳 결", "그레이"]}, spec)))
        good = {"fabric_cut": ["은은하게 빛나는 세로 골 벨벳", "면 84% 함량에 레이온과 폴리에스터를 더해",
                               "손끝에 부드럽게 닿는 원단입니다.", "중간 두께라 한 벌로 입기 좋습니다."]}
        self.assertEqual(checks.check_fabric_cut(good, spec), [])
        self.assertEqual(checks.check_fabric_cut(good, {}), [])
        # 2026-12-04 MD: 혼용률을 확실하게 어필 — 이름만 쓰면 다시 쓰기, 소재 칸에 없는 숫자도 걸린다.
        names_only = {"fabric_cut": ["은은함이 사는 벨벳 텍스처", "면·레이온·폴리에스터 혼방으로 차분한 결을 살렸습니다.",
                                     "표면의 고운 골 조직이 깊이감을 더합니다."]}
        self.assertTrue(any("혼용률" in x for x in checks.check_fabric_cut(names_only, spec)))
        wrong = {"fabric_cut": good["fabric_cut"] + ["레이온 10%가 더해져 매끈합니다."]}
        self.assertTrue(any("10%" in x for x in checks.check_fabric_cut(wrong, spec)))
        # 2026-12-04 MD: '면 84% 함량으로 기본이 안정적입니다 -> 문장이 이상함'
        vague = {"fabric_cut": ["세로 골이 살아 있는 벨벳 텍스처", "면 84% 함량으로 기본이 안정적입니다.",
                               "레이온 8%와 폴리에스터 11%가 결을 차분히 잡아 줍니다."]}
        self.assertTrue(any("막연" in x for x in checks.check_fabric_cut(vague, spec)))
        vague["fabric_cut"][1] = "면 84%라 손끝에 닿는 느낌이 부드럽습니다."
        self.assertEqual(checks.check_fabric_cut(vague, spec), [])
        raw = json.loads(json.dumps(COPY_RAW))
        raw["point_comment"] = {"headline": ["a"], "fabric_cut": good["fabric_cut"] + ["다섯째 줄도 남긴다"],
                                "detail_cut": [], "appeal": [], "fit_length": []}
        self.assertEqual(len(ai.trim_copy(normalize_copy(raw))["point_comment"]["fabric_cut"]), 5)

    def test_material_desc_and_point_photos_best50(self):
        # 2026-12-08 MD: 소재설명·포인트 원고를 미샵 베스트50처럼 — 혼용률 %, 사진을 보고 쓰기.
        spec = {"material": "울6+아크릴62+폴리에스터32"}
        names_only = {"material_desc_lines": ["울, 아크릴, 폴리에스터 혼용 원사입니다.", "잔털감이 있습니다.", "포근합니다."]}
        self.assertTrue(any("혼용률" in x for x in checks.check_material_desc(names_only, spec)))
        best = {"material_desc_lines": ["아주 가볍고 포근한 감촉을 전하는 울6% 아크릴, 폴리에스터 혼용 원사입니다.",
                                        "표면의 은은한 잔털감으로 깊이 있는 무드를 전합니다.", "맨살에 닿아도 까슬함이 없습니다."]}
        self.assertEqual(checks.check_material_desc(best, spec), [])  # 주 섬유가 아니어도(울6%) 소재 칸 함량이면 통과
        self.assertIn("REAL TIME BEST", prompts.NAME_SYSTEM)
        names = ai.suggest_names(FakeClient({"names": ["벨르 벨벳 H라인 스커트", "엘린 벨벳 롱 H라인 스커트", "엘린 벨벳 롱 H라인 스커트"]}),
                                 "gpt-5", "스커트")
        self.assertEqual(names, ["엘린 벨벳 롱 H라인 스커트"])  # 기존 애칭 그대로·중복은 뺀다
        point = {"headline": ["a", "b"], "fabric_cut": ["c", "텐셀 45% 원단", "e"], "detail_cut": ["d"], "appeal": ["e"]}
        client = FakeClient(json.loads(json.dumps(COPY_RAW)), point)
        ai.generate_full(client, "gpt-5", SPEC, "", ["data:image/png;base64,AAAA"])
        point_call = next(c for c in client.calls if c["response_format"]["json_schema"]["name"] == "point_comment")
        body_call = next(c for c in client.calls if c["response_format"]["json_schema"]["name"] == "detail_page_copy")
        self.assertTrue(any(p.get("type") == "image_url" for p in point_call["messages"][1]["content"]))
        self.assertIsInstance(body_call["messages"][1]["content"], str)  # 본문 원고는 그대로(사진 없이)

    def test_point_headline_options_and_fit_length(self):
        """2026-12-03 MD: 헤드라인 후킹 후보 여러 개, 길이·핏 포인트(상품에 따라), 원단·디테일·어필은 그대로."""
        from core.ai import trim_copy
        heads = ["다리선이 예뻐지는 / 커브 배럴 와이드핏", "그야말로 4050의 우아한 핏", "겉은 매끈, 속은 포근",
                 "수선이 필요 없는, / 나에게 꼭 맞춘 기모 데님", "차분한 슬랙스 찾으세요?", "a / b", "c", "d", "e"]
        raw = json.loads(json.dumps(COPY_RAW))
        raw["point_comment"] = {"headline": heads, "fabric_cut": ["f"], "detail_cut": ["g"], "appeal": ["h"], "fit_length": []}
        copy = trim_copy(normalize_copy(raw))
        self.assertEqual(len(copy["point_comment"]["headline"]), 8)
        out = render_output(SPEC, copy)
        self.assertIn("2. 헤드라인\n", out)
        self.assertIn("※ 헤드라인 후보 8개 — 하나를 골라 쓰세요", out)  # MD: '여러가지 헤드라인 안을 제시한거야? 뭐지?'
        self.assertIn("1안) 다리선이 예뻐지는 / 커브 배럴 와이드핏\n2안) 그야말로 4050의 우아한 핏\n", out)
        self.assertNotIn("6. (길이·핏 포인트)", out)  # 비어 있으면 출력하지 않는다
        copy["point_comment"]["fit_length"] = ["허리에서 밑단까지 부드럽게 이어지는 커브 라인", "156-162cm 체형은 숏 길이"]
        out = render_output(SPEC, copy)
        self.assertIn("6. (길이·핏 포인트)\n허리에서 밑단까지 부드럽게 이어지는 커브 라인\n156-162cm 체형은 숏 길이\n", out)
        issues = " ".join(checks.check_point_comment(copy))
        self.assertNotIn("다리선이 예뻐지는", issues)   # 앞줄이 꾸미는 말이어도 뒷줄이 받으면 괜찮다
        self.assertNotIn("156-162cm", issues)          # 길이 옵션의 키 기준 추천은 허용
        copy["point_comment"]["headline"] = ["무릎 아래로 단정하게 떨어지는"]
        self.assertTrue(any("꾸미는 말" in x for x in checks.check_point_comment(copy)))
        # 라이브: 후보 8개가 모두 특징 나열(두 줄·질문 없음) → 후킹 문구 아님
        copy["point_comment"]["headline"] = ["잔잔한 멜란지의 담백한 무드", "나그랑 절개로 부드러운 어깨선", "힙을 살짝 덮는 여유 핏",
                                             "세 가지 컬러로 취향 선택", "시보리 밴드로 단정한 마감", "편안함을 챙긴 데일리 맨투맨"]
        self.assertTrue(any("특징 나열" in x for x in checks.check_point_comment(copy)))
        copy["point_comment"]["headline"] = heads[:5] + ["편하게 입어도 / 단정해 보이고 싶은 날"]
        self.assertFalse(any("특징 나열" in x for x in checks.check_point_comment(copy)))
        self.assertFalse(any("디테일 이름" in x for x in checks.check_point_comment(copy)))
        # MD 표시: 디테일 이름을 늘어놓은 후보
        copy["point_comment"]["headline"] = heads[:5] + ["캐주얼 무드 더하는 / 5포켓+리벳 디테일"]
        self.assertTrue(any("디테일 이름" in x for x in checks.check_point_comment(copy)))

    def test_md_this_product_opening_flagged(self):
        """2026-12-03 MD: '이 제품은 래글런 소매가…'는 AI 같다 → '…만들어 주는 가디건입니다.'"""
        raw = json.loads(json.dumps(COPY_RAW))
        raw["md_sections"]["choice"] = ["이 제품은 래글런 소매가 어깨선을 이어", "부드럽고 단정한 인상을 만들어 줘요."]
        self.assertTrue(any("이 제품은" in x for x in checks.check_odd_words(normalize_copy(raw))))
        raw["md_sections"]["choice"] = ["래글런 소매가 어깨선을 이어", "부드럽고 단정한 인상을 만들어 주는 가디건입니다."]
        self.assertFalse(any("이 제품은" in x for x in checks.check_odd_words(normalize_copy(raw))))

    def test_raglan_md_red_marks(self):
        """2026-12-03 나그랑 맨투맨 MD: 컬러명 나열, '리브', '국내 제작을 선호하는 상의를 찾는 분'(비문)."""
        raw = json.loads(json.dumps(COPY_RAW))
        raw["point_comment"] = {"headline": ["단정한 맨투맨 찾으세요?", "멜란지에 나그랑으로 포인트"],
                                "fabric_cut": ["은근한 멜란지 결의 표면감", "오트베이지·인디핑크·차콜"],
                                "detail_cut": ["라운드 넥에 시보리 리브", "나그랑 절개로 캐주얼 무드"],
                                "appeal": ["세 가지 컬러로 취향 선택", "올리브 컬러의 차분함"]}
        raw["recommend_lines"][3] = "국내 제작을 선호하는 상의를 찾는 분"
        raw["review_lines"][0] = "라운드 넥에 시보리 리브가 더해져, 목선이 단정하게 정리됩니다."
        copy = normalize_copy(raw)
        point = " ".join(checks.check_point_comment(copy))
        self.assertIn("컬러 이름만 나열", point)
        self.assertIn("'리브'", point)
        self.assertNotIn("올리브", point)  # 컬러 '올리브'는 용어가 아니다
        self.assertNotIn("멜란지에 나그랑", point)
        self.assertTrue(any("제조국" in x for x in checks.check_recommend(copy, SPEC)))
        self.assertTrue(any("리브" in x and "체크 포인트" in x for x in checks.check_odd_words(copy)))

    def test_size_tip_same_style_flagged(self):
        """5차 MD: '4사이즈의 사람이 각각 다른 사람이고 다른 문체로' — 8문장 모두 '~습니다', 모두 '허리…'로 시작."""
        tips = {"55": ["허리는 안정적으로 맞고, 힙은 자연스러운 여유가 있습니다.", "상의는 넣어도 빼도 불편함이 없습니다."],
                "66": ["허리와 힙은 과한 끼임 없이 단정히 맞습니다.", "일상 동선에서도 모양이 흐트러지지 않습니다."],
                "66half": ["허리는 안정적으로 감기고, 힙은 적당히 맞습니다.", "앉았다 일어날 때의 당김이 과하지 않습니다."],
                "77": ["허리는 알맞게 맞고, 힙은 살짝 핏되게 따라옵니다.", "움직임 여유를 원하면 상의를 밖으로 빼입는 연출이 편합니다."]}
        joined = " ".join(checks.check_size_tip_variety({"size_tips": tips}))
        self.assertIn("첫 문장", joined)
        self.assertIn("끝맺음", joined)
        good = {"55": ["허리가 넉넉하게 남아 셔츠를 넣어 입기 좋아요.", "기장은 종아리 아래까지 내려와요."],
                "66": ["힙과 허벅지에 끼임 없이 편안히 맞습니다.", "앉았다 일어날 때도 당김이 적습니다."],
                "66half": ["아랫배가 신경 쓰여도 허릿단이 조이지 않네요.", "상의는 살짝 빼서 입으면 더 편해요."],
                "77": ["키에 비해 기장이 길게 떨어지는 편이에요.", "정사이즈로 고르면 힙이 몸선을 따라 맞습니다."]}
        self.assertEqual(checks.check_size_tip_variety({"size_tips": good}), [])

    def test_size_tip_detail_lines_flagged(self):
        """4차 MD: '롱 기장이라 뒤 트임이 발걸음을 도와줘요' 같은 상품 디테일 설명은 사이즈 팁이 아니다."""
        raw = json.loads(json.dumps(COPY_RAW))
        raw["size_tips"]["77"] = ["여밈을 닫았을 때 들뜸 없이 정돈된 허리선이 만들어져요.", "롱 기장이라 움직일 때마다 뒤 트임이 발걸음을 도와줘요."]
        issues = checks.check_size_tip_variety(normalize_copy(raw))
        self.assertEqual(sum("상품 디테일" in x for x in issues), 2)

    def test_recommend_tail_repaired(self):
        from core.templates import normalize_recommend_line
        self.assertEqual(normalize_recommend_line("차분한 광택의 고급스런 질감을 원하는 분 벨벳"), "차분한 광택의 고급스런 질감을 원하는 분")
        self.assertEqual(normalize_recommend_line("출근과 모임을 하나로 잇고 싶은 분 오피스룩 스커트"), "출근과 모임을 하나로 잇고 싶은 분")
        self.assertEqual(normalize_recommend_line("보온을 챙기고 싶은"), "보온을 챙기고 싶은 분")

    def test_generate_full_adds_point_and_fix_keeps_it(self):
        point = {"headline": ["a", "b"], "fabric_cut": ["c", "울 텐셀 원단", "e"], "detail_cut": ["d"], "appeal": ["e"]}
        client = FakeClient(json.loads(json.dumps(COPY_RAW)), point)
        copy = ai.generate_full(client, "gpt-5", SPEC, "")
        self.assertEqual(copy["point_comment"]["headline"], ["a", "b"])
        body_call = next(c for c in client.calls if c["response_format"]["json_schema"]["name"] == "detail_page_copy")
        self.assertNotIn("point_comment", body_call["messages"][1]["content"])  # 본문 원고 지시문은 그대로
        point_call = next(c for c in client.calls if c["response_format"]["json_schema"]["name"] == "point_comment")
        self.assertIn(COPY_RAW["material_desc_lines"][0], point_call["messages"][1]["content"])  # 상단 소재설명 반영
        fixed = ai.fix_issues(FakeClient(json.loads(json.dumps(COPY_RAW))), "gpt-5", SPEC, copy, ["x"])
        self.assertEqual(fixed["point_comment"]["headline"], ["a", "b"])
        rewritten = ai.rewrite_part(FakeClient({"value": ["새 문단"]}), "gpt-5", SPEC, copy, "md_sections.choice", "")
        self.assertEqual(rewritten["point_comment"]["headline"], ["a", "b"])


class VelvetTest2Tests(unittest.TestCase):
    """2026-12-02 벨벳 스커트 2차 테스트 빨간 글씨."""

    def test_faq_answer_lines_break_with_indent(self):
        raw = json.loads(json.dumps(COPY_RAW))
        raw["faqs"][0]["a"] = "아니요, 그레이 컬러와 세로 골 조직감이라 톤이 차분하게 떨어져요. 광택보다 결이 잔잔하게 보여 일상 착장에도 부담이 적습니다."
        out = render_output(SPEC, normalize_copy(raw))
        # 5차: 문장마다 한 줄, 문장 안에서는 자르지 않는다('A는 2줄이면 된다')
        self.assertIn("A. 아니요, 그레이 컬러와 세로 골 조직감이라 톤이 차분하게 떨어져요.<br>\n광택보다 결이 잔잔하게 보여 일상 착장에도 부담이 적습니다.<br>", out)
        self.assertNotIn("&nbsp;", out)  # MD 4차: 들여쓰기 소스 없이 <br>만

    def test_hwp_wraps_long_html_lines_without_changing_html(self):
        from core.exporter import HWP_LINE_WIDTH, _display_width, wrap_for_hwp
        line = "	" * 8 + "<p>S 허리둘레 70 / 힙둘레 90 / 총길이 87<br>M 허리둘레 74 / 힙둘레 94 / 총길이 87.5<br>L 허리둘레 78 / 힙둘레 98 / 총길이 88 (단위: cm)</p>"
        parts = wrap_for_hwp(line)
        self.assertEqual(len(parts), 3)
        self.assertTrue(all(_display_width(p) <= HWP_LINE_WIDTH for p in parts))
        self.assertEqual(" ".join(p.strip() for p in parts).replace("<br> ", "<br>"), line.strip())
        link = '<link href="http://netdna.bootstrapcdn.com/font-awesome/4.3.0/css/font-awesome.min.css" rel="stylesheet" type="text/css">'
        self.assertTrue(wrap_for_hwp(link)[0].startswith('<link href="http'))  # '<link'만 덩그러니 남기지 않는다

    def test_odd_words_and_dangling_headline(self):
        raw = json.loads(json.dumps(COPY_RAW))
        raw["md_sections"]["fabric"] = ["결 방향에 따라 은은한 표정이 살아나요."]
        self.assertTrue(checks.check_odd_words(normalize_copy(raw)))
        point = {"point_comment": {"headline": ["세로 골이 살아난 그레이 H라인", "무릎 아래로 단정하게 떨어지는"],
                                   "fabric_cut": ["면·레이온·폴리 혼방의 차분한 표정"], "detail_cut": [], "appeal": []}}
        joined = " ".join(checks.check_point_comment(point))
        self.assertIn("순서가 뒤바뀐", joined)
        self.assertIn("표정", joined)

    def test_point_comment_retries_once_when_flagged(self):
        bad = {"headline": ["세로 골이 살아난 그레이 H라인", "무릎 아래로 단정하게 떨어지는"], "fabric_cut": ["a"], "detail_cut": ["b"], "appeal": ["c"]}
        good = {"headline": ["벨벳은 부담스럽다는 분께", "차분하게 입는 벨벳 롱스커트예요"], "fabric_cut": ["a"], "detail_cut": ["b"], "appeal": ["c"]}
        client = FakeClient(bad, good)
        point = ai.generate_point_comment(client, "gpt-5", SPEC)
        self.assertEqual(point["headline"], good["headline"])
        self.assertIn("지난번 결과의 문제", client.calls[1]["messages"][1]["content"])


class VelvetTest3Tests(unittest.TestCase):
    """2026-12-02 벨벳 스커트 3차 테스트 빨간 글씨."""

    def test_wrap_does_not_split_quotes_subjects_or_clauses(self):
        from core.templates import natural_wrap
        lines = natural_wrap("벨벳 스커트를 고를 때 가장 걱정되는 ‘과해 보임’을 줄였어요.")
        self.assertTrue(any("‘과해 보임’" in l for l in lines))
        self.assertEqual(natural_wrap("앞 사선 포켓과 뒤 패치 포켓이 있어 가벼운 수납이 가능합니다.")[0], "앞 사선 포켓과 뒤 패치 포켓이 있어")
        lines = natural_wrap("총장이 87~88cm로 롱 스커트를 찾을 때 길이가 짧지 않아요.")
        self.assertTrue(any("롱 스커트를 찾을 때" in l for l in lines))

    def test_hwp_keeps_md_headings_on_one_line(self):
        from core.exporter import wrap_for_hwp
        heading = '<strong style="font-weight:700 !important;">[이 상품을 초이스한 이유입니다.]</strong><br>'
        self.assertEqual(wrap_for_hwp(heading), [heading])
        self.assertGreater(len(wrap_for_hwp('<link href="http://netdna.bootstrapcdn.com/font-awesome/4.3.0/css/font-awesome.min.css" rel="stylesheet" type="text/css">')), 1)

    def test_ambiguous_hand_phrase_flagged(self):
        point = {"point_comment": {"headline": [], "fabric_cut": [], "detail_cut": [], "appeal": ["앞뒤 포켓이 있어 손이 가는 디테일."]}}
        self.assertTrue(checks.check_point_comment(point))
        raw = json.loads(json.dumps(COPY_RAW))
        raw["md_sections"]["choice"] = ["출근부터 모임까지 손이 자주 갈 구성입니다."]
        self.assertFalse(checks.check_odd_words(normalize_copy(raw)))  # '자주 입게 된다'는 뜻은 괜찮다


class VelvetTest4Tests(unittest.TestCase):
    """2026-12-02 벨벳 스커트 4차 테스트 빨간 글씨."""

    def test_unfinished_sentences_flagged(self):
        raw = json.loads(json.dumps(COPY_RAW))
        raw["md_sections"]["occasion"] = ["셔츠와 로퍼를 매치해 출근 룩으로 깔끔하게.",
                                          "자켓과 조합해 저녁 모임이나 발표 자리처럼 단정함이 필요한 날.",
                                          "니트와 앵클 부츠를 더하면 주말 외출에 잘 어울려요."]
        issues = checks.check_unfinished_sentences(normalize_copy(raw))
        self.assertEqual(len(issues), 2)
        self.assertTrue(any("필요한 날" in i for i in issues))
        self.assertEqual(checks.check_unfinished_sentences(normalize_copy(COPY_RAW)), [])  # 추천 '~분', FAQ 질문은 제외


class DocReaderTests(unittest.TestCase):
    def test_docx_with_table(self):
        from docx import Document

        doc = Document()
        doc.add_paragraph("상품명: 보송 니트")
        table = doc.add_table(rows=2, cols=3)
        for c, v in enumerate(["사이즈", "어깨단면", "가슴둘레"]):
            table.cell(0, c).text = v
        for c, v in enumerate(["F", "40", "112"]):
            table.cell(1, c).text = v
        bio = io.BytesIO()
        doc.save(bio)
        text = read_document("spec.docx", bio.getvalue())
        self.assertIn("상품명: 보송 니트", text)
        self.assertIn("F | 40 | 112", text)

    def test_hwpx(self):
        ns = 'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph"'
        xml = (f'<hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" {ns}>'
               '<hp:p><hp:run><hp:t>상품명 보송 니트</hp:t></hp:run></hp:p>'
               '<hp:p><hp:run><hp:tbl><hp:tr><hp:tc><hp:subList><hp:p><hp:run><hp:t>어깨</hp:t></hp:run></hp:p></hp:subList></hp:tc>'
               '<hp:tc><hp:subList><hp:p><hp:run><hp:t>40</hp:t></hp:run></hp:p></hp:subList></hp:tc></hp:tr></hp:tbl></hp:run></hp:p>'
               '</hs:sec>')
        bio = io.BytesIO()
        with zipfile.ZipFile(bio, "w") as zf:
            zf.writestr("mimetype", "application/hwp+zip")
            zf.writestr("Contents/section0.xml", xml)
        text = read_document("spec.hwpx", bio.getvalue())
        self.assertIn("상품명 보송 니트", text)
        self.assertIn("어깨 | 40", text)

    def test_hwp_record_parser(self):
        def record(tag, payload):
            return struct.pack("<I", tag | (len(payload) << 20)) + payload

        text = "소재 울6".encode("utf-16-le") + struct.pack("<H", 9) + b"\x00" * 14 + "텐셀45".encode("utf-16-le") + struct.pack("<H", 13)
        stream = record(66, b"\x00" * 22) + record(67, text) + record(67, "총장 66".encode("utf-16-le"))
        self.assertEqual(_hwp_records_text(stream), "소재 울6\t텐셀45\n총장 66")

    def test_hwp_extension_with_docx_content(self):
        """예전 빌더가 내려준 .hwp(실제 Word 데이터)도 읽을 수 있어야 한다."""
        data = result_to_hwp_bytes("상품명 : 테스트")
        self.assertIn("상품명 : 테스트", read_document("old_output.hwp", data))

    def test_txt_cp949(self):
        self.assertEqual(read_document("a.txt", "총장 66".encode("cp949")), "총장 66")

    def test_unsupported(self):
        with self.assertRaises(DocReadError):
            read_document("a.xlsx", b"x")


class CheckTests(unittest.TestCase):
    def test_clean_copy_passes(self):
        self.assertEqual(checks.review_copy(normalize_copy(COPY_RAW), SPEC), [])

    def test_unknown_measurement(self):
        raw = json.loads(json.dumps(COPY_RAW))
        raw["md_sections"]["fit"] = ["총장 70cm로 엉덩이를 덮습니다."]
        issues = checks.review_copy(normalize_copy(raw), SPEC)
        self.assertTrue(any("총장 70cm" in i for i in issues))

    def test_fake_review_and_banned_words(self):
        raw = json.loads(json.dumps(COPY_RAW))
        raw["review_lines"][0] = "입어보니 완벽한 핏이었어요."
        issues = " ".join(checks.review_copy(normalize_copy(raw), SPEC))
        self.assertIn("1인칭", issues)
        self.assertIn("완벽한", issues)

    def test_counts(self):
        raw = json.loads(json.dumps(COPY_RAW))
        raw["faqs"] = raw["faqs"][:2]
        self.assertTrue(any("FAQ" in i for i in checks.review_copy(normalize_copy(raw), SPEC)))

    def test_coordination_item_colors_are_ok(self):
        raw = json.loads(json.dumps(COPY_RAW))
        raw["md_sections"]["occasion"] = ["블랙 슬랙스와 화이트 티셔츠, 베이지 톤 팬츠, 크림·베이지 니트에 잘 어울립니다."]
        self.assertFalse(any("컬러" in i for i in checks.review_copy(normalize_copy(raw), SPEC)))

    def test_generic_recommend_line(self):
        raw = json.loads(json.dumps(COPY_RAW))
        raw["recommend_lines"][1] = "부드러운 촉감찾으시는 분"
        raw["recommend_lines"][2] = "울6 텐셀45의 니트를 찾으시는 분"
        issues = " ".join(checks.review_copy(normalize_copy(raw), SPEC))
        self.assertIn("상품 종류를 알려주는 말", issues)
        self.assertIn("스펙 숫자", issues)

    def test_recommend_md_intent(self):
        """MD 예시는 통과, '소재에 집착해 오버된' 4줄은 걸려야 한다."""
        spec = dict(SPEC, product_name="카라 퍼 레더 점퍼 자켓", category="", color="1 브라운 2 블랙",
                    material="(겉감)폴리에스터100 페이크레더 / (몸판)극세사 퍼 안감 / (소매)2온스 퀼팅 안감")
        good = ["부드러운 레더 질감을 찾으시는 분", "레더 아우터 중에서도 여성스러운 디자인을 선호하시는 분",
                "겨울 아우터 안감으로 보온을 중요하게 생각하시는 분", "다양한 코디감과 체형에 구애없는 실용적인 겨울 아우터를 원하시는 분"]
        self.assertEqual(checks.check_recommend({"recommend_lines": good}, spec), [])
        over = ["퍼 카라가 달린 레더 아우터로 레더의 선명함에 부드러운 포인트를 찾는 분",
                "몸판 퍼 안감과 소매 퀼팅 안감으로 겨울 외출용 보온을 챙기고 싶은 분",
                "앞 지퍼와 스냅 플래킷이 있는 레더 점퍼로 바람 부는 날에도 단정한 여밈을 원하는 분",
                "브라운·블랙 두 컬러 중 옷장 톤에 맞춰 고르기 쉬운 레더 자켓을 찾는 분"]
        issues = checks.check_recommend({"recommend_lines": over}, spec)
        for line in over:
            self.assertTrue(any(line in i for i in issues), line)

    def test_size_tips_md_rules(self):
        """실무자 메모의 나쁜 예: cm 나열, 사이즈 반복, 회피 문장."""
        raw = json.loads(json.dumps(COPY_RAW))
        raw["size_tips"] = {
            "55": ["가슴둘레 118cm로 여유로운 핏을 제공하여 편안하게 착용할 수 있습니다.", "어깨선이 살짝 내려와요."],
            "66": ["66사이즈에게 전체적으로 핏이 적당하게 루즈해요.", "니트를 받쳐 입어도 답답하지 않아요."],
            "66half": ["66반 사이즈 분들에게도 여유로운 핏을 느낄 수 있습니다.", "착용감은 체형에 따라 달라질 수 있어 실측 확인을 권합니다."],
            "77": ["품이 넉넉해 앞 여밈을 잠가도 편안해요.", "기장이 골반 위에서 끝나 하체가 길어 보여요."],
        }
        issues = checks.check_size_tips(normalize_copy(raw))
        joined = " ".join(issues)
        self.assertIn("사이즈팁 55: cm", joined)
        self.assertIn("사이즈팁 66: 사이즈 이름", joined)
        self.assertIn("사이즈팁 66반: 사이즈 이름", joined)
        self.assertIn("회피", joined)
        self.assertFalse(any("사이즈팁 77" in i for i in issues))

    def test_visual_detail_color_is_ok(self):
        """상품 컬러는 브라운/블랙이어도 사진 특징의 '아이보리 퍼 카라'는 컬러 오류가 아니다."""
        raw = json.loads(json.dumps(COPY_RAW))
        raw["md_sections"]["choice"] = ["아이보리 퍼 카라가 얼굴을 부드럽게 밝혀 줍니다."]
        spec = dict(SPEC, visual_details=["아이보리 퍼 카라"])
        self.assertFalse(any("아이보리" in i for i in checks.check_colors(normalize_copy(raw), spec)))

    def test_human_style_rules(self):
        """MD가 어색하다고 지적한 문장 유형."""
        raw = json.loads(json.dumps(COPY_RAW))
        raw["material_desc_lines"][2] = "소매는 2온스 퀼팅 안감으로 팔 움직임에 맞는 따로 된 구조이며, 건조기 사용은 금지입니다."
        raw["md_sections"]["fabric"] = ["세탁방법은 건조기 사용 금지로 표기되어 있습니다."]
        raw["md_sections"]["fit"] = ["실측은 어깨단면 40, 가슴둘레 112, 소매길이 58, 총장 66입니다."]
        raw["faqs"][0] = {"q": "관리가 까다롭나요?", "a": "건조기 사용 금지입니다."}
        joined = " ".join(checks.check_style(normalize_copy(raw)))
        for expected in ("구조의 목적", "스펙표를 읽는", "실측을 한 줄로", "세탁방법 칸", "반복됩니다"):
            self.assertIn(expected, joined)

    def test_faux_leather_and_repetition(self):
        raw = json.loads(json.dumps(COPY_RAW))
        raw["faqs"][0]["a"] = "브라운 컬러의 차분한 가죽 결이 보입니다."
        spec = dict(SPEC, material="(겉감)폴리에스터100 페이크레더", visual_details=["소매 안쪽 다이아 퀼팅 안감"])
        self.assertTrue(checks.check_material_naming(normalize_copy(raw), spec))
        raw["review_lines"] = ["퀼팅 안감 덕분에 팔이 잘 들어가요."] * 4
        raw["material_desc_lines"] = ["퀼팅 안감이라 좋아요."] * 3
        self.assertTrue(any("퀼팅" in i for i in checks.check_repetition(normalize_copy(raw), spec)))

    def test_faq_care_question_flagged_when_washing_is_short(self):
        """5차 라이브: 세탁 정보가 '건조기 사용 금지' 한 줄인데 FAQ에 건조기 질문 + '라벨 안내에 맞춰 주세요'."""
        from core.checks import check_faq_logic
        raw = json.loads(json.dumps(COPY_RAW))
        raw["faqs"][3] = {"q": "건조기 사용해도 되나요?", "a": "아니요, 건조기 사용 금지입니다. 세탁 후 관리는 제품 라벨 안내에 맞춰 주세요."}
        issues = check_faq_logic(normalize_copy(raw), dict(SPEC, washing="건조기 사용 금지"))
        self.assertTrue(any("관리 질문" in x for x in issues))
        ok = check_faq_logic(normalize_copy(json.loads(json.dumps(COPY_RAW))), dict(SPEC, washing="건조기 사용 금지"))
        self.assertFalse(any("관리 질문" in x for x in ok))

    def test_faq_season_cm_and_duplicates(self):
        """MD 지적: '겨울에도'(겨울 아우터), FAQ의 cm, 같은 근거의 질문, '포켓이 있나요?', 두 곳에 같은 문장."""
        spec = dict(SPEC, material="(겉감)폴리에스터100 페이크레더 / (몸판)극세사 퍼 안감")
        raw = json.loads(json.dumps(COPY_RAW))
        raw["faqs"] = [
            {"q": "겨울에도 따뜻하게 입을 수 있나요?", "a": "네, 퍼 안감이라 포근해요."},
            {"q": "77 사이즈도 편하게 맞을까요?", "a": "네, free에서 77까지 추천드려요. 가슴둘레 118cm와 어깨단면 45cm로 여유가 있습니다."},
            {"q": "한겨울에도 괜찮을까요?", "a": "네, 몸판 전체가 퍼 안감이에요."},
            {"q": "포켓이 있나요?", "a": "네, 덮개 포켓이 있어요."},
        ]
        raw["review_lines"][3] = "총장 56cm의 숏 자켓 기장이라 하이웨이스트 하의와 특히 균형 잡기 좋습니다."
        raw["md_sections"]["fit"] = ["총장 56cm의 숏 자켓 기장이라 하이웨이스트 팬츠와 균형 잡기 좋습니다."]
        copy = normalize_copy(raw)
        joined = " ".join(checks.auto_fix_issues(copy, spec))
        self.assertIn("'한겨울에도'", joined)
        self.assertEqual(sum("'겨울에도'" in i for i in checks.check_faq_logic(copy, spec)), 1)  # '한겨울에도'는 통과
        self.assertIn("FAQ: cm", joined)
        self.assertIn("스펙표를 읽는", joined)  # 'free에서 77까지 추천'
        self.assertIn("'있나요?' 질문", joined)
        self.assertNotIn("거의 같은 문장", joined)  # 5차: 겹침은 자동 다듬기 대신 참고 표시만
        self.assertIn("거의 같은 문장", " ".join(checks.review_copy(copy, spec)))
        self.assertIn("체크 포인트: cm", joined)

    def test_unlisted_color(self):
        raw = json.loads(json.dumps(COPY_RAW))
        raw["md_sections"]["choice"] = ["네이비 컬러가 고급스럽습니다."]
        self.assertTrue(any("네이비" in i for i in checks.review_copy(normalize_copy(raw), SPEC)))


class AiTests(unittest.TestCase):
    PRODUCT = {
        "product_name": "", "category": "자켓", "colors": ["브라운", "블랙"], "size_text": "", "material": "페이크레더",
        "material_features": [], "country": "한국", "measurements": [], "details": [], "fit": "", "appeal_points": [],
        "washing": "", "wear_notes": "", "etc": "",
    }

    def test_read_spec_to_form(self):
        client = FakeClient({
            "products": [{
                "product_name": "보송 니트", "category": "니트", "colors": ["아이보리", "블랙"], "size_text": "",
                "material": "울6 텐셀45", "material_features": ["부드러움", "구김 적음"], "country": "한국",
                "measurements": [{"size_label": "F", "items": [{"name": "어깨단면", "value": "40"}, {"name": "총장", "value": "66"}]}],
                "details": ["라운드넥"], "fit": "박스핏", "appeal_points": ["출근룩"], "washing": "", "wear_notes": "", "etc": "",
            }],
            "visual_details": ["라운드넥", "소매 끝 립 조직"], "photo_match_note": "",
        })
        result = ai.read_spec(client, "gpt-4o", "문서", ["data:image/jpeg;base64,AAA"])
        spec = result["products"][0]
        self.assertEqual(spec["color"], "1 아이보리 2 블랙")
        self.assertEqual(spec["measurements"], "F 어깨단면 40 / 총장 66")
        self.assertEqual(spec["material_desc"], "부드러움, 구김 적음")
        self.assertTrue(spec["size"] and spec["washing"])  # 빈 값은 기본 문구
        self.assertEqual(spec["visual_details"], ["라운드넥", "소매 끝 립 조직"])
        sent = client.calls[0]
        self.assertEqual(sent["response_format"]["type"], "json_schema")
        self.assertEqual(sent["messages"][1]["content"][1]["type"], "image_url")

    def test_read_spec_filename_hint_and_template_labels(self):
        product = json.loads(json.dumps(AiTests.PRODUCT))
        product["etc"] = "○ 포인트 코멘트"
        client = FakeClient({"products": [product], "visual_details": [], "photo_match_note": ""})
        spec = ai.read_spec(client, "gpt-5", "문서", [], "카라퍼점퍼자켓.hwp")["products"][0]
        self.assertEqual(spec["etc"], "")
        self.assertIn("카라퍼점퍼자켓.hwp", client.calls[0]["messages"][1]["content"])

    def test_naming_features_multi_color(self):
        features = ai.naming_features(dict(SPEC, material="(겉감)폴리에스터100 페이크레더"))
        self.assertIn("페이크레더", features)
        self.assertIn("색 이름 넣지 말 것", features)

    def test_generate_trims_and_normalizes(self):
        raw = json.loads(json.dumps(COPY_RAW))
        raw["recommend_lines"].append("다섯 번째 분")
        client = FakeClient(raw)
        copy = ai.generate_copy(client, "gpt-4o", SPEC, "")
        self.assertEqual(len(copy["recommend_lines"]), 4)
        prompt = client.calls[0]["messages"][1]["content"]
        self.assertIn("가슴둘레 112", prompt)
        self.assertIn("실착 메모", prompt)

    def test_packed_sentences_are_split(self):
        raw = json.loads(json.dumps(COPY_RAW))
        raw["size_tips"]["55"] = ["어깨가 여유 있어요. 기장은 엉덩이 윗선입니다."]
        raw["md_sections"]["choice"] = ["첫 문장입니다. 둘째 문장입니다. 셋째 문장입니다. 넷째 문장입니다."]
        raw["writer_notes"] = {"customer_worries": ["x"]}
        copy = ai.generate_copy(FakeClient(raw), "gpt-4o", SPEC, "")
        self.assertEqual(copy["size_tips"]["55"], ["어깨가 여유 있어요.", "기장은 엉덩이 윗선입니다."])
        # MD원고: 30자가 넘는 줄만 나뉘고, 내용은 그대로
        self.assertTrue(all(len(line) <= 30 for line in copy["md_sections"]["choice"]))
        self.assertEqual(" ".join(copy["md_sections"]["choice"]), "첫 문장입니다. 둘째 문장입니다. 셋째 문장입니다. 넷째 문장입니다.")

    def test_md_lines_written_by_ai_are_kept(self):
        """5차: AI가 정한 화면 줄을 프로그램이 다시 자르지 않는다('세로 / 골 무늬' 같은 깨짐 방지)."""
        raw = json.loads(json.dumps(COPY_RAW))
        lines = ["벨벳이 과해 보일까 걱정되시죠.", "이 스커트는 그레이 톤에", "세로 골 무늬가 고르게 내려와", "광택이 차분하게 느껴져요."]
        raw["md_sections"]["choice"] = lines
        copy = ai.generate_copy(FakeClient(raw), "gpt-5", SPEC, "")
        self.assertEqual(copy["md_sections"]["choice"], lines)
        out = render_output(SPEC, copy)
        self.assertIn("이 스커트는 그레이 톤에<br>\n세로 골 무늬가 고르게 내려와<br>", out)
        self.assertNotIn("writer_notes", copy)

    def test_generate_reviewed_fixes_once(self):
        bad = json.loads(json.dumps(COPY_RAW))
        bad["md_sections"]["fabric"] = ["세탁방법은 드라이클리닝으로 표기되어 있습니다."]
        client = FakeClient(bad, json.loads(json.dumps(COPY_RAW)))
        copy = ai.generate_reviewed(client, "gpt-5", SPEC, "")
        self.assertEqual(len(client.calls), 2)
        self.assertEqual(copy["md_sections"]["fabric"], ["원단 문단입니다."])
        clean_client = FakeClient(json.loads(json.dumps(COPY_RAW)))
        ai.generate_reviewed(clean_client, "gpt-5", SPEC, "")
        self.assertEqual(len(clean_client.calls), 1)  # 문제없으면 다듬기 호출 없음

    def test_rewrite_part(self):
        copy = normalize_copy(COPY_RAW)
        client = FakeClient({"value": ["새 선택 이유 문단입니다."]})
        new = ai.rewrite_part(client, "gpt-4o", SPEC, copy, "md_sections.choice", "더 짧게")
        self.assertEqual(new["md_sections"]["choice"], ["새 선택 이유 문단입니다."])
        self.assertEqual(new["md_sections"]["fit"], copy["md_sections"]["fit"])

    def test_gpt5_without_temperature(self):
        client = FakeClient({"names": ["보송 라운드 니트"]})
        ai.suggest_names(client, "gpt-5", "니트")
        self.assertNotIn("temperature", client.calls[0])
        self.assertEqual(client.calls[0]["reasoning_effort"], "low")
        self.assertNotIn("reasoning_effort", FakeClient({"names": []}).calls)  # gpt-4 계열에는 보내지 않음
        client4 = FakeClient({"names": ["x"]})
        ai.suggest_names(client4, "gpt-4.1", "니트")
        self.assertNotIn("reasoning_effort", client4.calls[0])


class ExportTests(unittest.TestCase):
    def test_hwp_bytes_has_blue_divider(self):
        data = result_to_hwp_bytes("위\n" + DIVIDER_MARKER + "\n아래")
        xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8")
        self.assertIn("2F6DF6", xml)
        self.assertIn("돋움", xml)

    def test_file_stem(self):
        self.assertEqual(safe_file_stem('보송 니트 (2 color)/"'), "보송_니트_(2_color)")


if __name__ == "__main__":
    unittest.main()
