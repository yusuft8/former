"""Google Forms API istemcisi: OAuth, form oluşturma ve paylaşım."""

from __future__ import annotations

import json
from pathlib import Path

from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from parser import Question

BASE_DIR = Path(__file__).resolve().parent
CREDENTIALS_FILE = BASE_DIR / "credentials.json"
TOKEN_FILE = BASE_DIR / "token.json"

FORMS_SCOPE = "https://www.googleapis.com/auth/forms.body"
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"
SCOPES = [FORMS_SCOPE, DRIVE_SCOPE]
REQUIRED_SCOPES = [FORMS_SCOPE]


class AuthError(RuntimeError):
    """Google hesabı bağlı değil ya da yetki geçersiz."""


class FormsError(RuntimeError):
    """Google API tarafında oluşan hatalar."""

    def __init__(self, message: str, form_id: str | None = None):
        self.form_id = form_id
        super().__init__(message)


def credentials_uploaded() -> bool:
    return CREDENTIALS_FILE.exists()


def _has_required_scopes(creds: Credentials) -> bool:
    granted = getattr(creds, "scopes", None)
    if granted is None:
        return True
    return set(REQUIRED_SCOPES).issubset(set(granted))


def _has_drive_scope(creds: Credentials) -> bool:
    granted = getattr(creds, "scopes", None)
    if granted is None:
        return True
    return DRIVE_SCOPE in granted


def load_credentials(allow_refresh: bool = True) -> Credentials | None:
    """token.json'dan geçerli kimlik bilgisini döndürür, yoksa None."""
    if not TOKEN_FILE.exists():
        return None

    try:
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    except (ValueError, json.JSONDecodeError):
        return None
    except GoogleAuthError:
        return None

    if not _has_required_scopes(creds):
        return None

    if creds.valid:
        return creds

    if creds.expired and creds.refresh_token and allow_refresh:
        try:
            creds.refresh(GoogleRequest())
        except Exception:  # noqa: BLE001 - ağ/Yetki hatasında oturumu geçersiz say
            return None
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
        return creds

    return None


def is_authorized() -> bool:
    return load_credentials() is not None


