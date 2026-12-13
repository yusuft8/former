import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("FORMER_DATA_DIR", tempfile.mkdtemp(prefix="former-test-"))

import forms_client  # noqa: E402
from parser import Option, Question, parse_test  # noqa: E402


class FakeRequest:
    def __init__(self, result):
        self.result = result

    def execute(self):
        return self.result


class FakeResponses:
    def __init__(self, pages):
        self.pages = pages
        self.tokens = []

    def list(self, formId, pageToken=None):
        self.tokens.append(pageToken)
        return FakeRequest(self.pages[len(self.tokens) - 1])


class FakeFormsMethods:
    def __init__(self):
        self.created_body = None
        self.batches = []
        self.publish_calls = []
        self.form_items = []
        self.responses_pages = [{}]

    def setPublishSettings(self, formId, body):
        self.publish_calls.append({"formId": formId, "body": body})
        return FakeRequest({})

    def responses(self):
        return self._responses

    def create(self, body):
        self.created_body = body
        return FakeRequest(
            {
                "formId": "form-123",
                "responderUri": "https://docs.google.com/forms/d/e/abc/viewform",
            }
        )

    def batchUpdate(self, formId, body):
        self.batches.append({"formId": formId, "body": body})
        return FakeRequest({})

    def get(self, formId):
        return FakeRequest(
            {
                "formId": formId,
                "responderUri": "https://docs.google.com/forms/d/e/abc/viewform",
                "info": {"title": "Deneme: Test/1"},
                "items": self.form_items,
            }
        )


class FakeFormsResource:
    def __init__(self, methods):
        self._methods = methods

    def forms(self):
        return self._methods


class FakePermissions:
    def __init__(self):
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return FakeRequest({"id": "perm-1"})


class FakeDriveResource:
    def __init__(self, permissions):
        self._permissions = permissions

    def permissions(self):
        return self._permissions


