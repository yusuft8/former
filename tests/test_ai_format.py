import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("FORMER_DATA_DIR", tempfile.mkdtemp(prefix="former-test-"))

import anthropic  # noqa: E402

import ai_format  # noqa: E402
from parser import parse_test  # noqa: E402

SAMPLE = {
    "title": "Fen",
    "description": "",
    "questions": [
        {"text": "Su\nformülü?", "kind": "choice", "options": ["CO2", "H2O"], "correct": ["B"],
         "points": 5, "explanation": "Su H2O'dur."},
        {"text": "Başkent?", "kind": "text", "options": [], "correct": ["Ankara", "ankara"],
         "points": 0, "explanation": ""},
        {"text": "Cevapsız?", "kind": "choice", "options": ["a", "b"], "correct": [],
         "points": 0, "explanation": ""},
    ],
}


class FakeStream:
    def __init__(self, message, calls, kwargs):
        self.message = message
        calls.append(kwargs)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get_final_message(self):
        return self.message


class AIFormatTest(unittest.TestCase):
    def test_json_becomes_parseable_text_and_missing_answer_is_not_invented(self):
        text = ai_format.to_test_text(SAMPLE)
        self.assertIn("1. Su formülü?", text)
        self.assertIn("B) H2O\nCevap: B\nPuan: 5", text)
        self.assertIn("Cevap: Ankara | ankara", text)
        self.assertNotIn("Puan: 0", text)

        parsed = parse_test(text.replace("3. Cevapsız?\nA) a\nB) b\n", ""))
        self.assertEqual(parsed.questions[1].kind, "text")
        with self.assertRaises(Exception):
            parse_test(text)  # üçüncü sorunun cevabı yok → kullanıcıya hata

    def test_request_shape_and_refusal(self):
        calls = []
        message = SimpleNamespace(
            stop_reason="end_turn",
            content=[SimpleNamespace(type="text", text=json.dumps(SAMPLE))],
        )
        client = mock.Mock()
        client.beta.messages.stream.side_effect = lambda **kwargs: FakeStream(message, calls, kwargs)

        with (
            mock.patch.object(ai_format, "_api_key", return_value="sk-test"),
            mock.patch.object(anthropic, "Anthropic", return_value=client),
        ):
            result = ai_format.format_with_ai("dağınık")
            self.assertIn("2. Başkent?", result)
            request = calls[0]
            self.assertEqual(request["model"], "claude-opus-5-5")
            self.assertEqual(request["fallbacks"], "default")
            self.assertEqual(request["output_config"]["format"]["type"], "json_schema")
            self.assertIn("<metin>\ndağınık\n</metin>", request["messages"][0]["content"])

            message.stop_reason = "refusal"
            with self.assertRaises(ai_format.AIFormatError):
                ai_format.format_with_ai("dağınık")

    def test_not_configured(self):
        with (
            mock.patch.object(ai_format, "_api_key", return_value=""),
            mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": ""}),
        ):
            self.assertFalse(ai_format.is_configured())
            with self.assertRaises(ai_format.AIFormatError):
                ai_format.format_with_ai("x")


if __name__ == "__main__":
    unittest.main()