def authorize() -> Credentials:
    """Tarayıcıda Google onay akışını başlatır ve token'ı diske yazar."""
    if not credentials_uploaded():
        raise AuthError(
            "credentials.json bulunamadı. Google Cloud'da OAuth istemcisi oluşturup "
            "JSON dosyasını yüklemelisin."
        )

    try:
        data = json.loads(CREDENTIALS_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AuthError(f"credentials.json okunamadı: {exc}") from exc

    if "installed" not in data:
        raise AuthError(
            "Bu bir 'Web uygulaması' istemcisi. OAuth istemcisi oluştururken "
            "uygulama türü olarak 'Masaüstü uygulaması' (Desktop app) seçmelisin."
        )

    flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
    try:
        creds = flow.run_local_server(
            port=0,
            open_browser=True,
            access_type="offline",
            prompt="consent",
            authorization_prompt_message=None,
            success_message="Bağlantı tamamlandı. Bu sekmeyi kapatabilirsin.",
            timeout_seconds=180,
        )
    except Exception as exc:  # noqa: BLE001 - kullanıcıya tek mesaj göstermek için
        raise AuthError(f"Google bağlantısı kurulamadı: {exc}") from exc

    TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    return creds


def _service(name: str, version: str, creds: Credentials):
    return build(name, version, credentials=creds, cache_discovery=False)


def _clip(value: str, limit: int) -> str:
    value = value or ""
    return value if len(value) <= limit else value[: limit - 1].rstrip() + "…"


def _friendly_http_error(exc: HttpError, action: str) -> str:
    status = getattr(exc.resp, "status", None)
    message = ""
    try:
        payload = json.loads(exc.content.decode("utf-8"))
        message = payload.get("error", {}).get("message", "")
    except (ValueError, AttributeError):
        message = str(exc)

    lowered = message.lower()
    if "has not been used in project" in lowered or "is disabled" in lowered:
        return (
            f"{action} başarısız: Google API projen etkin değil. Cloud Console'da "
            "'Google Forms API' ve 'Google Drive API' servislerini etkinleştir. "
            f"(Ayrıntı: {message})"
        )
    if "insufficient" in lowered and "scope" in lowered:
        return (
            "Yetkiler eksik. Arayüzden 'Yeniden bağlan' ile Google hesabını tekrar bağla. "
            f"(Ayrıntı: {message})"
        )
    if status == 401:
        return f"{action} başarısız: Google oturumun geçersiz. Yeniden bağlan. (Ayrıntı: {message})"
    if status == 429:
        return f"{action} başarısız: Google API kotası aşıldı. Birkaç dakika sonra dene. (Ayrıntı: {message})"
    if status == 403:
        return f"{action} başarısız: Bu işlem için yetkin yok. (Ayrıntı: {message})"
    return f"{action} başarısız: {message or exc}"


def _questions_to_requests(questions: list[Question]) -> list[dict]:
    requests: list[dict] = []

    for index, question in enumerate(questions):
        option_values = [_clip(option.text, 2000) for option in question.options]
        option_by_key = {
            option.key: _clip(option.text, 2000) for option in question.options
        }
        correct_values = [option_by_key[key] for key in question.correct if key in option_by_key]
        if not correct_values:
            raise FormsError(f"{index + 1}. soru için geçerli doğru cevap bulunamadı.")

        point_value = int(round(float(question.points)))
        if point_value <= 0:
            raise FormsError(f"{index + 1}. soru için puan pozitif tam sayı olmalı.")

        explanation = _clip(question.explanation, 1500)
        correct_label = ", ".join(question.correct)
        when_right = explanation or "Doğru cevap."
        when_wrong = f"Doğru cevap: {correct_label}."
        if explanation:
            when_wrong = f"{when_wrong} {explanation}"

        item = {
            "title": _clip(question.text, 4000),
            "questionItem": {
                "question": {
                    "required": bool(question.required),
                    "grading": {
                        "pointValue": point_value,
                        "correctAnswers": {
                            "answers": [{"value": value} for value in correct_values],
                        },
                        "whenRight": {"text": _clip(when_right, 2000)},
                        "whenWrong": {"text": _clip(when_wrong, 2000)},
                    },
                    "choiceQuestion": {
                        "type": "CHECKBOX" if len(correct_values) > 1 else "RADIO",
                        "options": [{"value": value} for value in option_values],
                        "shuffle": False,
                    },
                }
            },
        }
        requests.append({"createItem": {"item": item, "location": {"index": index}}})

    return requests


def create_quiz(
    title: str,
    description: str,
    questions: list[Question],
    public_link: bool = True,
) -> dict:
    creds = load_credentials()
    if creds is None:
        raise AuthError("Google hesabı bağlı değil. Önce 'Google'a bağlan' adımını tamamla.")

    title = _clip(title.strip() or "Google Form Testi", 500)
    description = _clip(description.strip(), 4000)

    try:
        forms = _service("forms", "v1", creds)
        form = (
            forms.forms()
            .create(body={"info": {"title": title, "documentTitle": title}})
            .execute()
        )
    except HttpError as exc:
        raise FormsError(_friendly_http_error(exc, "Form oluşturma")) from exc

    form_id = form["formId"]
    responder_uri = form.get("responderUri", "")

    setup_requests: list[dict] = [
        {
            "updateSettings": {
                "settings": {"quizSettings": {"isQuiz": True}},
                "updateMask": "quizSettings.isQuiz",
            }
        }
    ]
    if description:
        setup_requests.append(
            {
                "updateFormInfo": {
                    "info": {"description": description},
                    "updateMask": "description",
                }
            }
        )

    try:
        # Quiz modu, sorular eklenmeden önce açılmalı.
        forms.forms().batchUpdate(
            formId=form_id, body={"requests": setup_requests}
        ).execute()

        # Form API'yi tek dev istekle zorlamamak için parçalar hâlinde ekle.
        item_requests = _questions_to_requests(questions)
        for start in range(0, len(item_requests), 50):
            forms.forms().batchUpdate(
                formId=form_id,
                body={"requests": item_requests[start : start + 50]},
            ).execute()
    except HttpError as exc:
        raise FormsError(
            _friendly_http_error(exc, "Soruları ekleme"),
            form_id=form_id,
        ) from exc
    except FormsError as exc:
        raise FormsError(str(exc), form_id=form_id) from exc

    try:
        form = forms.forms().get(formId=form_id).execute()
        responder_uri = form.get("responderUri", responder_uri)
    except HttpError:
        # Form zaten oluştu; sadece link tazeleme başarısız oldu.
        pass

    result = {
        "form_id": form_id,
        "responder_uri": responder_uri,
        "edit_uri": f"https://docs.google.com/forms/d/{form_id}/edit",
        "warning": "",
    }

    if public_link and not _has_drive_scope(creds):
        result["warning"] = (
            "Form oluşturuldu ancak Drive izni verilmediği için otomatik paylaşım yapılamadı. "
            "Formu Drive üzerinden 'bağlantıya sahip olan herkes' olarak paylaşabilirsin."
        )
    elif public_link:
        try:
            drive = _service("drive", "v3", creds)
            drive.permissions().create(
                fileId=form_id,
                body={"type": "anyone", "role": "reader"},
                fields="id",
            ).execute()
        except HttpError as exc:
            result["warning"] = (
                "Form oluşturuldu ancak otomatik paylaşım yapılamadı. "
                "Formu Drive üzerinden 'bağlantıya sahip olan herkes' olarak paylaşman gerekebilir. "
                f"({_friendly_http_error(exc, 'Paylaşım')})"
            )
        except Exception as exc:  # noqa: BLE001
            result["warning"] = f"Form oluşturuldu ancak paylaşım ayarlanamadı: {exc}"

    return result
