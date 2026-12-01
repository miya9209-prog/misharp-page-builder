"""다운로드 파일 생성.

HWP 다운로드는 기존 페이지빌더와 같은 방식이다: Word 문서 데이터를 만들어 .hwp 이름으로 내려준다.
MD가 한글에서 이 방식으로 문제없이 사용해 왔으므로 그대로 유지한다(.hwpx는 사용 환경에서 열리지 않음).
돋움 10pt, 줄간격 150%, FAQ 위 파란 구분선도 기존과 같다.
머리 부분(컬러·사이즈·소재·소재설명·제조국)은 MD가 쓰는 스펙 문서처럼 2칸 표로 만든다(2026-12-02 MD 요청).
TXT에는 표를 만들 수 없으므로 'OO : 값' 줄 그대로 둔다.
"""
from __future__ import annotations

import io

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

from core.templates import DIVIDER_MARKER

HEADER_LABELS = ("컬러", "사이즈", "소재", "소재설명", "제조국")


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


def _set_cell_borders(table) -> None:
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "8")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "000000")
        borders.append(el)
    tbl_pr.append(borders)


def _add_header_table(doc, rows) -> None:
    """스펙 문서와 같은 2칸 표: 왼쪽 항목명, 오른쪽 값."""
    from docx.shared import Cm

    table = doc.add_table(rows=len(rows), cols=2)
    _set_cell_borders(table)
    for i, (label, value) in enumerate(rows):
        for j, text in enumerate((label, value)):
            cell = table.cell(i, j)
            cell.width = Cm(2.6) if j == 0 else Cm(13.4)
            para = cell.paragraphs[0]
            para.paragraph_format.space_before = Pt(2)
            para.paragraph_format.space_after = Pt(2)
            para.paragraph_format.line_spacing = 1.3
            _set_font(para.add_run(text))


def _split_header(line: str):
    for label in HEADER_LABELS:
        prefix = label + " : "
        if line.startswith(prefix) or line.strip() == label + " :":
            return label, line[len(prefix):].strip() if line.startswith(prefix) else ""
    return None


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

    lines = result_text.splitlines()
    i = 0
    header_done = False
    while i < len(lines):
        line = lines[i]
        # 머리 부분의 '컬러 : …' ~ '제조국 : …' 연속 줄은 표 하나로 만든다(처음 한 번만).
        if not header_done and _split_header(line):
            rows = []
            while i < len(lines) and _split_header(lines[i]):
                rows.append(_split_header(lines[i]))
                i += 1
            _add_header_table(doc, rows)
            header_done = True
            continue
        i += 1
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
