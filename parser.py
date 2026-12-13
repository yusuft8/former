"""Düz metin testlerini yapılandırılmış sorulara çeviren ayrıştırıcı.

Beklenen format (esnek):

    Başlık: 6. Sınıf Matematik Testi
    Açıklama: 1. dönem tekrar testi

    1. 12 x 8 işleminin sonucu kaçtır?
    A) 86
    B) 96
    C) 104
    D) 108
    Cevap: B
    Puan: 10
    Açıklama: 12 x 8 = 96

Sorular numarasız da verilebilir; bu durumda aralarında boş satır olmalıdır.
Birden fazla doğru cevap için: ``Cevap: A, C``
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Iterable

MAX_QUESTIONS = 200
DEFAULT_POINTS = 10.0

_QUESTION_RE = re.compile(r"^\s*(?:soru\s*)?(\d{1,3})\s*(?:[.):]|-\s)\s*(.*)$", re.IGNORECASE)
_OPTION_RE = re.compile(r"^\s*[(\[]?([A-Za-z])\s*(?:[)\].:]\s*|[-–]\s+)(.+)$")
_ANSWER_RE = re.compile(r"^\s*(?:doğru\s*)?(?:cevap|yanıt|cevab)\s*[:\-]\s*(.+)$", re.IGNORECASE)
_POINTS_RE = re.compile(r"^\s*(?:puan|puanı|puan\s*değeri)\s*[:\-]\s*(\d+(?:[.,]\d+)?)\s*$", re.IGNORECASE)
_EXPLANATION_RE = re.compile(r"^\s*(?:açıklama|çözüm|geri\s*bildirim)\s*[:\-]\s*(.*)$", re.IGNORECASE)
_TITLE_RE = re.compile(r"^\s*(?:başlık|test|sınav|konu)\s*[:\-]\s*(.+)$", re.IGNORECASE)
_BLANK_RE = re.compile(r"\s+")
_INLINE_FIELD_SPLIT_RE = re.compile(
    r"\s+(?=(?:doğru\s*)?(?:cevap|yanıt|cevab)\s*[:\-]"
    r"|(?:puan|puanı|puan\s*değeri)\s*[:\-]"
    r"|(?:açıklama|çözüm|geri\s*bildirim)\s*[:\-])",
    re.IGNORECASE,
)
_INLINE_OPTION_RE = re.compile(r"(?:^|\s)([A-Ha-h])\s*[)\].:]\s*")
_ESCAPED_PUNCT_RE = re.compile(r"\\([.)\-:])")
_FIELD_BOUNDARY_RE = re.compile(
    r"\s+(?=(?:başlık|açıklama|cevap|yanıt|puan|çözüm)\s*[:\-])",
    re.IGNORECASE,
)
_QUESTION_BOUNDARY_RE = re.compile(r"\s+(?=\d{1,3}\s*[.)]\s+)")
_OPTION_BOUNDARY_RE = re.compile(r"\s+(?=[A-Ha-h]\s*[)\].:]\s+)")
_ANSWER_MARKER_RE = re.compile(r"(?:doğru\s*)?(?:cevap|yanıt|cevab)\s*[:\-]", re.IGNORECASE)
# Cevap satırı regex'leri mobil sürümdeki JavaScript karşılığıyla (mobil/parser.js)
# birebir aynı davranmalı. Bu yüzden IGNORECASE yerine harfler açıkça yazılıyor:
# Python ve JavaScript, I/ı/İ gibi harflerde büyük-küçük eşleştirmeyi farklı yapıyor.
_SEP_WORDS = r"(?:[vV][eE](?:[yY][aA])?|[iİI][lL][eE]|[aA][nN][dD]|[oO][rR])"
# Şık harfi: '(B)', '[B]' ya da ardından harf gelmeyen 'B' / 'B)' / 'B.'; isteğe bağlı 'şıkkı'.
# Türkçe harfler de harf sayılır; böylece 'ağaç' içindeki 'a' şık olarak okunmaz.
_ANSWER_KEY_RE = re.compile(
    r"(?:[(\[]([A-Za-z])[)\]]|([A-Za-z])(?![^\W\d_])([).\]]?))(?:\s+[şŞ][ıI][kK]\w*)?"
)
_ANSWER_SEP_RE = re.compile(r"\s*[,;/&+|]\s*|\s+" + _SEP_WORDS + r"\s+")
_ANSWER_LOOSE_SEP_RE = re.compile(r"\s*[-–]\s*|\s+")
# 'A) Bir, C) Üç': seçenek metnini atlayıp virgülden sonraki şık etiketine geçer.
_ANSWER_LABEL_SEP_RE = re.compile(
    r"(?:[^,;]*?(?:[,;]|\s" + _SEP_WORDS + r"\s)\s*|\s+)(?=[(\[]?[A-Za-z][)\].](?:\s|$))"
)
_TRUE_WORDS = {"dogru", "true"}
_FALSE_WORDS = {"yanlis", "false"}


class ParseError(ValueError):
    """Ayrıştırma sırasında bulunan hataları taşır."""

    def __init__(self, errors: Iterable[str]):
        self.errors = list(errors)
        super().__init__(" ".join(self.errors))


@dataclass
class Option:
    key: str
    text: str

    def to_dict(self) -> dict:
        return {"key": self.key, "text": self.text}


@dataclass
class Question:
    """Bir soru.

    kind == "choice": correct, doğru şıkların harfleridir ('A', 'C').
    kind == "text" (kısa cevap): options boştur; correct, kabul edilen cevap metinleridir.
    """

    text: str
    options: list[Option]
    correct: list[str]
    points: float = DEFAULT_POINTS
    explanation: str = ""
    required: bool = True
    line: int = 0
    kind: str = "choice"

    @property
    def multi(self) -> bool:
        return self.kind == "choice" and len(self.correct) > 1

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "kind": self.kind,
            "options": [option.to_dict() for option in self.options],
            "correct": list(self.correct),
            "points": self.points,
            "explanation": self.explanation,
            "required": self.required,
            "multi": self.multi,
            "line": self.line,
        }


@dataclass
class ParsedTest:
    title: str
    description: str
    questions: list[Question]
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "description": self.description,
            "questions": [question.to_dict() for question in self.questions],
            "warnings": list(self.warnings),
        }


@dataclass
class _RawQuestion:
    number: int
    line: int
    text_lines: list[str] = field(default_factory=list)
    options: list[Option] = field(default_factory=list)
    answer_text: str = ""
    answer_line: int = 0
    points: float | None = None
    explanation: str = ""
    required: bool = True
    seen_answer: bool = False


def _clean_line(raw: str) -> str:
    line = raw.replace("\ufeff", "").replace("\u00a0", " ").replace("\u200b", "")
    line = line.replace("**", "").replace("__", "").replace("`", "")
    line = _ESCAPED_PUNCT_RE.sub(r"\1", line)
    line = re.sub(r"[ \t]+", " ", line).strip()
    line = re.sub(r"\s+([,.;:!?])", r"\1", line)
    line = re.sub(r"^(?:[>•\-–]\s*)+", "", line)
    return line.strip()


def _scan_answer_keys(value: str) -> tuple[list[str], bool]:
    """'B', 'b)', '(C)', 'A, C', 'A ve C' gibi değerlerden şık harflerini çıkarır.

    Yalnızca satır başındaki şık listesi okunur. Arkasından gelen metindeki
    tek harfler ('B, çünkü ağaç', 'D (a = 3)', 'B) A vitamini') şık sayılmaz.
    İkinci değer, satırın tamamının şık listesinden oluşup oluşmadığıdır.
    """
    value = re.sub(r"^(?:şıkkı|seçenek|option)\s*[:\-]?\s*", "", value.strip(), flags=re.IGNORECASE)
    keys: list[str] = []
    pos = end = 0
    while match := _ANSWER_KEY_RE.match(value, pos):
        key = (match.group(1) or match.group(2)).upper()
        if key not in keys:
            keys.append(key)
        pos = end = match.end()
        separator = _ANSWER_SEP_RE.match(value, pos)
        if separator is None and match.group(2) and not match.group(3):
            # 'A C' / 'A-C': yalın harfler boşluk ya da tireyle de ayrılabilir.
            separator = _ANSWER_LOOSE_SEP_RE.match(value, pos)
        elif separator is None:
            # 'B) metin' seçenek metnidir; yalnızca arkasında yeni bir etiket varsa devam et.
            separator = _ANSWER_LABEL_SEP_RE.match(value, pos)
        if separator is None:
            break
        pos = separator.end()
    return keys, bool(keys) and end == len(value)


def _answer_keys(value: str) -> list[str]:
    return _scan_answer_keys(value)[0]


def _true_false(answer: str) -> bool | None:
    """'Doğru' / 'Yanlış' cevabını True / False'a çevirir; başka bir şeyse None."""
    word = answer.strip().rstrip(".!").casefold()
    for source, target in (("i̇", "i"), ("ı", "i"), ("ğ", "g"), ("ş", "s")):
        word = word.replace(source, target)
    if word in _TRUE_WORDS:
        return True
    if word in _FALSE_WORDS:
        return False
    return None


