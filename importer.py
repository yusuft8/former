"""Word (.docx) ve düz metin dosyalarından test metni çıkarır.

.docx bir zip arşivi içindeki XML'dir; ek bağımlılık gerektirmemek için
standart kütüphaneyle okunur. Word'ün otomatik numaralandırması ("1.", "A)")
paragraf metninde yer almaz, numbering.xml'deki tanımdan yeniden üretilir;
yoksa sorular numarasız, seçenekler harfsiz gelirdi.
"""

from __future__ import annotations

import io
import re
import zipfile
from xml.etree import ElementTree

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_XML_BYTES = 50 * 1024 * 1024

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
# Gerçek resimler: DrawingML resmi ve eski VML resmi (metin kutuları sayılmaz).
_IMAGE_TAGS = {
    "{http://schemas.openxmlformats.org/drawingml/2006/picture}pic",
    "{urn:schemas-microsoft-com:vml}imagedata",
}


class FileImportError(ValueError):
    """Dosya okunamadığında kullanıcıya gösterilecek mesajı taşır."""


def _roman(number: int) -> str:
    values = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
              (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
    result = ""
    for value, letters in values:
        while number >= value:
            result += letters
            number -= value
    return result


def _letter(number: int) -> str:
    # Word: a..z, sonra aa..zz
    number = max(number, 1)
    return chr(ord("A") + (number - 1) % 26) * ((number - 1) // 26 + 1)


def _format_number(number: int, fmt: str) -> str:
    if fmt == "upperLetter":
        return _letter(number)
    if fmt == "lowerLetter":
        return _letter(number).lower()
    if fmt == "upperRoman":
        return _roman(number)
    if fmt == "lowerRoman":
        return _roman(number).lower()
    if fmt in ("bullet", "none"):
        return ""
    return str(number)


def _read_xml(archive: zipfile.ZipFile, name: str):
    try:
        info = archive.getinfo(name)
    except KeyError:
        return None
    if info.file_size > MAX_XML_BYTES:
        raise FileImportError("Word dosyası çok büyük.")
    return ElementTree.fromstring(archive.read(info))


def _numbering_levels(root) -> dict[str, dict[int, dict]]:
    """numId -> ilvl -> {format, text, start}"""
    if root is None:
        return {}

    abstract: dict[str, dict[int, dict]] = {}
    for node in root.findall(_W + "abstractNum"):
        levels: dict[int, dict] = {}
        for level in node.findall(_W + "lvl"):
            ilvl = int(level.get(_W + "ilvl", "0"))
            fmt = level.find(_W + "numFmt")
            text = level.find(_W + "lvlText")
            start = level.find(_W + "start")
            levels[ilvl] = {
                "format": fmt.get(_W + "val") if fmt is not None else "decimal",
                "text": text.get(_W + "val") if text is not None else f"%{ilvl + 1}.",
                "start": int(start.get(_W + "val")) if start is not None else 1,
            }
        abstract[node.get(_W + "abstractNumId")] = levels

    numbering: dict[str, dict[int, dict]] = {}
    for node in root.findall(_W + "num"):
        ref = node.find(_W + "abstractNumId")
        if ref is None:
            continue
        levels = {ilvl: dict(level) for ilvl, level in abstract.get(ref.get(_W + "val"), {}).items()}
        for override in node.findall(_W + "lvlOverride"):
            start = override.find(_W + "startOverride")
            ilvl = int(override.get(_W + "ilvl", "0"))
            if start is not None and ilvl in levels:
                levels[ilvl]["start"] = int(start.get(_W + "val"))
        numbering[node.get(_W + "numId")] = levels
    return numbering


def _paragraph_text(paragraph) -> str:
    parts: list[str] = []

    def walk(node) -> None:
        for child in node:
            tag = child.tag
            if tag == _W + "p":
                continue  # metin kutusu içindeki paragraf ayrıca işlenir
            if tag in (_W + "t", _M + "t"):
                parts.append(child.text or "")
            elif tag == _W + "tab":
                parts.append(" ")
            elif tag in (_W + "br", _W + "cr"):
                parts.append("\n")
            elif tag in (_W + "del", _W + "moveFrom"):
                continue  # izlenen değişikliklerde silinmiş metin
            else:
                walk(child)

    walk(paragraph)
    return "".join(parts)


def docx_to_text(data: bytes) -> tuple[str, list[str]]:
    """(metin, uyarılar) döndürür."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise FileImportError("Dosya geçerli bir Word (.docx) belgesi değil.") from exc

    with archive:
        try:
            document = _read_xml(archive, "word/document.xml")
            numbering = _numbering_levels(_read_xml(archive, "word/numbering.xml"))
        except ElementTree.ParseError as exc:
            raise FileImportError("Word belgesi bozuk ya da okunamıyor.") from exc

    if document is None:
        raise FileImportError("Dosya geçerli bir Word (.docx) belgesi değil.")

    body = document.find(_W + "body")
    if body is None:
        return "", []

    counters: dict[str, dict[int, int]] = {}
    lines: list[str] = []
    images = sum(1 for node in body.iter() if node.tag in _IMAGE_TAGS)

    for paragraph in body.iter(_W + "p"):
        text = _paragraph_text(paragraph).strip()
        prefix = ""

        num_pr = paragraph.find(f"{_W}pPr/{_W}numPr")
        if num_pr is not None:
            num_id_node = num_pr.find(_W + "numId")
            ilvl_node = num_pr.find(_W + "ilvl")
            num_id = num_id_node.get(_W + "val") if num_id_node is not None else None
            ilvl = int(ilvl_node.get(_W + "val")) if ilvl_node is not None else 0
            levels = numbering.get(num_id or "")
            if levels and ilvl in levels and text:
                state = counters.setdefault(num_id, {})
                state[ilvl] = state.get(ilvl, levels[ilvl]["start"] - 1) + 1
                for deeper in [level for level in state if level > ilvl]:
                    del state[deeper]  # alt seviyeler her yeni üst maddede baştan başlar

                def replace(match: re.Match) -> str:
                    level = int(match.group(1)) - 1
                    info = levels.get(level, {"format": "decimal", "start": 1})
                    value = state.get(level, info["start"])
                    return _format_number(value, info["format"])

                prefix = re.sub(r"%(\d)", replace, levels[ilvl]["text"]).strip()
                if levels[ilvl]["format"] in ("bullet", "none"):
                    prefix = ""

        if text:
            lines.append(f"{prefix} {text}".strip() if prefix else text)
        else:
            lines.append("")

    warnings = []
    if images:
        warnings.append(
            f"Belgedeki {images} görsel aktarılmadı; Google Form'a görseli elle eklemen gerekir."
        )
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip() + "\n"
    return text, warnings


def decode_text(data: bytes) -> str:
    """Düz metni UTF-8 ya da Türkçe Windows kodlamasıyla (cp1254) çözer."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1254", errors="replace")


def file_to_text(filename: str, data: bytes) -> tuple[str, list[str]]:
    if len(data) > MAX_FILE_BYTES:
        raise FileImportError("Dosya çok büyük (en fazla 10 MB).")

    name = (filename or "").lower()
    if name.endswith(".docx"):
        return docx_to_text(data)
    if name.endswith((".txt", ".md", ".text")):
        return decode_text(data), []
    if name.endswith(".doc"):
        raise FileImportError(
            "Eski Word biçimi (.doc) desteklenmiyor. Belgeyi Word'de 'Farklı kaydet → .docx' ile kaydet."
        )
    raise FileImportError("Yalnızca .docx ve .txt dosyaları içe aktarılabilir.")
