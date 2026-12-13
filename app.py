"""Test → Google Form yerel web uygulaması."""

from __future__ import annotations

import json
import math
import os
import socket
import threading
import webbrowser
from datetime import datetime
from urllib.parse import quote, urlparse

from flask import Flask, Response, jsonify, render_template, request

import ai_format
import forms_client
import importer
import storage
from parser import ParseError, format_test_text, parse_test, questions_from_payload

app = Flask(
    __name__,
    template_folder=str(storage.RESOURCE_DIR / "templates"),
    static_folder=str(storage.RESOURCE_DIR / "static"),
)
app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024
try:
    app.json.ensure_ascii = False
except AttributeError:  # Flask < 2.2
    app.config["JSON_AS_ASCII"] = False

MAX_TEXT = 300_000

# Google onay akışı tarayıcıda dakikalarca sürebilir; isteği bekletmemek için
# arka planda çalışır, arayüz /api/status ile durumu izler.
_auth_lock = threading.Lock()
_auth_state = {"pending": False, "error": ""}


@app.before_request
def _reject_cross_origin_writes():
    """Başka sitelerin localhost'a istek atmasını engeller."""
    if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
        return None
    origin = request.headers.get("Origin")
    if not origin:
        return None
    host = urlparse(origin).hostname
    if host in ("127.0.0.1", "localhost"):
        return None
    return jsonify({"error": "Çapraz kaynak isteği reddedildi."}), 403


def _read_points(data: dict) -> float:
    """Arayüzden gelen varsayılan puan; sayı değilse ya da NaN/sonsuzsa 10."""
    try:
        value = float(data.get("default_points", 10))
    except (TypeError, ValueError):
        return 10.0
    return value if math.isfinite(value) else 10.0


def _read_text(data: dict):
    text = data.get("text", "")
    if not isinstance(text, str):
        return None, (jsonify({"error": "Metin geçersiz."}), 400)
    if len(text) > MAX_TEXT:
        return None, (jsonify({"error": "Metin çok uzun (en fazla 300.000 karakter)."}), 400)
    return text, None


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/status")
def api_status():
    creds = forms_client.load_credentials()
    return jsonify(
        {
            "has_credentials": forms_client.credentials_uploaded(),
            "authorized": creds is not None,
            "auth_pending": _auth_state["pending"],
            "auth_error": _auth_state["error"],
            "can_read_responses": bool(
                creds and forms_client.has_scope(creds, forms_client.RESPONSES_SCOPE)
            ),
            "ai_available": ai_format.is_configured(),
        }
    )


@app.get("/api/sample")
def api_sample():
    try:
        text = (storage.RESOURCE_DIR / "ornek_test.txt").read_text(encoding="utf-8")
    except OSError:
        text = ""
    return jsonify({"text": text})


@app.post("/api/parse")
def api_parse():
    data = request.get_json(silent=True) or {}
    text, error = _read_text(data)
    if error:
        return error
    default_points = _read_points(data)

    try:
        parsed = parse_test(text, default_points)
        normalized_text = None
    except ParseError as first_error:
        # Dağınık yazım (satır içi seçenekler vb.) otomatik toparlanabildiyse
        # kullanıcıya hata göstermek yerine düzeltilmiş metni önizle.
        try:
            normalized_text = format_test_text(text, default_points)
            parsed = parse_test(normalized_text, default_points)
        except ParseError:
            return jsonify(
                {
                    "error": "Test ayrıştırılamadı.",
                    "errors": first_error.errors,
                    "ai_available": ai_format.is_configured(),
                }
            ), 400

    payload = parsed.to_dict()
    if normalized_text and normalized_text.strip() != text.strip():
        payload["normalized_text"] = normalized_text
    return jsonify(payload)


@app.post("/api/format")
def api_format():
    data = request.get_json(silent=True) or {}
    text, error = _read_text(data)
    if error:
        return error

    try:
        formatted = format_test_text(text, _read_points(data))
    except ParseError as exc:
        return jsonify(
            {
                "error": "Metin biçimlendirilemedi.",
                "errors": exc.errors,
                "ai_available": ai_format.is_configured(),
            }
        ), 400

    return jsonify({"text": formatted})