def _points_problem(points: float) -> str:
    """Puan Google Forms'a uygun değilse sorunu anlatan metni, uygunsa '' döndürür."""
    if not math.isfinite(points):
        return "puan geçerli bir sayı olmalı."
    if points <= 0:
        return "puan 0'dan büyük olmalı."
    if abs(points - round(points)) > 1e-9:
        return "puan tam sayı olmalı (Google Forms ondalık puan desteklemez)."
    return ""


def _looks_like_question_block(lines: list[str], start_index: int) -> bool:
    """Numaralı satırın gerçekten bir soru bloğu olup olmadığını anlar.

    "6. Sınıf Fen Testi" gibi başlıklar da numarayla başlayabildiği için,
    ilk sorudan önce seçenek satırı görülmesini şart koşuyoruz.
    """
    for raw in lines[start_index + 1 : start_index + 41]:
        line = _clean_line(raw)
        if not line:
            continue
        if _QUESTION_RE.match(line):
            return False
        if _ANSWER_RE.match(line) or _OPTION_RE.match(line):
            return True
    return False


def _explode_blob_lines(text: str) -> str:
    """Tek satıra sıkışmış, birden çok soru içeren metni satırlara böler.

    NotebookLM gibi araçlar bazen tüm testi tek paragraf hâlinde veriyor.
    En az iki 'Cevap:' içeren uzun satırları alan, soru ve seçenek
    sınırlarından bölerek normal ayrıştırıcının anlayacağı hâle getiririz.
    """
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    exploded: list[str] = []

    for raw in lines:
        line = raw.strip()
        if len(line) < 120 or len(_ANSWER_MARKER_RE.findall(line)) < 2:
            exploded.append(raw)
            continue

        line = _ESCAPED_PUNCT_RE.sub(r"\1", line)
        line = _FIELD_BOUNDARY_RE.sub("\n", line)
        line = _QUESTION_BOUNDARY_RE.sub("\n", line)
        line = _OPTION_BOUNDARY_RE.sub("\n", line)
        exploded.extend(part for part in line.split("\n") if part.strip())

    return "\n".join(exploded)


