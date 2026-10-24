import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import forms_client
from app import app

SAMPLE_FILE = Path(__file__).resolve().parent.parent / "ornek_test.txt"


class AppRoutesTest(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        self.client = app.test_client()

    def test_index_renders(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Test", response.data)

    def test_sample_endpoint(self):
        response = self.client.get("/api/sample")
        self.assertEqual(response.status_code, 200)
        text = response.get_json()["text"]
        self.assertIn("Cevap: B", text)

    def test_parse_endpoint(self):
        text = SAMPLE_FILE.read_text(encoding="utf-8")
        response = self.client.post("/api/parse", json={"text": text, "default_points": 10})
        self.assertEqual(response.status_code, 200)

        data = response.get_json()
        self.assertEqual(len(data["questions"]), 6)
        self.assertEqual(data["questions"][4]["correct"], ["A", "C"])
        self.assertTrue(data["questions"][4]["multi"])
        self.assertEqual(data["warnings"], [])

    def test_parse_error_returns_details(self):
        response = self.client.post("/api/parse", json={"text": "1. Eksik soru\nA) Bir\n"})
        self.assertEqual(response.status_code, 400)
        data = response.get_json()
        self.assertIn("errors", data)
        self.assertTrue(any("seçenek" in error for error in data["errors"]))

    def test_empty_parse(self):
        response = self.client.post("/api/parse", json={"text": ""})
        self.assertEqual(response.status_code, 400)

    def test_format_endpoint(self):
        text = (
            "Soru bir?\nA) Bir\nB) İki\nCevap: A\n\n"
            "Soru iki?\nA) X\nB) Y\nCevap: B\n"
        )
        response = self.client.post("/api/format", json={"text": text})
        self.assertEqual(response.status_code, 200)

        formatted = response.get_json()["text"]
        self.assertIn("1. Soru bir?", formatted)
        self.assertIn("2. Soru iki?", formatted)
        self.assertIn("Cevap: B", formatted)

    def test_format_error_returns_details(self):
        response = self.client.post("/api/format", json={"text": "1. Cevapsız?\nA) Bir\nB) İki\n"})
        self.assertEqual(response.status_code, 400)
        data = response.get_json()
        self.assertIn("errors", data)

    def test_parse_repairs_inline_options_automatically(self):
        response = self.client.post(
            "/api/parse", json={"text": "1. 2 + 2 kaçtır? A) 3 B) 4 Cevap: B Puan: 5"}
        )
        self.assertEqual(response.status_code, 200)

        data = response.get_json()
        self.assertEqual(data["questions"][0]["correct"], ["B"])
        self.assertEqual(data["questions"][0]["points"], 5)
        self.assertIn("normalized_text", data)

    def test_cross_origin_write_is_rejected(self):
        response = self.client.post(
            "/api/parse",
            json={"text": ""},
            headers={"Origin": "https://evil.example"},
        )
        self.assertEqual(response.status_code, 403)

    def test_local_origin_write_is_allowed(self):
        response = self.client.post(
            "/api/parse",
            json={"text": "1. Soru?\nA) Bir\nB) İki\nCevap: A\n"},
            headers={"Origin": "http://127.0.0.1:5000"},
        )
        self.assertEqual(response.status_code, 200)

    def test_json_keeps_utf8_characters(self):
        response = self.client.get("/api/sample")
        self.assertIn("Türkçe".encode("utf-8"), response.data)


class CredentialsUploadTest(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        self.client = app.test_client()

    def _upload(self, payload, filename="credentials.json"):
        return self.client.post(
            "/api/credentials",
            data={"file": (io.BytesIO(payload), filename)},
            content_type="multipart/form-data",
        )

    def test_desktop_client_is_saved_and_old_token_removed(self):
        payload = json.dumps(
            {
                "installed": {
                    "client_id": "id.apps.googleusercontent.com",
                    "client_secret": "secret",
                    "redirect_uris": ["http://localhost"],
                }
            }
        ).encode("utf-8")

        with tempfile.TemporaryDirectory() as tmp:
            credentials_file = Path(tmp) / "credentials.json"
            token_file = Path(tmp) / "token.json"
            token_file.write_text("{}", encoding="utf-8")

            with (
                mock.patch.object(forms_client, "CREDENTIALS_FILE", credentials_file),
                mock.patch.object(forms_client, "TOKEN_FILE", token_file),
            ):
                response = self._upload(payload)

            self.assertEqual(response.status_code, 200)
            self.assertTrue(credentials_file.exists())
            self.assertFalse(token_file.exists())

    def test_web_client_is_rejected(self):
        payload = json.dumps({"web": {"client_id": "id"}}).encode("utf-8")

        with tempfile.TemporaryDirectory() as tmp:
            credentials_file = Path(tmp) / "credentials.json"
            with (
                mock.patch.object(forms_client, "CREDENTIALS_FILE", credentials_file),
                mock.patch.object(forms_client, "TOKEN_FILE", Path(tmp) / "token.json"),
            ):
                response = self._upload(payload)

            self.assertEqual(response.status_code, 400)
            self.assertFalse(credentials_file.exists())
            self.assertIn("Masaüstü", response.get_json()["error"])

    def test_invalid_json_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with (
                mock.patch.object(
                    forms_client, "CREDENTIALS_FILE", Path(tmp) / "credentials.json"
                ),
                mock.patch.object(forms_client, "TOKEN_FILE", Path(tmp) / "token.json"),
            ):
                response = self._upload(b"bu json degil")

            self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
