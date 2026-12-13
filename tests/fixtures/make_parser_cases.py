"""parser_cases.json'u parser.py'nin çıktılarından yeniden üretir.

    python tests/fixtures/make_parser_cases.py

Girdiler: tests/test_parser.py'nin parser'a verdiği her metin (testler çalıştırılıp
kaydedilir) ve aşağıdaki ek örnekler. Aynı dosya mobil/parser.js'i de sınar
(node --test mobil/parser.test.mjs), böylece iki ayrıştırıcı aynı davranır.
"""

from __future__ import annotations

import io
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import parser as former_parser  # noqa: E402
import test_parser  # noqa: E402

OUT = Path(__file__).resolve().parent / "parser_cases.json"

ANSWER_SAMPLES = [
    "B", "b)", "B.", "(B)", "[B]", "A, C", "A,C", "A ve C", "A and C", "A / C", "A; C", "A & C",
    "A C", "A-C", "A - C", "B'dir", "B şıkkı", "B şıkkı ve D şıkkı", "B ve D şıkları", "Doğru şık B",
    "şık B", "Seçenek: B", "şıkkı B", "B) İki", "B) 96", "B. Herşey", "B, çünkü ağaç",
    "B (12 x 8 = 96)", "D (a = 3)", "A), C)", "A ile C", "A İLE C", "A veya C", "A VEYA C", "A,B,C,D",
    "B seçeneği", "A) Bir, C) Üç", "A. Bir; C. Üç", "(A) Bir, (C) Üç", "A) Bir ve C) Üç", "(A) (C)",
    "A + C", "A | C", "B) 3, 5 ve 7", "B) Elma, A vitamini", "B) A vitamini", "C. A ile başlar", "ı",
    "Hem A hem C", "B ılık", "B İyi", "b ve ç", "A, Ç",
]

EXTRA_TEXTS = [
    "BAŞLIK: Büyük Harf\nAÇIKLAMA: Üst bilgi\n\n1. Soru?\nA) Bir\nB) İki\nCEVAP: B\nPUAN: 5\nAÇIKLAMA: Çünkü.",
    "1. Soru?\nA) Bir\nB) İki\nYANIT: A\nÇÖZÜM: Kısa.",
    "SORU 1: İlk?\nA) Bir\nB) İki\nDoğru Cevap: A",
    "1. Soru?\nA) Bir\nB) İki\nCevap: A\nC) Geç kalan",
    "1. Soru?\nA) Bir\nB) bir\nCevap: A",
    "1. Soru?\nA) Bir\nB) İki\nCevap: Z",
    "1. Soru A) Bir B) İki C) Üç Cevap: B Puan: 5",
    "> 1. Alıntı?\n> A) Bir\n> B) İki\n> Cevap: A",
    "1. Doğru mu?\nCevap: doğru.\n\n2. Yanlış mı?\nCevap: False\n\n3. Kısa?\nCevap: İstanbul",
    "1. Soru?\nA) Bir\nB) İki\nCevap: A\nPuan: 0",
    "1. Soru?\nA) Bir\nB) İki\nCevap: A\nPuan: 3.0",
    "Sadece başlık var",
    "",
    "   ",
]

EXTRA_PAYLOADS = [
    ([{"text": "S", "options": [{"key": "a", "text": "x"}, {"text": "y"}], "correct": ["a", "A", "Z"], "points": "7"}], 10),
    ([{"text": "S", "kind": "text", "correct": [" Ankara ", "Ankara", "", "ankara"], "points": True}], 10),
    ([{"text": "", "options": [{"key": "A", "text": "x"}, {"key": "A", "text": "X"}], "correct": [], "points": None}], 10),
    ([{"text": "S", "options": "yok", "correct": "A", "points": 2.5}], 10),
    (["metin", {"text": "S", "options": [{"key": "A", "text": "x"}, 5], "correct": ["A"]}], 10),
    ([], 10),
]


def _run(function, *args):
    try:
        result = function(*args)
    except former_parser.ParseError as exc:
        return {"errors": exc.errors}
    if isinstance(result, former_parser.ParsedTest):
        return {"result": result.to_dict()}
    if isinstance(result, list):
        return {"result": [question.to_dict() for question in result]}
    return {"result": result}


def _record_test_inputs() -> list[tuple[str, list]]:
    calls: list[tuple[str, list]] = []

    def recorder(name, function):
        def wrapper(*args):
            calls.append((name, list(args)))
            return function(*args)

        return wrapper

    names = ("parse_test", "format_test_text", "questions_from_payload")
    originals = {name: getattr(test_parser, name) for name in names}
    try:
        for name in names:
            setattr(test_parser, name, recorder(name, getattr(former_parser, name)))
        suite = unittest.defaultTestLoader.loadTestsFromModule(test_parser)
        unittest.TextTestRunner(stream=io.StringIO()).run(suite)
    finally:
        for name, function in originals.items():
            setattr(test_parser, name, function)
    return calls


def build_cases() -> dict:
    calls = _record_test_inputs()
    calls += [("parse_test", [text]) for text in EXTRA_TEXTS]
    calls += [("format_test_text", [text]) for text in EXTRA_TEXTS]
    calls += [("questions_from_payload", list(args)) for args in EXTRA_PAYLOADS]
    sample = (ROOT / "ornek_test.txt").read_text(encoding="utf-8")
    calls += [("parse_test", [sample]), ("format_test_text", [sample])]

    functions = {
        "parse_test": former_parser.parse_test,
        "format_test_text": former_parser.format_test_text,
        "questions_from_payload": former_parser.questions_from_payload,
    }
    cases, seen = [], set()
    for name, args in calls:
        try:
            key = json.dumps([name, args], ensure_ascii=False, sort_keys=True, allow_nan=False)
        except ValueError:
            continue  # NaN/sonsuz JSON'a yazılamaz; bu durumlar test_parser.py'de sınanıyor.
        if key in seen:
            continue
        seen.add(key)
        cases.append({"function": name, "args": args, **_run(functions[name], *args)})

    answers = [{"value": value, "keys": former_parser._answer_keys(value)} for value in ANSWER_SAMPLES]
    return {"cases": cases, "answer_keys": answers}


if __name__ == "__main__":
    OUT.write_text(json.dumps(build_cases(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{OUT} yazıldı.")