def _split_inline_fields(line: str) -> list[str]:
    """Aynı satırdaki 'Cevap:', 'Puan:' ve 'Açıklama:' alanlarını ayırır."""
    return [part.strip() for part in _INLINE_FIELD_SPLIT_RE.split(line) if part.strip()]


def _split_inline_options(line: str) -> list[str] | None:
    """'A) ... B) ...' biçimindeki seçenekleri ayrı satırlara böler."""
    markers = list(_INLINE_OPTION_RE.finditer(line))
    if len(markers) < 2:
        return None

    keys = [marker.group(1).upper() for marker in markers]
    if len(set(keys)) != len(keys) or keys != sorted(keys):
        return None

    parts: list[str] = []
    prefix = line[: markers[0].start()].strip()
    if prefix:
        parts.append(prefix)

    for index, marker in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(line)
        text = line[marker.end():end].strip()
        if not text:
            return None
        parts.append(f"{keys[index]}) {text}")
    return parts


def _repair_lines(text: str) -> str:
    """Sık karşılaşılan dağınık yazımları standart satırlara çevirir."""
    repaired: list[str] = []
    for raw in _explode_blob_lines(text).split("\n"):
        line = _clean_line(raw)
        if not line:
            repaired.append("")
            continue

        for piece in _split_inline_fields(line):
            if any(
                pattern.match(piece)
                for pattern in (_TITLE_RE, _ANSWER_RE, _POINTS_RE, _EXPLANATION_RE)
            ):
                repaired.append(piece)
                continue
            split_options = _split_inline_options(piece)
            repaired.extend(split_options or [piece])
    return "\n".join(repaired)


