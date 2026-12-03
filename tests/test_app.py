"""Streamlit 화면 흐름 점검 (가짜 AI 사용, API 키·네트워크 불필요)."""
import json
import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from streamlit.testing.v1 import AppTest  # noqa: E402

import core.llm  # noqa: E402
from tests.test_core import COPY_RAW, FakeClient  # noqa: E402

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")

EXTRACTED = {
    "products": [{
        "product_name": "보송 라운드 니트", "category": "니트", "colors": ["아이보리", "블랙"], "size_text": "",
        "material": "울6 텐셀45 레이온37 나일론12", "material_features": ["부드러운 촉감"], "country": "한국",
        "measurements": [{"size_label": "F", "items": [{"name": "어깨단면", "value": "40"}, {"name": "가슴둘레", "value": "112"},
                                                       {"name": "소매길이", "value": "58"}, {"name": "총장", "value": "66"}]}],
        "details": ["라운드넥"], "fit": "박스핏", "appeal_points": [], "washing": "", "wear_notes": "", "etc": "",
    }],
    "visual_details": ["라운드넥"], "photo_match_note": "",
}


class AppFlowTests(unittest.TestCase):
    def setUp(self):
        self._orig = core.llm.make_client
        self._time = core.llm.time

    def tearDown(self):
        core.llm.make_client = self._orig
        core.llm.time = self._time

    def test_a_starts_without_key(self):  # 이름 순서상 맨 먼저: 다른 테스트의 secrets가 남기 전에 실행
        at = AppTest.from_file(APP, default_timeout=60).run()
        self.assertFalse(at.exception)
        self.assertTrue(any("OpenAI 키" in w.value for w in at.warning))

    def test_full_flow_with_fake_ai(self):
        point = {"headline": ["가볍게 걸쳐도 단정한 니트", "울 텐셀의 은은한 광택"], "fabric_cut": ["은은한 광택이 도는 표면", "텐셀 45%에 울을 섞은 부드러운 원단", "손끝에 매끈하게 닿습니다."],
                 "detail_cut": ["깔끔한 라운드넥"], "appeal": ["출근룩에 손이 가는 니트"]}
        fake = FakeClient(EXTRACTED, json.loads(json.dumps(COPY_RAW)), point, {"value": ["다시 쓴 선택 이유입니다."]})
        core.llm.make_client = lambda key: fake

        at = AppTest.from_file(APP, default_timeout=60)
        at.secrets["OPENAI_API_KEY"] = "test-key"
        at.run()

        # ① 붙여넣기 → 자료 읽기
        at.text_area(key="doc_text_0").input("상품명 보송 라운드 니트 ...").run()
        next(b for b in at.button if "자료 읽기" in b.label).click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.text_input(key="spec_product_name").value, "보송 라운드 니트")
        self.assertIn("가슴둘레 112", at.text_area(key="spec_measurements").value)

        # ② 원고 만들기
        next(b for b in at.button if b.label == "원고 만들기").click().run()
        self.assertFalse(at.exception)
        self.assertIn("선택 이유 문단입니다.", at.text_area(key="edit_md_choice").value)
        output = at.code[0].value
        self.assertIn("상품명 : 보송 라운드 니트 (2 color)", output)
        self.assertIn("2. 헤드라인\n보송 라운드 니트 (2 color)\n※ 헤드라인 후보 2개", output)
        self.assertIn('"품이 넉넉해 셔츠를 받쳐 입기 좋아요."<br>', output)

        # ③ 직접 수정 → 출력에 바로 반영
        at.text_area(key="edit_md_fit").input("가슴둘레 112cm를 평소 니트와 비교해 보세요.").run()
        self.assertIn("가슴둘레 112cm를 평소", at.code[0].value.replace("<br>\n", " "))

        # ③ 한 부분만 AI로 다시 쓰기 (다른 부분 수정 내용은 유지)
        at.button(key="rwbtn_md_choice").click().run()
        self.assertFalse(at.exception)
        self.assertEqual(at.text_area(key="edit_md_choice").value, "다시 쓴 선택 이유입니다.")
        self.assertIn("가슴둘레 112cm를 평소", at.text_area(key="edit_md_fit").value)
        self.assertEqual(len(fake.calls), 4)  # 자료 읽기, 원고, 포인트 코멘트, 다시 쓰기
        self.assertEqual(at.text_area(key="edit_point_headline").value, "가볍게 걸쳐도 단정한 니트\n울 텐셀의 은은한 광택")

        # 새 상품 시작 → 비워짐
        next(b for b in at.button if b.label == "새 상품 시작").click().run()
        self.assertEqual(at.text_input(key="spec_product_name").value, "")
        self.assertFalse(at.code)

    def test_ai_error_shows_korean_message(self):
        import openai

        class Boom:
            def __init__(self):
                self.chat = type("C", (), {"completions": type("X", (), {"create": staticmethod(self.create)})()})()

            @staticmethod
            def create(**kwargs):
                import httpx2
                raise openai.APIConnectionError(request=httpx2.Request("POST", "https://api.openai.com/v1/chat/completions"))

        core.llm.make_client = lambda key: Boom()
        core.llm.time = SimpleNamespace(sleep=lambda s: None)  # 재시도 대기 생략 (전역 time은 건드리지 않음)
        at = AppTest.from_file(APP, default_timeout=60)
        at.secrets["OPENAI_API_KEY"] = "test-key2"
        at.run()
        at.text_area(key="doc_text_0").input("내용").run()
        next(b for b in at.button if "자료 읽기" in b.label).click().run()
        self.assertFalse(at.exception)
        self.assertTrue(any("연결하지 못했습니다" in e.value for e in at.error))


if __name__ == "__main__":
    unittest.main()
