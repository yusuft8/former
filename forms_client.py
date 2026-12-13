"""Google Forms API istemcisi: OAuth, form oluşturma, paylaşım ve sonuçlar."""

from __future__ import annotations

import csv
import io
import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Iterable

from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

import storage
from parser import Question

# Kullanıcı onay ekranında bir izni (ör. Drive) kaldırırsa oauthlib varsayılan
# olarak hata fırlatır; bunun yerine verilen izinlerle devam edip eksik olanı
# ilgili özellikte bildiriyoruz.
os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")

CREDENTIALS_FILE = storage.DATA_DIR / "credentials.json"
TOKEN_FILE = storage.DATA_DIR / "token.json"
# Windows uygulamasına derleme sırasında gömülebilen varsayılan OAuth istemcisi.
BUNDLED_CREDENTIALS_FILE = storage.RESOURCE_DIR / "gomulu_istemci.json"

FORMS_SCOPE = "https://www.googleapis.com/auth/forms.body"
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"
RESPONSES_SCOPE = "https://www.googleapis.com/auth/forms.responses.readonly"
SCOPES = [FORMS_SCOPE, DRIVE_SCOPE]
# Yalnızca ilgili özellik ilk kullanıldığında istenen izinler.
OPTIONAL_SCOPES = {"responses": RESPONSES_SCOPE}

_FORM_ID_RE = re.compile(r"^[A-Za-z0-9_-]{10,200}$")


class AuthError(RuntimeError):
    """Google hesabı bağlı değil ya da yetki geçersiz."""


class ScopeError(AuthError):
    """Bağlantı var ama bu işlem için ek izin gerekiyor."""

    def __init__(self, message: str, scope_name: str):
        self.scope_name = scope_name
        super().__init__(message)


class FormsError(RuntimeError):
    """Google API tarafında oluşan hatalar."""

    def __init__(self, message: str, form_id: str | None = None):
        self.form_id = form_id
        super().__init__(message)


def client_file() -> Path | None:
    """Kullanıcının yüklediği istemciyi, yoksa exe'ye gömülü olanı döndürür."""
    for path in (CREDENTIALS_FILE, BUNDLED_CREDENTIALS_FILE):
        if path.is_file():
            return path
    return None


def credentials_uploaded() -> bool:
    return client_file() is not None


def has_scope(creds, scope: str) -> bool:
    """Token'da izin listesi yoksa (eski kayıtlar) izni var sayar; API hatası ayrıca yakalanır."""
    granted = getattr(creds, "granted_scopes", None) or getattr(creds, "scopes", None)
    return granted is None or scope in granted


def _save_token(creds: Credentials) -> None:
    """Token'ı, istenen değil gerçekten verilen izinlerle kaydeder.

    Yenileme sırasında kayıttaki izinler istenir; verilmemiş bir izni istemek
    yenilemeyi bozacağı için bu ayrım önemli.
    """
    data = json.loads(creds.to_json())
    if creds.granted_scopes:
        data["scopes"] = sorted(set(creds.granted_scopes))
    storage.write_json(TOKEN_FILE, data)


def load_credentials(allow_refresh: bool = True) -> Credentials | None:
    """token.json'dan geçerli kimlik bilgisini döndürür, yoksa None."""
    if not TOKEN_FILE.exists():
        return None

    try:
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE))
    except (OSError, ValueError, GoogleAuthError):
        return None

    if not has_scope(creds, FORMS_SCOPE):
        return None

    if creds.valid:
        return creds

    if creds.expired and creds.refresh_token and allow_refresh:
        try:
            creds.refresh(GoogleRequest())
        except Exception:  # noqa: BLE001 - ağ/Yetki hatasında oturumu geçersiz say
            return None
        _save_token(creds)
        return creds

    return None


def is_authorized() -> bool:
    return load_credentials() is not None