def _auto_number_unnumbered(lines: list[str]) -> list[str]:
    """Numarasız soru bloklarını boş satırlardan ayırıp numaralandırır.

    Kullanıcılar soruları çoğu zaman "1." yazmadan, aralarında boş satır
    bırakarak yapıştırıyor. En az iki seçenek satırı içeren blokları soru
    sayıp başına sıra numarası ekleriz; böylece ayrıştırıcının geri kalanı
    aynen çalışır.
    """
    blocks: list[list[str]] = []
    block: list[str] = []
    for raw in lines:
        if _clean_line(raw):
            block.append(raw)
        elif block:
            blocks.append(block)
            block = []
    if block:
        blocks.append(block)

    numbered: list[str] = []
    counter = 0
    for block in blocks:
        cleaned = [_clean_line(raw) for raw in block]
        option_count = sum(1 for line in cleaned if _OPTION_RE.match(line))
        if option_count >= 2:
            counter += 1
            numbered.append(f"{counter}. {cleaned[0]}")
            numbered.extend(block[1:])
        else:
            numbered.extend(block)
        numbered.append("")
    return numbered


def _serialize(parsed: ParsedTest) -> str:
    """Ayrıştırılmış testi standart, yeniden ayrıştırılabilir metne çevirir."""
    blocks: list[str] = []

    header: list[str] = []
    if parsed.title and parsed.title != "Google Form Testi":
        header.append(f"Başlık: {parsed.title}")
    if parsed.description:
        header.append(f"Açıklama: {parsed.description}")
    if header:
        blocks.append("\n".join(header))

    for index, question in enumerate(parsed.questions, 1):
        lines = [f"{index}. {question.text}"]
        lines.extend(f"{option.key}) {option.text}" for option in question.options)
        separator = " | " if question.kind == "text" else ", "
        lines.append(f"Cevap: {separator.join(question.correct)}")
        lines.append(f"Puan: {int(question.points)}")
        if question.explanation:
            lines.append(f"Açıklama: {question.explanation}")
        blocks.append("\n".join(lines))

    return "\n\n".join(blocks).strip() + "\n"


def _finalize(raw: _RawQuestion, default_points: float, errors: list[str]) -> Question:
    label = f"{raw.number}. soru (satır {raw.line})"
    text = _BLANK_RE.sub(" ", " ".join(raw.text_lines)).strip()

    if not text:
        errors.append(f"{label}: soru metni bulunamadı.")

    kind = "choice"
    options = raw.options
    correct: list[str] = []
    answer = raw.answer_text.strip()
    true_false = _true_false(answer) if not options and answer else None

    if true_false is not None:
        # Seçeneksiz 'Cevap: Doğru' / 'Cevap: Yanlış' → Doğru/Yanlış sorusu.
        options = [Option("A", "Doğru"), Option("B", "Yanlış")]
        correct = ["A" if true_false else "B"]
    elif not options and answer and not _scan_answer_keys(answer)[1]:
        # Seçeneksiz ve şık harfi olmayan cevap → kısa cevap. 'Cevap: B' gibi
        # yalnızca şık harfi verilmişse seçenekler okunamamıştır; hata olarak kalır.
        kind = "text"
        correct = [part.strip() for part in answer.split("|") if part.strip()]
    elif answer:
        correct = _answer_keys(answer)
        if not correct:
            errors.append(
                f"{raw.number}. soru (satır {raw.answer_line}): cevap satırından şık harfi "
                f"okunamadı ('{answer}')."
            )
    else:
        errors.append(f"{label}: 'Cevap:' satırı yok. Doğru şık belirtilmeli.")

    if kind == "choice":
        _check_options(label, options, correct, errors)

    points = default_points if raw.points is None else raw.points
    problem = _points_problem(points)
    if problem:
        errors.append(f"{label}: {problem}")

    return Question(
        text=text,
        options=options,
        correct=correct,
        points=points,
        explanation=raw.explanation.strip(),
        required=raw.required,
        line=raw.line,
        kind=kind,
    )


def _check_options(label: str, options: list[Option], correct: list[str], errors: list[str]) -> None:
    if len(options) < 2:
        errors.append(f"{label}: en az 2 seçenek gerekiyor (bulunan: {len(options)}).")

    keys = [option.key for option in options]
    duplicate_keys = sorted({key for key in keys if keys.count(key) > 1})
    if duplicate_keys:
        errors.append(f"{label}: {', '.join(duplicate_keys)} seçeneği birden fazla kez yazılmış.")

    empty_options = [option.key for option in options if not option.text.strip()]
    if empty_options:
        errors.append(f"{label}: {', '.join(empty_options)} seçeneğinin metni boş.")

    seen_texts: dict[str, str] = {}
    for option in options:
        normalized = option.text.strip().casefold()
        if not normalized:
            continue
        if normalized in seen_texts:
            errors.append(
                f"{label}: {option.key} ve {seen_texts[normalized]} seçeneklerinin metni aynı."
            )
        else:
            seen_texts[normalized] = option.key

    unknown = [key for key in correct if key not in keys]
    if unknown:
        errors.append(
            f"{label}: cevap '{', '.join(unknown)}' olarak verilmiş ama böyle bir seçenek yok "
            f"(seçenekler: {', '.join(keys) or 'yok'})."
        )


