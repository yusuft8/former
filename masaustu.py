"""Windows masaüstü uygulaması: Flask sunucusunu arka planda çalıştırıp
arayüzü kendi penceresinde (Edge WebView2) açar.

    python masaustu.py               # pencereyi aç
    python masaustu.py --selftest X  # paket içeriğini denetle, sonucu X dosyasına yaz
"""

from __future__ import annotations

import os
import sys
import threading
import traceback
from pathlib import Path

import storage


def selftest() -> list[str]:
    """Paketlenmiş exe'de eksik dosya ya da modül var mı diye bakar."""
    problems: list[str] = []
    for relative in ("templates/index.html", "static/app.js", "static/style.css", "ornek_test.txt"):
        if not (storage.RESOURCE_DIR / relative).is_file():
            problems.append(f"eksik dosya: {relative}")

    try:
        from googleapiclient.discovery_cache import get_static_doc

        for name, version in (("forms", "v1"), ("drive", "v3")):
            if not get_static_doc(name, version):
                problems.append(f"Google API tanımı yok: {name} {version}")
    except Exception as exc:  # noqa: BLE001
        problems.append(f"googleapiclient yüklenemedi: {exc}")

    try:
        from app import app

        client = app.test_client()
        sample = client.get("/api/sample").get_json()
        parsed = client.post("/api/parse", json={"text": sample["text"]})
        if parsed.status_code != 200 or not parsed.get_json().get("questions"):
            problems.append(f"örnek test ayrıştırılamadı: {parsed.get_data(as_text=True)[:200]}")
        if client.get("/").status_code != 200:
            problems.append("ana sayfa açılmadı")
    except Exception:  # noqa: BLE001
        problems.append("uygulama başlatılamadı:\n" + traceback.format_exc())

    try:
        import webview  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        problems.append(f"pywebview yüklenemedi: {exc}")
    return problems


def main() -> int:
    if len(sys.argv) >= 2 and sys.argv[1] == "--selftest":
        problems = selftest()
        report = "\n".join(problems) if problems else "OK"
        if len(sys.argv) >= 3:
            Path(sys.argv[2]).write_text(report + "\n", encoding="utf-8")
        elif sys.stdout:  # --windowed exe'de stdout yoktur
            print(report)
        return 1 if problems else 0

    import webview
    from werkzeug.serving import make_server

    from app import app, pick_port

    storage.migrate_legacy_files()
    port = int(os.environ.get("FORMER_PORT", "0")) or pick_port()
    server = make_server("127.0.0.1", port, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    # Excel dosyası indirmesine izin ver (kaydetme penceresi açılır);
    # form linkleri sistem tarayıcısında açılır.
    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True

    webview.create_window(
        "Former — Test → Google Form",
        f"http://127.0.0.1:{port}/",
        width=1280,
        height=860,
        min_size=(380, 560),
    )
    try:
        # private_mode=False: taslak (localStorage) uygulama kapanınca da korunur.
        webview.start(private_mode=False, storage_path=str(storage.DATA_DIR / "webview"))
    finally:
        server.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