def authorize(extra_scopes: Iterable[str] = ()) -> Credentials:
    """Tarayıcıda Google onay akışını başlatır ve token'ı diske yazar.

    Eski token yalnızca yeni onay başarıyla alındığında üzerine yazılır.
    """
    source = client_file()
    if source is None:
        raise AuthError(
            "credentials.json bulunamadı. Google Cloud'da OAuth istemcisi oluşturup "
            "JSON dosyasını yüklemelisin."
        )

    try:
        data = json.loads(source.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AuthError(f"credentials.json okunamadı: {exc}") from exc

    if not isinstance(data, dict) or "installed" not in data:
        raise AuthError(
            "Bu bir 'Web uygulaması' istemcisi. OAuth istemcisi oluştururken "
            "uygulama türü olarak 'Masaüstü uygulaması' (Desktop app) seçmelisin."
        )

    # Daha önce verilmiş ek izinler yeniden bağlanırken kaybolmasın.
    previous = storage.read_json(TOKEN_FILE, {})
    previous_scopes = previous.get("scopes") if isinstance(previous, dict) else None
    scopes = list(SCOPES)
    for scope in [*extra_scopes, *(previous_scopes or [])]:
        if scope in OPTIONAL_SCOPES.values() and scope not in scopes:
            scopes.append(scope)

    flow = InstalledAppFlow.from_client_config(data, scopes)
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

    _save_token(creds)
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



def _question_body(question: Question, index: int, shuffle_options: bool) -> dict:
    point_value = int(round(float(question.points)))
    if point_value <= 0:
        raise FormsError(f"{index + 1}. soru için puan pozitif tam sayı olmalı.")

    explanation = _clip(question.explanation, 1500)

    if question.kind == "text":
        answers = [_clip(answer, 500) for answer in question.correct if answer.strip()]
        if not answers:
            raise FormsError(f"{index + 1}. soru için kabul edilen cevap bulunamadı.")
        # Kısa cevapta yalnızca genel geri bildirim verilebiliyor.
        feedback = f"Doğru cevap: {' / '.join(answers)}."
        if explanation:
            feedback = f"{feedback} {explanation}"
        return {
            "required": bool(question.required),
            "grading": {
                "pointValue": point_value,
                "correctAnswers": {"answers": [{"value": value} for value in answers]},
                "generalFeedback": {"text": _clip(feedback, 2000)},
            },
            "textQuestion": {"paragraph": False},
        }

    option_values = [_clip(option.text, 2000) for option in question.options]
    option_by_key = {option.key: _clip(option.text, 2000) for option in question.options}
    correct_values = [option_by_key[key] for key in question.correct if key in option_by_key]
    if not correct_values:
        raise FormsError(f"{index + 1}. soru için geçerli doğru cevap bulunamadı.")

    correct_label = ", ".join(question.correct)
    when_right = explanation or "Doğru cevap."
    when_wrong = f"Doğru cevap: {correct_label}."
    if explanation:
        when_wrong = f"{when_wrong} {explanation}"

    return {
        "required": bool(question.required),
        "grading": {
            "pointValue": point_value,
            "correctAnswers": {"answers": [{"value": value} for value in correct_values]},
            "whenRight": {"text": _clip(when_right, 2000)},
            "whenWrong": {"text": _clip(when_wrong, 2000)},
        },
        "choiceQuestion": {
            "type": "CHECKBOX" if len(correct_values) > 1 else "RADIO",
            "options": [{"value": value} for value in option_values],
            "shuffle": bool(shuffle_options),
        },
    }


def _questions_to_requests(questions: list[Question], shuffle_options: bool = False) -> list[dict]:
    requests: list[dict] = []
    for index, question in enumerate(questions):
        item = {
            "title": _clip(question.text, 4000),
            "questionItem": {"question": _question_body(question, index, shuffle_options)},
        }
        requests.append({"createItem": {"item": item, "location": {"index": index}}})
    return requests


def create_quiz(
    title: str,
    description: str,
    questions: list[Question],
    public_link: bool = True,
    shuffle_options: bool = False,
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
        item_requests = _questions_to_requests(questions, shuffle_options)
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

    warnings: list[str] = []

    # Google, API ile oluşturulan formlar için yayın ayarı sunuyor; formun
    # öğrencilere açık ve yanıt kabul eder olduğundan emin olmak için açıkça yayınla.
    try:
        forms.forms().setPublishSettings(
            formId=form_id,
            body={"publishSettings": {"publishState": {"isPublished": True, "isAcceptingResponses": True}}},
        ).execute()
    except HttpError as exc:
        warnings.append(
            "Form oluşturuldu ama yayın ayarı yapılamadı. Link açılmıyorsa formu düzenleme "
            f"ekranında 'Yayınla' düğmesine bas. ({_friendly_http_error(exc, 'Yayınlama')})"
        )

    try:
        form = forms.forms().get(formId=form_id).execute()
        responder_uri = form.get("responderUri", responder_uri)
    except HttpError:
        # Form zaten oluştu; sadece link tazeleme başarısız oldu.
        pass

    if public_link and not has_scope(creds, DRIVE_SCOPE):
        warnings.append(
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
            warnings.append(
                "Form oluşturuldu ancak otomatik paylaşım yapılamadı. "
                "Formu Drive üzerinden 'bağlantıya sahip olan herkes' olarak paylaşman gerekebilir. "
                f"({_friendly_http_error(exc, 'Paylaşım')})"
            )
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Form oluşturuldu ancak paylaşım ayarlanamadı: {exc}")

    return {
        "form_id": form_id,
        "responder_uri": responder_uri,
        "edit_uri": f"https://docs.google.com/forms/d/{form_id}/edit",
        "warning": " ".join(warnings),
    }


def valid_form_id(form_id: str) -> bool:
    return bool(_FORM_ID_RE.match(form_id or ""))


def _excel_safe(value) -> str:
    """Öğrencinin yazdığı '=HYPERLINK(...)' gibi metinler Excel'de formül olarak çalışmasın."""
    text = "" if value is None else str(value)
    if text[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def _local_time(value: str) -> str:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone().strftime("%d.%m.%Y %H:%M")
    except (AttributeError, ValueError):
        return value or ""


def export_responses_csv(form_id: str) -> tuple[str, bytes]:
    """Formun yanıtlarını Excel'in doğrudan açabileceği CSV olarak döndürür: (dosya adı, içerik).

    Türkçe Excel ';' ayırıcı bekler; UTF-8 BOM Türkçe karakterlerin doğru görünmesini sağlar.
    """
    if not valid_form_id(form_id):
        raise FormsError("Form kimliği geçersiz.")

    creds = load_credentials()
    if creds is None:
        raise AuthError("Google hesabı bağlı değil. Önce 'Google'a bağlan' adımını tamamla.")
    if not has_scope(creds, RESPONSES_SCOPE):
        raise ScopeError("Sonuçları okumak için Google'dan ek izin gerekiyor.", "responses")

    forms = _service("forms", "v1", creds)
    responses: list[dict] = []
    try:
        form = forms.forms().get(formId=form_id).execute()
        page_token = None
        while True:
            page = forms.forms().responses().list(formId=form_id, pageToken=page_token).execute()
            responses.extend(page.get("responses", []))
            page_token = page.get("nextPageToken")
            if not page_token:
                break
    except HttpError as exc:
        message = _friendly_http_error(exc, "Sonuçları alma")
        if getattr(exc.resp, "status", None) == 403 and "scope" in message.lower():
            raise ScopeError("Sonuçları okumak için Google'dan ek izin gerekiyor.", "responses") from exc
        if getattr(exc.resp, "status", None) == 404:
            raise FormsError("Form bulunamadı. Silinmiş ya da başka bir hesaba ait olabilir.") from exc
        raise FormsError(message) from exc

    columns: list[tuple[str, str]] = []
    for item in form.get("items", []):
        question_id = item.get("questionItem", {}).get("question", {}).get("questionId")
        if question_id:
            columns.append((question_id, item.get("title", "")))

    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerow(["Gönderim zamanı", "E-posta", "Toplam puan", *(title for _, title in columns)])

    responses.sort(key=lambda item: item.get("lastSubmittedTime") or item.get("createTime") or "")
    for response in responses:
        answers = response.get("answers", {})
        row = [
            _local_time(response.get("lastSubmittedTime") or response.get("createTime", "")),
            response.get("respondentEmail", ""),
            response.get("totalScore", ""),
        ]
        for question_id, _ in columns:
            values = answers.get(question_id, {}).get("textAnswers", {}).get("answers", [])
            row.append(", ".join(value.get("value", "") for value in values))
        writer.writerow([_excel_safe(cell) for cell in row])

    title = form.get("info", {}).get("title") or "form"
    safe_title = re.sub(r'[\\/:*?"<>|]+', " ", title).strip()[:80] or "form"
    return f"{safe_title} - sonuçlar.csv", buffer.getvalue().encode("utf-8-sig")