def parse_test(text: str, default_points: float = DEFAULT_POINTS) -> ParsedTest:
    """Metni ayrıştırır. Hata varsa ParseError fırlatır."""
    if not text or not text.strip():
        raise ParseError(["Metin boş. Önce test içeriğini yapıştır."])

    default_points = float(default_points)
    if _points_problem(default_points):
        raise ParseError(["Varsayılan puan pozitif tam sayı olmalı."])

    errors: list[str] = []
    warnings: list[str] = []
    questions: list[Question] = []

    raw_questions: list[_RawQuestion] = []
    current: _RawQuestion | None = None
    title = ""
    description_parts: list[str] = []
    description_mode = False

    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    has_numbered_question = any(
        _QUESTION_RE.match(_clean_line(raw)) and _looks_like_question_block(lines, index)
        for index, raw in enumerate(lines)
    )
    if not has_numbered_question:
        lines = _auto_number_unnumbered(lines)

    def close_current() -> None:
        nonlocal current
        if current is not None:
            raw_questions.append(current)
            current = None

    for lineno, original in enumerate(lines, 1):
        line = _clean_line(original)

        if not line:
            continue

        question_match = _QUESTION_RE.match(line)
        if question_match and (current is not None or _looks_like_question_block(lines, lineno - 1)):
            close_current()
            current = _RawQuestion(
                number=int(question_match.group(1)),
                line=lineno,
                text_lines=[question_match.group(2).strip()],
            )
            continue

        if current is None:
            title_match = _TITLE_RE.match(line)
            if title_match and not title:
                title = title_match.group(1).strip()
                description_mode = False
                continue

            description_match = _EXPLANATION_RE.match(line)
            if description_match:
                description_mode = True
                value = description_match.group(1).strip()
                if value:
                    description_parts.append(value)
                continue

            if not title:
                title = line
                description_mode = False
                continue

            description_parts.append(line)
            continue

        answer_match = _ANSWER_RE.match(line)
        if answer_match:
            # Şık mı, Doğru/Yanlış mı, kısa cevap mı olduğu seçenekler bilinince
            # (_finalize içinde) belli olur.
            current.answer_text = answer_match.group(1).strip()
            current.answer_line = lineno
            current.seen_answer = True
            continue

        points_match = _POINTS_RE.match(line)
        if points_match:
            current.points = float(points_match.group(1).replace(",", "."))
            continue

        explanation_match = _EXPLANATION_RE.match(line)
        if explanation_match:
            current.explanation = explanation_match.group(1).strip()
            continue

        option_match = _OPTION_RE.match(line)
        if option_match:
            if current.seen_answer:
                warnings.append(
                    f"Satır {lineno}: cevap satırından sonra gelen '{line}' seçeneği yok sayıldı."
                )
                continue
            current.options.append(
                Option(key=option_match.group(1).upper(), text=option_match.group(2).strip())
            )
            continue

        if not current.options and not current.seen_answer:
            # Soru metni alt satıra taşmış.
            current.text_lines.append(line)
        elif current.options and not current.seen_answer:
            # Seçenek metni alt satıra taşmış olabilir.
            current.options[-1].text = f"{current.options[-1].text} {line}".strip()
            warnings.append(f"Satır {lineno}: seçenek metninin devamı olarak eklendi.")
        else:
            current.text_lines.append(line)
            warnings.append(f"Satır {lineno}: tanınmayan satır soru metnine eklendi.")

    close_current()

    if not raw_questions:
        raise ParseError(
            [
                "Hiç soru bulunamadı. Sorular '1.' veya '1)' ile başlamalı ya da "
                "aralarında boş satır bırakılmış numarasız bloklar halinde verilmeli; "
                "seçenekler 'A)', cevap ise 'Cevap: B' satırıyla belirtilmeli."
            ]
        )

    if len(raw_questions) > MAX_QUESTIONS:
        raise ParseError([f"En fazla {MAX_QUESTIONS} soru destekleniyor (bulunan: {len(raw_questions)})."])

    for raw in raw_questions:
        question = _finalize(raw, default_points, errors)
        questions.append(question)

    if errors:
        raise ParseError(errors)

    description = "\n".join(description_parts).strip()
    return ParsedTest(
        title=title.strip() or "Google Form Testi",
        description=description,
        questions=questions,
        warnings=warnings,
    )