class CreateQuizTest(unittest.TestCase):
    def setUp(self):
        self.forms_methods = FakeFormsMethods()
        self.permissions = FakePermissions()

        def fake_service(name, version, creds):
            if name == "forms":
                return FakeFormsResource(self.forms_methods)
            if name == "drive":
                return FakeDriveResource(self.permissions)
            raise AssertionError(f"Beklenmeyen servis: {name}")

        self.patches = [
            mock.patch.object(forms_client, "load_credentials", return_value=object()),
            mock.patch.object(forms_client, "_service", side_effect=fake_service),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()

    def _questions(self, default_points=10):
        text = """1. Başlık sorusu?
A) Bir
B) İki
Cevap: B
Puan: 5
Açıklama: Çünkü iki.

2. Çoklu soru?
A) X
B) Y
C) Z
Cevap: A, C
"""
        return parse_test(text, default_points).questions

    def test_form_and_question_payload(self):
        result = forms_client.create_quiz(
            title="Test Başlığı",
            description="Test açıklaması",
            questions=self._questions(),
            public_link=True,
        )

        self.assertEqual(self.forms_methods.created_body["info"]["title"], "Test Başlığı")
        self.assertEqual(
            self.forms_methods.created_body["info"]["documentTitle"], "Test Başlığı"
        )

        setup_requests = self.forms_methods.batches[0]["body"]["requests"]
        requests = self.forms_methods.batches[1]["body"]["requests"]
        self.assertEqual(
            setup_requests[0]["updateSettings"]["settings"]["quizSettings"]["isQuiz"], True
        )
        self.assertEqual(setup_requests[0]["updateSettings"]["updateMask"], "quizSettings.isQuiz")
        self.assertEqual(
            setup_requests[1]["updateFormInfo"]["info"]["description"], "Test açıklaması"
        )
        self.assertEqual(setup_requests[1]["updateFormInfo"]["updateMask"], "description")

        first = requests[0]["createItem"]["item"]
        question = first["questionItem"]["question"]
        self.assertEqual(first["title"], "Başlık sorusu?")
        self.assertEqual(question["choiceQuestion"]["type"], "RADIO")
        self.assertEqual(
            [option["value"] for option in question["choiceQuestion"]["options"]],
            ["Bir", "İki"],
        )
        self.assertEqual(question["grading"]["pointValue"], 5)
        self.assertEqual(
            question["grading"]["correctAnswers"]["answers"], [{"value": "İki"}]
        )
        self.assertIn("Çünkü iki", question["grading"]["whenRight"]["text"])
        self.assertIn("Doğru cevap: B", question["grading"]["whenWrong"]["text"])

        second = requests[1]["createItem"]["item"]["questionItem"]["question"]
        self.assertEqual(second["choiceQuestion"]["type"], "CHECKBOX")
        self.assertEqual(
            second["grading"]["correctAnswers"]["answers"],
            [{"value": "X"}, {"value": "Z"}],
        )
        self.assertEqual(second["grading"]["pointValue"], 10)

        self.assertEqual(result["form_id"], "form-123")
        self.assertEqual(result["responder_uri"], "https://docs.google.com/forms/d/e/abc/viewform")
        self.assertEqual(
            result["edit_uri"], "https://docs.google.com/forms/d/form-123/edit"
        )
        self.assertEqual(result["warning"], "")

        self.assertEqual(len(self.permissions.calls), 1)
        self.assertEqual(self.permissions.calls[0]["body"], {"type": "anyone", "role": "reader"})

        self.assertFalse(question["choiceQuestion"]["shuffle"])
        self.assertEqual(
            self.forms_methods.publish_calls,
            [
                {
                    "formId": "form-123",
                    "body": {
                        "publishSettings": {
                            "publishState": {"isPublished": True, "isAcceptingResponses": True}
                        }
                    },
                }
            ],
        )

    def test_shuffle_options(self):
        forms_client.create_quiz("Test", "", self._questions(), public_link=False, shuffle_options=True)
        requests = self.forms_methods.batches[1]["body"]["requests"]
        for request in requests:
            choice = request["createItem"]["item"]["questionItem"]["question"]["choiceQuestion"]
            self.assertTrue(choice["shuffle"])

    def test_short_answer_payload(self):
        questions = parse_test("1. Başkent?\nCevap: Ankara | ankara\nAçıklama: Başkent Ankara.\n").questions
        forms_client.create_quiz("Test", "", questions, public_link=False)

        question = self.forms_methods.batches[1]["body"]["requests"][0]["createItem"]["item"][
            "questionItem"
        ]["question"]
        self.assertEqual(question["textQuestion"], {"paragraph": False})
        self.assertNotIn("choiceQuestion", question)
        self.assertEqual(
            question["grading"]["correctAnswers"]["answers"], [{"value": "Ankara"}, {"value": "ankara"}]
        )
        # whenRight/whenWrong yalnızca çoktan seçmelide geçerli; kısa cevapta genel geri bildirim.
        self.assertNotIn("whenRight", question["grading"])
        self.assertIn("Başkent Ankara", question["grading"]["generalFeedback"]["text"])

    def test_publish_failure_becomes_warning(self):
        from googleapiclient.errors import HttpError

        response = mock.Mock(status=400, reason="Bad Request")
        error = HttpError(response, b'{"error": {"message": "nope"}}')
        with mock.patch.object(self.forms_methods, "setPublishSettings", side_effect=error):
            result = forms_client.create_quiz("Test", "", self._questions(), public_link=False)

        self.assertEqual(result["form_id"], "form-123")
        self.assertIn("Yayınla", result["warning"])

    def test_public_link_disabled(self):
        forms_client.create_quiz("Test", "", self._questions(), public_link=False)
        self.assertEqual(self.permissions.calls, [])

    def test_share_failure_becomes_warning(self):
        with mock.patch.object(self.permissions, "create", side_effect=RuntimeError("boom")):
            result = forms_client.create_quiz("Test", "", self._questions(), public_link=True)

        self.assertTrue(result["warning"])
        self.assertIn("paylaşım", result["warning"].lower())

    def test_missing_drive_scope_skips_sharing(self):
        class FormsOnlyCredentials:
            scopes = [forms_client.FORMS_SCOPE]

        with mock.patch.object(
            forms_client, "load_credentials", return_value=FormsOnlyCredentials()
        ):
            result = forms_client.create_quiz(
                "Test", "", self._questions(), public_link=True
            )

        self.assertEqual(self.permissions.calls, [])
        self.assertIn("Drive izni", result["warning"])

    def test_requires_authorization(self):
        with mock.patch.object(forms_client, "load_credentials", return_value=None):
            with self.assertRaises(forms_client.AuthError):
                forms_client.create_quiz("Test", "", self._questions())

    def test_many_questions_are_sent_in_chunks(self):
        questions = [
            Question(
                text=f"Soru {index}",
                options=[Option("A", "Bir"), Option("B", "İki")],
                correct=["A"],
                points=1,
            )
            for index in range(60)
        ]

        forms_client.create_quiz("Uzun test", "", questions, public_link=False)

        self.assertEqual(len(self.forms_methods.batches), 3)
        self.assertEqual(len(self.forms_methods.batches[1]["body"]["requests"]), 50)
        self.assertEqual(len(self.forms_methods.batches[2]["body"]["requests"]), 10)
        self.assertEqual(
            self.forms_methods.batches[2]["body"]["requests"][0]["createItem"]["location"][
                "index"
            ],
            50,
        )


class ExportResponsesTest(unittest.TestCase):
    def setUp(self):
        self.forms_methods = FakeFormsMethods()
        self.forms_methods.form_items = [
            {"title": "Başkent?", "questionItem": {"question": {"questionId": "q1"}}},
            {"title": "Görsel", "imageItem": {}},
            {"title": "Renkler?", "questionItem": {"question": {"questionId": "q2"}}},
        ]
        self.forms_methods._responses = FakeResponses(
            [
                {
                    "responses": [
                        {
                            "lastSubmittedTime": "2026-12-13T10:00:00Z",
                            "respondentEmail": "ogrenci@example.com",
                            "totalScore": 10,
                            "answers": {
                                "q1": {"textAnswers": {"answers": [{"value": "=HYPERLINK(\"x\")"}]}},
                                "q2": {"textAnswers": {"answers": [{"value": "Kırmızı"}, {"value": "Mavi"}]}},
                            },
                        }
                    ],
                    "nextPageToken": "sayfa-2",
                },
                {"responses": [{"lastSubmittedTime": "2026-12-14T10:00:00Z", "answers": {}}]},
            ]
        )

        class Creds:
            granted_scopes = [forms_client.FORMS_SCOPE, forms_client.RESPONSES_SCOPE]

        self.patches = [
            mock.patch.object(forms_client, "load_credentials", return_value=Creds()),
            mock.patch.object(
                forms_client, "_service", return_value=FakeFormsResource(self.forms_methods)
            ),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()

    def test_csv_has_bom_semicolons_all_pages_and_no_formulas(self):
        filename, data = forms_client.export_responses_csv("form-1234567890")

        self.assertTrue(data.startswith("﻿".encode("utf-8")))
        lines = data.decode("utf-8-sig").splitlines()
        self.assertEqual(lines[0], "Gönderim zamanı;E-posta;Toplam puan;Başkent?;Renkler?")
        self.assertEqual(len(lines), 3)
        self.assertIn("'=HYPERLINK", lines[1])
        self.assertIn("Kırmızı, Mavi", lines[1])
        self.assertEqual(self.forms_methods._responses.tokens, [None, "sayfa-2"])
        self.assertNotIn("/", filename)
        self.assertTrue(filename.endswith("sonuçlar.csv"))

    def test_missing_scope_raises_scope_error(self):
        class Creds:
            granted_scopes = [forms_client.FORMS_SCOPE]

        with mock.patch.object(forms_client, "load_credentials", return_value=Creds()):
            with self.assertRaises(forms_client.ScopeError) as context:
                forms_client.export_responses_csv("form-1234567890")
        self.assertEqual(context.exception.scope_name, "responses")

    def test_invalid_form_id(self):
        with self.assertRaises(forms_client.FormsError):
            forms_client.export_responses_csv("../../etc")


class TokenScopeTest(unittest.TestCase):
    def test_saved_token_keeps_granted_scopes_and_authorize_keeps_optional_ones(self):
        import json
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            token_file = Path(tmp) / "token.json"
            credentials_file = Path(tmp) / "credentials.json"
            credentials_file.write_text(
                json.dumps({"installed": {"client_id": "id", "client_secret": "s",
                                          "auth_uri": "https://a", "token_uri": "https://t"}}),
                encoding="utf-8",
            )
            token_file.write_text(
                json.dumps({"scopes": [forms_client.FORMS_SCOPE, forms_client.RESPONSES_SCOPE]}),
                encoding="utf-8",
            )

            new_creds = mock.Mock()
            new_creds.to_json.return_value = json.dumps({"token": "t", "scopes": ["istenen"]})
            new_creds.granted_scopes = [forms_client.FORMS_SCOPE, forms_client.RESPONSES_SCOPE]
            flow = mock.Mock()
            flow.run_local_server.return_value = new_creds

            with (
                mock.patch.object(forms_client, "TOKEN_FILE", token_file),
                mock.patch.object(forms_client, "CREDENTIALS_FILE", credentials_file),
                mock.patch.object(
                    forms_client.InstalledAppFlow, "from_client_config", return_value=flow
                ) as from_config,
            ):
                forms_client.authorize()

            requested = from_config.call_args.args[1]
            self.assertIn(forms_client.RESPONSES_SCOPE, requested)
            saved = json.loads(token_file.read_text(encoding="utf-8"))
            self.assertEqual(
                saved["scopes"], sorted([forms_client.FORMS_SCOPE, forms_client.RESPONSES_SCOPE])
            )

    def test_has_scope_prefers_granted_scopes(self):
        class Creds:
            scopes = [forms_client.FORMS_SCOPE, forms_client.DRIVE_SCOPE]
            granted_scopes = [forms_client.FORMS_SCOPE]

        self.assertFalse(forms_client.has_scope(Creds(), forms_client.DRIVE_SCOPE))
        self.assertTrue(forms_client.has_scope(Creds(), forms_client.FORMS_SCOPE))


class RequestValidationTest(unittest.TestCase):
    def test_invalid_points_are_rejected(self):
        question = Question(
            text="Soru?",
            options=[Option("A", "Bir"), Option("B", "İki")],
            correct=["A"],
            points=0,
        )
        with self.assertRaises(forms_client.FormsError):
            forms_client._questions_to_requests([question])


if __name__ == "__main__":
    unittest.main()
