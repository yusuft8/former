import unittest
from pathlib import Path

from parser import ParseError, format_test_text, parse_test, questions_from_payload

SAMPLE_FILE = Path(__file__).resolve().parent.parent / "ornek_test.txt"


class ParseBasicsTest(unittest.TestCase):
    def test_full_block(self):
        text = """Başlık: Deneme Testi
Açıklama: İlk açıklama
İkinci satır

1. Soru bir?
A) Bir
B) İki
C) Üç
Cevap: B
Puan: 5
Açıklama: Çünkü iki.

2. Soru iki?
A) X
B) Y
Cevap: A, B
"""
        parsed = parse_test(text)

        self.assertEqual(parsed.title, "Deneme Testi")
        self.assertEqual(parsed.description, "İlk açıklama\nİkinci satır")
        self.assertEqual(len(parsed.questions), 2)
        self.assertEqual(parsed.warnings, [])

        first = parsed.questions[0]
        self.assertEqual(first.text, "Soru bir?")
        self.assertEqual([option.key for option in first.options], ["A", "B", "C"])
        self.assertEqual(first.correct, ["B"])
        self.assertEqual(first.points, 5)
        self.assertEqual(first.explanation, "Çünkü iki.")
        self.assertFalse(first.multi)

        second = parsed.questions[1]
        self.assertEqual(second.correct, ["A", "B"])
        self.assertTrue(second.multi)
        self.assertEqual(second.points, 10)

    def test_first_line_becomes_title(self):
        parsed = parse_test("6. Sınıf Fen Testi\n\n1. Soru?\nA) Bir\nB) İki\nCevap: A\n")
        self.assertEqual(parsed.title, "6. Sınıf Fen Testi")
        self.assertEqual(len(parsed.questions), 1)

    def test_default_title_when_missing(self):
        parsed = parse_test("1. Soru?\nA) Bir\nB) İki\nCevap: A\n")
        self.assertEqual(parsed.title, "Google Form Testi")

    def test_markdown_and_lowercase_options(self):
        parsed = parse_test(
            "**1. Kalın soru?**\n**a)** bir\n**b)** iki\n**cevap:** b\n"
        )
        question = parsed.questions[0]
        self.assertEqual(question.text, "Kalın soru?")
        self.assertEqual([option.key for option in question.options], ["A", "B"])
        self.assertEqual(question.correct, ["B"])

    def test_question_prefix_and_alternative_separators(self):
        parsed = parse_test(
            "Soru 1: İlk?\nA) Bir\nB. İki\n(C) Üç\nD - Dört\nCevap: C\n"
        )
        question = parsed.questions[0]
        self.assertEqual(len(question.options), 4)
        self.assertEqual(question.correct, ["C"])

    def test_unnumbered_questions_with_blank_lines(self):
        text = """Alıcı tarafta demultipleksleme işlemi sırasında segmentler IP katmanından alındıktan sonra ne yapılır?
A) Segmentler parçalara bölünerek yönlendiricilere geri gönderilir.
B) Başlık değerleri kontrol edilir ve mesaj uygun soket aracılığıyla uygulama katmanına iletilir.
C) Bağlantı kurulumu için el sıkışma işlemi başlatılır.
D) IP adresleri silinir ve paket doğrudan fiziksel katmana aktarılır.
Cevap: B
Puan: 10
Açıklama: Alıcı taraf başlık değerlerini kontrol eder [1, 2].

UDP ile ilgili aşağıdaki ifadelerden hangisi doğrudur?
A) Gönderici ve alıcı arasında el sıkışma gerçekleşir.
B) Verilerin sırasıyla teslim edileceğini garanti eder.
C) Bağlantısız bir protokoldür ve best-effort hizmeti sunar.
D) Tıkanıklık kontrolü mekanizması vardır.
Cevap: C
Puan: 10
Açıklama: UDP bağlantısızdır [3, 4].
"""
        parsed = parse_test(text)

        self.assertEqual(parsed.title, "Google Form Testi")
        self.assertEqual(len(parsed.questions), 2)
        self.assertEqual(parsed.questions[0].correct, ["B"])
        self.assertEqual(parsed.questions[1].correct, ["C"])
        self.assertEqual(parsed.questions[0].points, 10)
        self.assertEqual(parsed.questions[1].options[2].key, "C")

    def test_unnumbered_questions_with_title(self):
        parsed = parse_test(
            "Başlık: Ağ Testi\nAçıklama: Aktarım katmanı\n\n"
            "TCP nedir?\nA) Bağlantılı\nB) Bağlantısız\nCevap: A\n"
        )
        self.assertEqual(parsed.title, "Ağ Testi")
        self.assertEqual(parsed.description, "Aktarım katmanı")
        self.assertEqual(len(parsed.questions), 1)

    def test_integer_points(self):
        parsed = parse_test("1. Soru?\nA) Bir\nB) İki\nCevap: A\nPuan: 25\n")
        self.assertEqual(parsed.questions[0].points, 25)

    def test_decimal_points_rejected(self):
        with self.assertRaises(ParseError) as context:
            parse_test("1. Soru?\nA) Bir\nB) İki\nCevap: A\nPuan: 2,5\n")
        self.assertTrue(any("tam sayı" in error for error in context.exception.errors))

    def test_multiline_question_text(self):
        parsed = parse_test("1. Bu soru\niki satıra yayılmış?\nA) Bir\nB) İki\nCevap: A\n")
        self.assertEqual(parsed.questions[0].text, "Bu soru iki satıra yayılmış?")
        self.assertEqual(parsed.warnings, [])

    def test_option_continuation_is_merged(self):
        parsed = parse_test("1. Soru?\nA) Birinci\nseçenek\nB) İkinci\nCevap: A\n")
        self.assertEqual(parsed.questions[0].options[0].text, "Birinci seçenek")
        self.assertTrue(parsed.warnings)

    def test_answer_with_extra_text(self):
        parsed = parse_test("1. Soru?\nA) Bir\nB) İki\nCevap: B) İki\n")
        self.assertEqual(parsed.questions[0].correct, ["B"])

    def test_answer_ignores_letters_in_trailing_text(self):
        options = "1. Soru?\nA) Bir\nB) İki\nC) Üç\nD) Dört\n"
        cases = {
            "Cevap: B, çünkü ağaç büyür": ["B"],
            "Cevap: B (12 x 8 = 96)": ["B"],
            "Cevap: D (a = 3)": ["D"],
            "Cevap: B) A vitamini": ["B"],
            "Cevap: C. A ile başlar": ["C"],
            "Cevap: B şıkkı": ["B"],
            "Cevap: A ve C": ["A", "C"],
            "Cevap: A C": ["A", "C"],
            "Cevap: A-C": ["A", "C"],
            "Cevap: A veya C": ["A", "C"],
            "Cevap: B şıkkı ve D şıkkı": ["B", "D"],
            "Cevap: A + C": ["A", "C"],
            "Cevap: A) Bir, C) Üç": ["A", "C"],
            "Cevap: (A) Bir ve (C) Üç": ["A", "C"],
            "Cevap: B) 3, 5 ve 7": ["B"],
            "Cevap: B) Elma, A vitamini": ["B"],
            "Cevap: (A), (D)": ["A", "D"],
            "Cevap: a/c": ["A", "C"],
        }
        for answer, expected in cases.items():
            with self.subTest(answer=answer):
                parsed = parse_test(f"{options}{answer}\n")
                self.assertEqual(parsed.questions[0].correct, expected)

    def test_blank_lines_inside_question(self):
        parsed = parse_test("1. Soru?\n\nA) Bir\n\nB) İki\n\nCevap: B\n")
        self.assertEqual(parsed.questions[0].text, "Soru?")
        self.assertEqual(parsed.questions[0].correct, ["B"])