def format_test_text(text: str, default_points: float = DEFAULT_POINTS) -> str:
    """Dağınık yapıştırılmış testi standart biçime çevirir.

    Metin zaten ayrıştırılabiliyorsa doğrudan yeniden yazılır. Ayrıştırılamıyorsa
    satır içi seçenekler ve alanlar (Cevap/Puan/Açıklama) ayrıştırılıp tekrar
    denenir. Hâlâ geçersizse ParseError yükseltilir.
    """
    try:
        parsed = parse_test(text, default_points)
    except ParseError as first_error:
        repaired = _repair_lines(text)
        if repaired == text:
            raise first_error
        parsed = parse_test(repaired, default_points)
    return _serialize(parsed)


def questions_from_payload(items: list[dict], default_points: float = DEFAULT_POINTS) -> list[Question]:
    """Arayüzden gelen düzenlenebilir soru listesini doğrular."""
    if not isinstance(items, list) or not items:
        raise ParseError(["En az bir soru gerekiyor."])

    if len(items) > MAX_QUESTIONS:
        raise ParseError([f"En fazla {MAX_QUESTIONS} soru destekleniyor."])

    errors: list[str] = []
    questions: list[Question] = []

    for index, item in enumerate(items, 1):
        if not isinstance(item, dict):
            errors.append(f"{index}. soru: geçersiz veri.")
            continue

        text = str(item.get("text", "")).strip()
        if not text:
            errors.append(f"{index}. soru: soru metni boş.")

        kind = "text" if item.get("kind") == "text" else "choice"
        raw_correct = item.get("correct") if isinstance(item.get("correct"), list) else []
        options: list[Option] = []

        if kind == "text":
            correct = list(dict.fromkeys(str(answer).strip() for answer in raw_correct))
            correct = [answer for answer in correct if answer][:20]
            if not correct:
                errors.append(f"{index}. soru: kabul edilen en az bir cevap yazılmalı.")
            raw_options = []
        else:
            raw_options = item.get("options") if isinstance(item.get("options"), list) else []

        for option_index, option in enumerate(raw_options):
            if not isinstance(option, dict):
                errors.append(f"{index}. soru: {option_index + 1}. seçenek geçersiz.")
                continue
            key = str(option.get("key") or chr(65 + option_index)).strip().upper()[:1]
            option_text = str(option.get("text", "")).strip()
            if not option_text:
                errors.append(f"{index}. soru: {key} seçeneğinin metni boş.")
            options.append(Option(key=key, text=option_text))

        if kind == "choice":
            if len(options) < 2:
                errors.append(f"{index}. soru: en az 2 seçenek gerekiyor.")

            keys = [option.key for option in options]
            duplicate_keys = sorted({key for key in keys if keys.count(key) > 1})
            if duplicate_keys:
                errors.append(f"{index}. soru: {', '.join(duplicate_keys)} seçeneği birden fazla kez var.")

            seen_texts: dict[str, str] = {}
            for option in options:
                normalized = option.text.strip().casefold()
                if not normalized:
                    continue
                if normalized in seen_texts:
                    errors.append(
                        f"{index}. soru: {option.key} ve {seen_texts[normalized]} "
                        "seçeneklerinin metni aynı."
                    )
                else:
                    seen_texts[normalized] = option.key

            correct = [str(key).strip().upper()[:1] for key in raw_correct if str(key).strip()]
            correct = [key for key in dict.fromkeys(correct) if key in keys]
            if not correct:
                errors.append(f"{index}. soru: doğru cevap seçilmedi.")

        try:
            points = float(item.get("points", default_points))
        except (TypeError, ValueError):
            points = 0.0
            errors.append(f"{index}. soru: puan sayı olmalı.")
        else:
            problem = _points_problem(points)
            if problem:
                errors.append(f"{index}. soru: {problem}")

        questions.append(
            Question(
                text=text,
                options=options,
                correct=correct,
                points=points,
                explanation=str(item.get("explanation", "") or "").strip(),
                required=bool(item.get("required", True)),
                kind=kind,
            )
        )

    if errors:
        raise ParseError(errors)

    return questions
