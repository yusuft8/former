"""Uygulama kaynaklarının ve kullanıcı verisinin yerleri.

Kaynaklar (şablonlar, statik dosyalar, örnek test) kodla birlikte gelir;
PyInstaller ile paketlenmiş exe'de her açılışta geçici bir klasöre açılır.
Kullanıcı verisi (Google bağlantısı, form geçmişi, ayarlar) bu yüzden
%APPDATA%\\Former altında tutulur; exe kapanıp açılınca kaybolmaz.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import threading
from pathlib import Path

SOURCE_DIR = Path(__file__).resolve().parent
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", SOURCE_DIR))
DATA_DIR = Path(
    os.environ.get("FORMER_DATA_DIR")
    or Path(os.environ.get("APPDATA") or Path.home()) / "Former"
)

HISTORY_FILE = DATA_DIR / "gecmis.json"
SETTINGS_FILE = DATA_DIR / "ayarlar.json"
MAX_HISTORY = 200

_lock = threading.Lock()


def migrate_legacy_files() -> None:
    """Eski sürümün proje klasöründe tuttuğu Google dosyalarını veri klasörüne kopyalar.

    Taşımak yerine kopyalar: bir şey ters giderse eski dosyalar yerinde kalır.
    """
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for name in ("credentials.json", "token.json"):
        old, new = SOURCE_DIR / name, DATA_DIR / name
        if old.is_file() and not new.exists():
            shutil.copy2(old, new)


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path: Path, data) -> None:
    """Önce geçici dosyaya yazar, sonra yerine koyar; yarım kalan yazım dosyayı bozmaz."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)


def load_history() -> list[dict]:
    data = read_json(HISTORY_FILE, [])
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, dict) and item.get("form_id")]


def add_history(entry: dict) -> None:
    with _lock:
        items = [item for item in load_history() if item["form_id"] != entry["form_id"]]
        items.insert(0, entry)
        write_json(HISTORY_FILE, items[:MAX_HISTORY])


def remove_history(form_id: str) -> bool:
    with _lock:
        items = load_history()
        kept = [item for item in items if item["form_id"] != form_id]
        if len(kept) == len(items):
            return False
        write_json(HISTORY_FILE, kept)
        return True


def load_settings() -> dict:
    data = read_json(SETTINGS_FILE, {})
    return data if isinstance(data, dict) else {}


def update_settings(**values) -> dict:
    with _lock:
        settings = load_settings()
        for key, value in values.items():
            if value is None:
                settings.pop(key, None)
            else:
                settings[key] = value
        write_json(SETTINGS_FILE, settings)
        return settings
