"""상품 스펙 문서에서 텍스트를 꺼낸다. 지원: .hwp .hwpx .docx .pdf .txt

AI에 넘기기 전 단계라 해석은 하지 않는다. 표는 '셀 | 셀' 형태의 줄로 펼친다.
실패하면 DocReadError(한국어 원인 + 해결 방법)를 던진다.
"""
from __future__ import annotations

import io
import re
import struct
import zipfile
import zlib
from typing import List
from xml.etree import ElementTree as ET

SUPPORTED_EXTENSIONS = ("hwp", "hwpx", "docx", "pdf", "txt")


class DocReadError(Exception):
    """사용자에게 그대로 보여줄 수 있는 한국어 메시지를 가진 오류."""


def read_document(filename: str, data: bytes) -> str:
    ext = (filename.rsplit(".", 1)[-1] if "." in filename else "").lower()
    readers = {"hwp": read_hwp, "hwpx": read_hwpx, "docx": read_docx, "pdf": read_pdf, "txt": read_txt}
    if ext not in readers:
        raise DocReadError(
            f"'{filename}'은(는) 읽을 수 없는 형식입니다. "
            "한글(.hwp/.hwpx), 워드(.docx), PDF, 텍스트(.txt) 파일로 올리거나 내용을 직접 붙여 넣어 주세요."
        )
    try:
        text = readers[ext](data)
    except DocReadError:
        raise
    except Exception as exc:  # 손상 파일 등
        raise DocReadError(
            f"'{filename}' 파일을 여는 중 문제가 생겼습니다({type(exc).__name__}). "
            "파일이 손상되었거나 암호가 걸려 있을 수 있습니다. 한글에서 다른 이름으로 저장한 뒤 다시 올리거나, 내용을 복사해 붙여 넣어 주세요."
        ) from exc
    text = tidy_text(text)
    if not text.strip():
        raise DocReadError(
            f"'{filename}'에서 글자를 찾지 못했습니다. 내용이 그림(스캔)으로만 되어 있으면 읽을 수 없습니다. "
            "내용을 복사해 '직접 붙여넣기' 칸에 넣어 주세요."
        )
    return text


def tidy_text(text: str) -> str:
    lines = [re.sub(r"[ \t ]+", " ", line).strip() for line in text.replace("\r", "\n").split("\n")]
    out: List[str] = []
    for line in lines:
        if not line and (not out or not out[-1]):
            continue
        out.append(line)
    return "\n".join(out).strip()


# ─────────────────────────────────────────────
# .hwp (한글 97 이후 바이너리, OLE 복합 문서)
# ─────────────────────────────────────────────
HWPTAG_PARA_TEXT = 67  # HWPTAG_BEGIN(16) + 51
_CHAR_CONTROLS = {0, 10, 13, 24, 25, 26, 27, 28, 29, 30, 31}  # 1글자(2바이트) 제어 문자
# 그 밖의 0~31 제어 문자는 인라인/확장 제어로 8글자(16바이트)를 차지한다.


def _hwp_para_text(payload: bytes) -> str:
    chars: List[str] = []
    i, n = 0, len(payload)
    while i + 1 < n:
        code = struct.unpack_from("<H", payload, i)[0]
        if code < 32:
            if code in _CHAR_CONTROLS:
                if code in (10, 13):
                    chars.append("\n")
                i += 2
            else:
                if code == 9:
                    chars.append("\t")
                i += 16
            continue
        chars.append(chr(code))
        i += 2
    return "".join(chars)


def _hwp_records_text(stream: bytes) -> str:
    parts: List[str] = []
    i, n = 0, len(stream)
    while i + 4 <= n:
        header = struct.unpack_from("<I", stream, i)[0]
        i += 4
        tag = header & 0x3FF
        size = (header >> 20) & 0xFFF
        if size == 0xFFF:
            if i + 4 > n:
                break
            size = struct.unpack_from("<I", stream, i)[0]
            i += 4
        payload = stream[i:i + size]
        i += size
        if tag == HWPTAG_PARA_TEXT:
            parts.append(_hwp_para_text(payload).rstrip("\n"))
    return "\n".join(parts)