class QuestionKindTest(unittest.TestCase):
    def test_true_false_without_options(self):
        parsed = parse_test("1. Dünya yuvarlaktır.\nCevap: Doğru\n\n2. Su 50 derecede kaynar.\nCevap: YANLIŞ\n")
        first, second = parsed.questions
        self.assertEqual(first.kind, "choice")
        self.assertEqual([option.text for option in first.options], ["Doğru", "Yanlış"])
        self.assertEqual(first.correct, ["A"])
        self.assertEqual(second.correct, ["B"])

    def test_short_answer_with_alternatives(self):
        parsed = parse_test("1. Türkiye'nin başkenti?\nCevap: Ankara | ankara\nPuan: 5\n")
        question = parsed.questions[0]
        self.assertEqual(question.kind, "text")
        self.assertEqual(question.options, [])
        self.assertEqual(question.correct, ["Ankara", "ankara"])
        self.assertFalse(question.multi)
        self.assertEqual(question.to_dict()["kind"], "text")

    def test_letter_answer_without_options_is_still_an_error(self):
        # Seçenekler okunamadıysa 'Cevap: B' sessizce kısa cevaba dönmemeli.
        with self.assertRaises(ParseError) as context:
            parse_test("1. Soru?\nCevap: B\n")
        self.assertTrue(any("en az 2 seçenek" in error for error in context.exception.errors))

    def test_short_answer_round_trips_through_format(self):
        formatted = format_test_text("1. 2 + 2 kaçtır?\nCevap: 4 | dört\n")
        self.assertIn("Cevap: 4 | dört", formatted)
        self.assertEqual(parse_test(formatted).questions[0].correct, ["4", "dört"])

    def test_non_finite_points_are_rejected(self):
        for value in (float("nan"), float("inf")):
            with self.subTest(value=value):
                with self.assertRaises(ParseError):
                    parse_test("1. Soru?\nA) Bir\nB) İki\nCevap: A\n", value)
                with self.assertRaises(ParseError) as context:
                    questions_from_payload(
                        [{"text": "S", "options": [{"text": "a"}, {"text": "b"}], "correct": ["A"], "points": value}]
                    )
                self.assertTrue(any("geçerli bir sayı" in error for error in context.exception.errors))


