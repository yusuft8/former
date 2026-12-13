import io
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

# Testler kullanıcının gerçek %APPDATA%\Former klasörüne dokunmasın.
os.environ.setdefault("FORMER_DATA_DIR", tempfile.mkdtemp(prefix="former-test-"))

import ai_format  # noqa: E402
import app as app_module  # noqa: E402
import forms_client  # noqa: E402
import storage  # noqa: E402
from app import app  # noqa: E402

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

    def test_nan_default_points_does_not_crash(self):
        for raw in ('{"text": "1. S?\\nA) a\\nB) b\\nCevap: A", "default_points": NaN}',
                    '{"text": "1. S?\\nA) a\\nB) b\\nCevap: A", "default_points": Infinity}'):
            response = self.client.post("/api/parse", data=raw, content_type="application/json")
            self.assertEqual(response.status_code, 200, raw)
            self.assertEqual(response.get_json()["questions"][0]["points"], 10)

    def test_old_get_auth_route_is_gone(self):
        self.assertEqual(self.client.get("/auth/start").status_code, 404)


class StorageRoutesTest(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        self.client = app.test_client()
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            mock.patch.object(storage, "HISTORY_FILE", Path(self.tmp.name) / "gecmis.json"),
            mock.patch.object(storage, "SETTINGS_FILE", Path(self.tmp.name) / "ayarlar.json"),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()
        self.tmp.cleanup()

    def test_create_adds_history_and_remove_deletes_it(self):
        result = {
            "form_id": "form-1234567890",
            "responder_uri": "https://r",
            "edit_uri": "https://e",
            "warning": "",
        }
        with (
            mock.patch.object(forms_client, "is_authorized", return_value=True),
            mock.patch.object(forms_client, "create_quiz", return_value=result) as create,
        ):
            response = self.client.post(
                "/api/create",
                json={
                    "title": "Deneme",
                    "shuffle_options": True,
                    "questions": [
                        {"text": "S?", "options": [{"text": "a"}, {"text": "b"}], "correct": ["A"], "points": 4},
                        {"text": "Başkent?", "kind": "text", "correct": ["Ankara"], "points": 6},
                    ],
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(create.call_args.kwargs["shuffle_options"])

        items = self.client.get("/api/history").get_json()["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["form_id"], "form-1234567890")
        self.assertEqual(items[0]["question_count"], 2)
        self.assertEqual(items[0]["total_points"], 10)

        removed = self.client.post("/api/history/remove", json={"form_id": "form-1234567890"})
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(self.client.get("/api/history").get_json()["items"], [])
        self.assertEqual(
            self.client.post("/api/history/remove", json={"form_id": "../x"}).status_code, 400
        )

    def test_responses_csv_download_and_scope_error(self):
        with mock.patch.object(
            forms_client, "export_responses_csv", return_value=("Test - sonuçlar.csv", b"\xef\xbb\xbfa;b")
        ):
            response = self.client.get("/api/responses/form-1234567890")
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response.headers["Content-Disposition"])
        self.assertIn("filename*=UTF-8''Test%20-%20sonu%C3%A7lar.csv", response.headers["Content-Disposition"])

        with mock.patch.object(
            forms_client,
            "export_responses_csv",
            side_effect=forms_client.ScopeError("izin", "responses"),
        ):
            response = self.client.get("/api/responses/form-1234567890")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.get_json()["needs_scope"], "responses")

    def test_import_txt_and_unsupported(self):
        response = self.client.post(
            "/api/import",
            data={"file": (io.BytesIO("1. Soru?\nA) a\nB) b\nCevap: A".encode("cp1254")), "test.txt")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("1. Soru?", response.get_json()["text"])

        response = self.client.post(
            "/api/import",
            data={"file": (io.BytesIO(b"x"), "resim.png")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 400)

    def test_settings_store_api_key_without_returning_it(self):
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": ""}):
            response = self.client.post("/api/settings", json={"anthropic_api_key": " sk-test "})
            self.assertTrue(response.get_json()["ai_configured"])
            self.assertEqual(storage.load_settings()["anthropic_api_key"], "sk-test")
            self.assertNotIn("sk-test", self.client.get("/api/settings").get_data(as_text=True))

            self.client.post("/api/settings", json={"anthropic_api_key": ""})
            self.assertNotIn("anthropic_api_key", storage.load_settings())
            self.assertFalse(ai_format.is_configured())

    def test_ai_format_output_is_validated_by_parser(self):
        good = "1. Soru?\nA) a\nB) b\nCevap: A\n"
        with mock.patch.object(ai_format, "format_with_ai", return_value=good):
            response = self.client.post("/api/ai-format", json={"text": "dağınık metin"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["text"], good)

        with mock.patch.object(ai_format, "format_with_ai", return_value="1. Soru?\nA) a\nB) b\n"):
            response = self.client.post("/api/ai-format", json={"text": "dağınık metin"})
        self.assertEqual(response.status_code, 422)
        self.assertTrue(any("Cevap" in error for error in response.get_json()["errors"]))


class AuthFlowTest(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        self.client = app.test_client()

    def _wait_until_done(self):
        for _ in range(100):
            if not self.client.get("/api/status").get_json()["auth_pending"]:
                return
            time.sleep(0.02)
        self.fail("Onay akışı bitmedi.")

    def test_auth_runs_in_background_and_rejects_parallel_start(self):
        started = []

        def slow_authorize(extra):
            started.append(list(extra))
            time.sleep(0.2)

        with (
            mock.patch.object(forms_client, "credentials_uploaded", return_value=True),
            mock.patch.object(forms_client, "authorize", side_effect=slow_authorize),
        ):
            first = self.client.post("/api/auth/start", json={"scopes": ["responses", "bilinmeyen"]})
            second = self.client.post("/api/auth/start", json={})
            self._wait_until_done()

        self.assertEqual(first.status_code, 202)
        self.assertEqual(second.status_code, 409)
        self.assertEqual(started, [[forms_client.RESPONSES_SCOPE]])

    def test_auth_error_is_reported_in_status(self):
        with (
            mock.patch.object(forms_client, "credentials_uploaded", return_value=True),
            mock.patch.object(forms_client, "authorize", side_effect=forms_client.AuthError("reddedildi")),
        ):
            self.client.post("/api/auth/start", json={})
            self._wait_until_done()
            status = self.client.get("/api/status").get_json()
        self.assertEqual(status["auth_error"], "reddedildi")
        app_module._auth_state["error"] = ""

    def test_auth_rejects_cross_origin(self):
        response = self.client.post("/api/auth/start", headers={"Origin": "https://evil.example"})
        self.assertEqual(response.status_code, 403)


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