def read_hwp(data: bytes) -> str:
    import olefile

    if not olefile.isOleFile(io.BytesIO(data)):
        # 확장자만 .hwp인 Word/hwpx 파일도 받아 준다(기존 빌더 다운로드 파일 등).
        if data[:2] == b"PK":
            names = zipfile.ZipFile(io.BytesIO(data)).namelist()
            if any(name.startswith("Contents/") for name in names):
                return read_hwpx(data)
            if "word/document.xml" in names:
                return read_docx(data)
        raise DocReadError("한글(.hwp) 파일 형식이 아닙니다. 한글에서 열어 다시 저장한 뒤 올려 주세요.")

    ole = olefile.OleFileIO(io.BytesIO(data))
    try:
        header = ole.openstream("FileHeader").read()
        flags = struct.unpack_from("<I", header, 36)[0]
        compressed = bool(flags & 0x01)
        if flags & 0x02:
            raise DocReadError("암호가 걸린 한글 파일입니다. 한글에서 암호를 해제하고 저장한 뒤 다시 올려 주세요.")
        sections = sorted(
            (entry for entry in ole.listdir() if len(entry) == 2 and entry[0] == "BodyText"),
            key=lambda e: int(re.sub(r"\D", "", e[1]) or 0),
        )
        texts = []
        for entry in sections:
            raw = ole.openstream(entry).read()
            if compressed:
                raw = zlib.decompress(raw, -15)
            texts.append(_hwp_records_text(raw))
        text = "\n".join(texts)
        if not text.strip() and ole.exists("PrvText"):
            # 배포용 문서 등 본문을 못 읽을 때는 미리보기 텍스트라도 사용한다.
            text = ole.openstream("PrvText").read().decode("utf-16-le", errors="ignore")
        return text
    finally:
        ole.close()


# ─────────────────────────────────────────────
# .hwpx (한글 OWPML, zip + XML)
# ─────────────────────────────────────────────
def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _owpml_text(elem) -> str:
    """문단은 줄로, 표는 '셀 | 셀' 줄로 펼친다."""
    name = _local(elem.tag)
    if name == "t":
        return "".join(elem.itertext())
    if name == "tbl":
        rows = []
        for tr in (c for c in elem.iter() if _local(c.tag) == "tr"):
            cells = []
            for tc in (c for c in tr if _local(c.tag) == "tc"):
                cells.append(" ".join(_owpml_text(child) for child in tc).strip().replace("\n", " "))
            rows.append(" | ".join(cells))
        return "\n" + "\n".join(rows) + "\n"
    inner = "".join(_owpml_text(child) for child in elem)
    if name == "p":
        return inner + "\n"
    if name in ("lineBreak",):
        return "\n"
    if name == "tab":
        return "\t"
    return inner


def read_hwpx(data: bytes) -> str:
    zf = zipfile.ZipFile(io.BytesIO(data))
    sections = sorted(
        (n for n in zf.namelist() if re.match(r"Contents/section\d+\.xml$", n)),
        key=lambda n: int(re.sub(r"\D", "", n.rsplit("/", 1)[-1]) or 0),
    )
    if not sections:
        raise DocReadError("한글(.hwpx) 본문을 찾지 못했습니다. 한글에서 다시 저장한 뒤 올려 주세요.")
    return "\n".join(_owpml_text(ET.fromstring(zf.read(name))) for name in sections)


# ─────────────────────────────────────────────
# .docx
# ─────────────────────────────────────────────
def read_docx(data: bytes) -> str:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(io.BytesIO(data))
    lines: List[str] = []
    for child in doc.element.body.iterchildren():
        name = _local(child.tag)
        if name == "p":
            lines.append(Paragraph(child, doc).text)
        elif name == "tbl":
            for row in Table(child, doc).rows:
                cells = []
                for cell in row.cells:
                    text = cell.text.strip().replace("\n", " ")
                    if not cells or cells[-1] != text:  # 병합 셀 중복 제거
                        cells.append(text)
                lines.append(" | ".join(cells))
    return "\n".join(lines)


# ─────────────────────────────────────────────
# .pdf / .txt
# ─────────────────────────────────────────────
def read_pdf(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        raise DocReadError("암호가 걸린 PDF입니다. 암호를 해제한 파일을 올리거나 내용을 붙여 넣어 주세요.")
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def read_txt(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp949", "utf-16"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")