class FormatTest(unittest.TestCase):
    def test_unnumbered_text_gets_numbered(self):
        text = (
            "TCP nedir?\nA) Bağlantılı\nB) Bağlantısız\nCevap: A\n\n"
            "UDP nedir?\nA) Güvenilir\nB) Bağlantısız\nCevap: B\n"
        )
        formatted = format_test_text(text)

        self.assertIn("1. TCP nedir?", formatted)
        self.assertIn("2. UDP nedir?", formatted)
        reparsed = parse_test(formatted)
        self.assertEqual(len(reparsed.questions), 2)
        self.assertEqual(reparsed.questions[1].correct, ["B"])

    def test_inline_options_and_answer_are_split(self):
        text = "Başlık: Hızlı Test\n\n1. 2 + 2 kaçtır? A) 3 B) 4 C) 5 Cevap: B Puan: 5"
        formatted = format_test_text(text)

        self.assertIn("A) 3", formatted)
        self.assertIn("B) 4", formatted)
        self.assertIn("Cevap: B", formatted)
        self.assertIn("Puan: 5", formatted)

        parsed = parse_test(formatted)
        self.assertEqual(parsed.title, "Hızlı Test")
        self.assertEqual(parsed.questions[0].correct, ["B"])
        self.assertEqual(parsed.questions[0].points, 5)

    def test_format_failure_is_reported(self):
        with self.assertRaises(ParseError):
            format_test_text("1. Cevapsız soru?\nA) Bir\nB) İki\n")

    def test_single_line_blob_is_split(self):
        text = (
            "Başlık: Ağ Testi Açıklama: Kısa açıklama. 1\\. TCP nedir? "
            "A) Bağlantılı B) Bağlantısız Cevap: A Açıklama: TCP bağlantılıdır. "
            "2\\. UDP nedir? A) Güvenilir B) Bağlantısız Cevap: B Açıklama: UDP bağlantısızdır."
        )
        formatted = format_test_text(text)
        parsed = parse_test(formatted)

        self.assertEqual(parsed.title, "Ağ Testi")
        self.assertEqual(parsed.description, "Kısa açıklama.")
        self.assertEqual(len(parsed.questions), 2)
        self.assertEqual(parsed.questions[0].correct, ["A"])
        self.assertEqual(parsed.questions[1].correct, ["B"])
        self.assertEqual(len(parsed.questions[1].options), 2)
        self.assertEqual(parsed.questions[1].explanation, "UDP bağlantısızdır.")


