"""Test → Google Form yerel web uygulaması."""

from __future__ import annotations

import json
import os
import socket
import threading
import webbrowser
from pathlib import Path
from urllib.parse import urlparse

from flask import Flask, jsonify, render_template, request

import forms_client
from parser import ParseError, format_test_text, parse_test, questions_from_payload

BASE_DIR = Path(__file__).resolve().parent

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024
try:
    app.json.ensure_ascii = False
except AttributeError:  # Flask < 2.2
    app.config["JSON_AS_ASCII"] = False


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


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/status")
def api_status():
    return jsonify(
        {
            "has_credentials": forms_client.credentials_uploaded(),
            "authorized": forms_client.is_authorized(),
        }
    )


@app.get("/api/sample")
def api_sample():
    sample_file = BASE_DIR / "ornek_test.txt"
    try:
        text = sample_file.read_text(encoding="utf-8")
    except OSError:
        text = ""
    return jsonify({"text": text})


@app.post("/api/parse")
def api_parse():
    data = request.get_json(silent=True) or {}
    text = data.get("text", "")
    if not isinstance(text, str):
        return jsonify({"error": "Metin geçersiz."}), 400
    if len(text) > 300_000:
        return jsonify({"error": "Metin çok uzun (en fazla 300.000 karakter)."}), 400

    try:
        default_points = float(data.get("default_points", 10))
    except (TypeError, ValueError):
        default_points = 10.0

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
                {"error": "Test ayrıştırılamadı.", "errors": first_error.errors}
            ), 400

    payload = parsed.to_dict()
    if normalized_text and normalized_text.strip() != text.strip():
        payload["normalized_text"] = normalized_text
    return jsonify(payload)


@app.post("/api/format")
def api_format():
    data = request.get_json(silent=True) or {}
    text = data.get("text", "")
    if not isinstance(text, str):
        return jsonify({"error": "Metin geçersiz."}), 400
    if len(text) > 300_000:
        return jsonify({"error": "Metin çok uzun (en fazla 300.000 karakter)."}), 400

    try:
        default_points = float(data.get("default_points", 10))
    except (TypeError, ValueError):
        default_points = 10.0

    try:
        formatted = format_test_text(text, default_points)
    except ParseError as exc:
        return jsonify({"error": "Metin biçimlendirilemedi.", "errors": exc.errors}), 400

    return jsonify({"text": formatted})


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
        default_points = float(data.get("default_points", 10))
    except (TypeError, ValueError):
        default_points = 10.0

    try:
        parsed_questions = questions_from_payload(questions, default_points)
        result = forms_client.create_quiz(
            title=title,
            description=description,
            questions=parsed_questions,
            public_link=bool(data.get("public_link", True)),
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

    return jsonify(result)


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

    forms_client.CREDENTIALS_FILE.write_text(
        json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # İstemci değiştiyse eski token geçersizdir.
    if forms_client.TOKEN_FILE.exists():
        forms_client.TOKEN_FILE.unlink()

    return jsonify({"ok": True})


@app.get("/auth/start")
def auth_start():
    try:
        forms_client.authorize()
    except forms_client.AuthError as exc:
        return render_template("auth_result.html", ok=False, message=str(exc)), 400
    except Exception as exc:  # noqa: BLE001
        return render_template("auth_result.html", ok=False, message=str(exc)), 500

    return render_template("auth_result.html", ok=True, message="Google hesabı bağlandı.")


@app.errorhandler(413)
def too_large(_error):
    return jsonify({"error": "Gönderilen veri çok büyük."}), 413


@app.errorhandler(404)
def not_found(error):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Uç nokta bulunamadı."}), 404
    return error


def _pick_port(preferred: int = 5000) -> int:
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
    port = int(os.environ.get("PORT", "0")) or _pick_port()
    url = f"http://127.0.0.1:{port}"
    print()
    print("  Test -> Google Form")
    print(f"  Tarayici: {url}")
    print("  Kapatmak icin Ctrl+C")
    print()
    if os.environ.get("NO_BROWSER") != "1":
        threading.Timer(1.2, _open_browser, args=(url,)).start()
    app.run(host="127.0.0.1", port=port, debug=False, threaded=True)