@app.post("/api/ai-format")
def api_ai_format():
    data = request.get_json(silent=True) or {}
    text, error = _read_text(data)
    if error:
        return error
    if not text.strip():
        return jsonify({"error": "Metin boş."}), 400
    if len(text) > ai_format.MAX_INPUT_CHARS:
        return jsonify({"error": "Metin yapay zekâ ile biçimlendirmek için çok uzun."}), 400

    try:
        formatted = ai_format.format_with_ai(text)
        # Yapay zekâ çıktısı da aynı ayrıştırıcıdan geçmeli; geçmezse kullanıcıya göster.
        parse_test(formatted, _read_points(data))
    except ai_format.AIFormatError as exc:
        return jsonify({"error": str(exc)}), 502
    except ParseError as exc:
        return jsonify(
            {"error": "Yapay zekâ çıktısı ayrıştırılamadı.", "errors": exc.errors, "text": formatted}
        ), 422
    return jsonify({"text": formatted})


@app.get("/api/settings")
def api_get_settings():
    return jsonify({"ai_configured": ai_format.is_configured(), "ai_model": ai_format.model_name()})


@app.post("/api/settings")
def api_save_settings():
    data = request.get_json(silent=True) or {}
    key = data.get("anthropic_api_key")
    if key is not None:
        if not isinstance(key, str) or len(key) > 300:
            return jsonify({"error": "API anahtarı geçersiz."}), 400
        storage.update_settings(anthropic_api_key=key.strip() or None)
    return jsonify({"ai_configured": ai_format.is_configured()})


@app.post("/api/import")
def api_import():
    upload = request.files.get("file")
    if upload is None:
        return jsonify({"error": "Dosya seçilmedi."}), 400
    try:
        text, warnings = importer.file_to_text(upload.filename or "", upload.read())
    except importer.FileImportError as exc:
        return jsonify({"error": str(exc)}), 400
    if not text.strip():
        return jsonify({"error": "Dosyada metin bulunamadı."}), 400
    if len(text) > MAX_TEXT:
        return jsonify({"error": "Dosyadaki metin çok uzun (en fazla 300.000 karakter)."}), 400
    return jsonify({"text": text, "warnings": warnings})


@app.post("/api/create")
def api_create():
    if not forms_client.is_authorized():
        return jsonify({"error": "Google hesabı bağlı değil.", "needs_auth": True}), 401

    data = request.get_json(silent=True) or {}
    title = data.get("title", "")
    description = data.get("description", "")
    questions = data.get("questions") or []

    if not isinstance(title, str) or not isinstance(description, str):
        return jsonify({"error": "Başlık veya açıklama geçersiz."}), 400
    if not isinstance(questions, list):
        return jsonify({"error": "Soru listesi geçersiz."}), 400

    try:
        parsed_questions = questions_from_payload(questions, _read_points(data))
        result = forms_client.create_quiz(
            title=title,
            description=description,
            questions=parsed_questions,
            public_link=bool(data.get("public_link", True)),
            shuffle_options=bool(data.get("shuffle_options", False)),
        )
    except ParseError as exc:
        return jsonify({"error": "Sorular geçersiz.", "errors": exc.errors}), 400
    except forms_client.AuthError as exc:
        return jsonify({"error": str(exc), "needs_auth": True}), 401
    except forms_client.FormsError as exc:
        payload = {"error": str(exc)}
        if exc.form_id:
            payload["form_id"] = exc.form_id
            payload["edit_uri"] = f"https://docs.google.com/forms/d/{exc.form_id}/edit"
        return jsonify(payload), 502

    try:
        storage.add_history(
            {
                "form_id": result["form_id"],
                "title": title.strip() or "Google Form Testi",
                "created_at": datetime.now().isoformat(timespec="seconds"),
                "question_count": len(parsed_questions),
                "total_points": int(sum(question.points for question in parsed_questions)),
                "responder_uri": result["responder_uri"],
                "edit_uri": result["edit_uri"],
            }
        )
    except OSError:
        # Geçmiş yazılamadı diye oluşan formu hata olarak göstermeyelim.
        pass

    return jsonify(result)


@app.get("/api/history")
def api_history():
    return jsonify({"items": storage.load_history()})


@app.post("/api/history/remove")
def api_history_remove():
    data = request.get_json(silent=True) or {}
    form_id = data.get("form_id")
    if not isinstance(form_id, str) or not forms_client.valid_form_id(form_id):
        return jsonify({"error": "Form kimliği geçersiz."}), 400
    if not storage.remove_history(form_id):
        return jsonify({"error": "Kayıt bulunamadı."}), 404
    return jsonify({"ok": True})


