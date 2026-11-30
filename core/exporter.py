"""다운로드 파일 생성.

HWP 다운로드는 기존 페이지빌더와 같은 방식이다: Word 문서 데이터를 만들어 .hwp 이름으로 내려준다.
MD가 한글에서 이 방식으로 문제없이 사용해 왔으므로 그대로 유지한다(.hwpx는 사용 환경에서 열리지 않음).
돋움 10pt, 줄간격 150%, FAQ 위 파란 구분선도 기존과 같다.
"""
from __future__ import annotations

import io

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

from core.templates import DIVIDER_MARKER


def _set_font(run) -> None:
    run.font.name = "Dotum"
    run._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "돋움")
    run.font.size = Pt(10)


def _add_blue_divider(doc) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.0
    pPr = p._p.get_or_add_pPr()
    pBdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "12")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "2F6DF6")
    pBdr.append(bottom)
    pPr.append(pBdr)
    _set_font(p.add_run(" "))


def result_to_hwp_bytes(result_text: str) -> bytes:
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Dotum"
    style.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "돋움")
    style.font.size = Pt(10)
    style.paragraph_format.space_before = Pt(0)
    style.paragraph_format.space_after = Pt(0)
    style.paragraph_format.line_spacing = 1.5

    def add_plain(text: str = "") -> None:
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.5
        _set_font(p.add_run(text))

    for line in result_text.splitlines():
        if line.strip() == DIVIDER_MARKER:
            add_plain()
            add_plain()
            _add_blue_divider(doc)
            add_plain()
            add_plain()
            continue
        add_plain(line)

    bio = io.BytesIO()
    doc.save(bio)
    return bio.getvalue()


def safe_file_stem(display_name: str) -> str:
    import re

    stem = re.sub(r'[\\/:*?"<>|]+', "", (display_name or "").strip()).replace(" ", "_")
    return stem or "page_builder"
