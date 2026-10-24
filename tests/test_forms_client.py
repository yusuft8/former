import unittest
from unittest import mock

import forms_client
from parser import Option, Question, parse_test


class FakeRequest:
    def __init__(self, result):
        self.result = result

    def execute(self):
        return self.result


class FakeFormsMethods:
    def __init__(self):
        self.created_body = None
        self.batches = []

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