@app.get("/api/responses/<form_id>")
def api_responses(form_id: str):
    try:
        filename, content = forms_client.export_responses_csv(form_id)
    except forms_client.ScopeError as exc:
        return jsonify({"error": str(exc), "needs_scope": exc.scope_name}), 403
    except forms_client.AuthError as exc:
        return jsonify({"error": str(exc), "needs_auth": True}), 401
    except forms_client.FormsError as exc:
        return jsonify({"error": str(exc)}), 502

    ascii_name = "".join(char if char.isascii() and char.isalnum() else "_" for char in filename)
    return Response(
        content,
        mimetype="text/csv",
        headers={
            "Content-Disposition": (
                f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"
            )
        },
    )


@app.post("/api/credentials")
def api_credentials():
    upload = request.files.get("file")
    if upload is None:
        return jsonify({"error": "Dosya seçilmedi."}), 400

    raw = upload.read()
    if len(raw) > 1_000_000:
        return jsonify({"error": "Dosya çok büyük."}), 400

    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return jsonify({"error": "Dosya geçerli bir JSON değil. İndirdiğin OAuth JSON dosyasını seç."}), 400

    if not isinstance(data, dict):
        return jsonify({"error": "JSON içeriği beklenen formatta değil."}), 400

    if "installed" not in data:
        if "web" in data:
            return (
                jsonify(
                    {
                        "error": "Bu bir 'Web uygulaması' istemcisi. OAuth istemcisi oluştururken "
                        "uygulama türü olarak 'Masaüstü uygulaması' (Desktop app) seçmelisin."
                    }
                ),
                400,
            )
        return jsonify({"error": "Bu dosya bir Google OAuth istemci JSON'u değil."}), 400

    storage.write_json(forms_client.CREDENTIALS_FILE, data)

    # İstemci değiştiyse eski token geçersizdir.
    if forms_client.TOKEN_FILE.exists():
        forms_client.TOKEN_FILE.unlink()

    return jsonify({"ok": True})


def _run_auth(extra_scopes: list[str]) -> None:
    try:
        forms_client.authorize(extra_scopes)
        _auth_state["error"] = ""
    except forms_client.AuthError as exc:
        _auth_state["error"] = str(exc)
    except Exception as exc:  # noqa: BLE001 - arayüze tek mesaj göstermek için
        _auth_state["error"] = f"Google bağlantısı kurulamadı: {exc}"
    finally:
        _auth_state["pending"] = False
        _auth_lock.release()


@app.post("/api/auth/start")
def api_auth_start():
    if not forms_client.credentials_uploaded():
        return jsonify({"error": "Önce OAuth istemci dosyasını (credentials.json) yükle."}), 400

    data = request.get_json(silent=True) or {}
    names = data.get("scopes") if isinstance(data.get("scopes"), list) else []
    extra = [forms_client.OPTIONAL_SCOPES[name] for name in names if name in forms_client.OPTIONAL_SCOPES]

    if not _auth_lock.acquire(blocking=False):
        return jsonify({"error": "Google onayı zaten bekleniyor. Tarayıcıda açılan sekmeyi tamamla."}), 409

    _auth_state.update(pending=True, error="")
    threading.Thread(target=_run_auth, args=(extra,), daemon=True).start()
    return jsonify({"started": True}), 202


@app.errorhandler(413)
def too_large(_error):
    return jsonify({"error": "Gönderilen veri çok büyük."}), 413


@app.errorhandler(404)
def not_found(error):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Uç nokta bulunamadı."}), 404
    return error


def pick_port(preferred: int = 5000) -> int:
    for port in range(preferred, preferred + 25):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    return preferred


def _open_browser(url: str) -> None:
    try:
        webbrowser.open(url)
    except Exception:  # noqa: BLE001
        pass


if __name__ == "__main__":
    storage.migrate_legacy_files()
    port = int(os.environ.get("PORT", "0")) or pick_port()
    url = f"http://127.0.0.1:{port}"
    print()
    print("  Test -> Google Form")
    print(f"  Tarayici: {url}")
    print("  Kapatmak icin Ctrl+C")
    print()
    if os.environ.get("NO_BROWSER") != "1":
        threading.Timer(1.2, _open_browser, args=(url,)).start()
    app.run(host="127.0.0.1", port=port, debug=False, threaded=True)