class ParseErrorTest(unittest.TestCase):
    def assert_parse_error(self, text, fragment):
        with self.assertRaises(ParseError) as context:
            parse_test(text)
        self.assertTrue(
            any(fragment in error for error in context.exception.errors),
            msg=f"Beklenen hata parçası: {fragment!r}\nBulunanlar: {context.exception.errors}",
        )

    def test_empty_text(self):
        self.assert_parse_error("   \n  ", "Metin boş")

    def test_missing_questions(self):
        self.assert_parse_error("Sadece bir başlık", "Hiç soru bulunamadı")

    def test_missing_answer(self):
        self.assert_parse_error("1. Soru?\nA) Bir\nB) İki\n", "Cevap:' satırı yok")

    def test_answer_not_in_options(self):
        self.assert_parse_error(
            "1. Soru?\nA) Bir\nB) İki\nCevap: D\n", "böyle bir seçenek yok"
        )

    def test_single_option(self):
        self.assert_parse_error("1. Soru?\nA) Bir\nCevap: A\n", "en az 2 seçenek")

    def test_duplicate_option_keys(self):
        self.assert_parse_error(
            "1. Soru?\nA) Bir\nA) İki\nCevap: A\n", "birden fazla kez"
        )

    def test_unreadable_answer(self):
        self.assert_parse_error(
            "1. Soru?\nA) Bir\nB) İki\nCevap: İki\n", "şık harfi okunamadı"
        )

    def test_zero_points(self):
        self.assert_parse_error(
            "1. Soru?\nA) Bir\nB) İki\nCevap: A\nPuan: 0\n", "puan 0'dan büyük"
        )


class PayloadTest(unittest.TestCase):
    def test_valid_payload(self):
        questions = questions_from_payload(
            [
                {
                    "text": "Soru?",
                    "options": [{"key": "A", "text": "Bir"}, {"key": "B", "text": "İki"}],
                    "correct": ["B"],
                    "points": 12,
                    "explanation": "Neden olmasın",
                    "required": False,
                }
            ]
        )
        self.assertEqual(len(questions), 1)
        self.assertEqual(questions[0].correct, ["B"])
        self.assertEqual(questions[0].points, 12)
        self.assertFalse(questions[0].required)

    def test_missing_correct(self):
        with self.assertRaises(ParseError) as context:
            questions_from_payload(
                [
                    {
                        "text": "Soru?",
                        "options": [{"key": "A", "text": "Bir"}, {"key": "B", "text": "İki"}],
                        "correct": [],
                    }
                ]
            )
        self.assertTrue(any("doğru cevap seçilmedi" in error for error in context.exception.errors))

    def test_unknown_correct_key(self):
        with self.assertRaises(ParseError) as context:
            questions_from_payload(
                [
                    {
                        "text": "Soru?",
                        "options": [{"key": "A", "text": "Bir"}, {"key": "B", "text": "İki"}],
                        "correct": ["D"],
                    }
                ]
            )
        self.assertTrue(any("doğru cevap seçilmedi" in error for error in context.exception.errors))

    def test_empty_options(self):
        with self.assertRaises(ParseError):
            questions_from_payload([{"text": "Soru?", "options": [], "correct": ["A"]}])

    def test_short_answer_payload(self):
        questions = questions_from_payload(
            [{"text": "Başkent?", "kind": "text", "correct": [" Ankara ", "", "Ankara"], "points": 5}]
        )
        self.assertEqual(questions[0].kind, "text")
        self.assertEqual(questions[0].correct, ["Ankara"])
        self.assertEqual(questions[0].options, [])

        with self.assertRaises(ParseError) as context:
            questions_from_payload([{"text": "Başkent?", "kind": "text", "correct": ["  "]}])
        self.assertTrue(any("kabul edilen" in error for error in context.exception.errors))


class SampleFileTest(unittest.TestCase):
    def test_sample_file_parses_cleanly(self):
        text = SAMPLE_FILE.read_text(encoding="utf-8")
        parsed = parse_test(text)

        self.assertEqual(len(parsed.questions), 6)
        self.assertEqual(parsed.warnings, [])
        self.assertEqual(parsed.questions[4].correct, ["A", "C"])
        self.assertTrue(parsed.questions[4].multi)
        self.assertEqual(parsed.questions[3].points, 15)
        self.assertIn("Türkçe", parsed.title)


if __name__ == "__main__":
    unittest.main()
