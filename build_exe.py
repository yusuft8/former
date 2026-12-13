"""Former.exe'yi derler: python build_exe.py [--gomulu-istemci DOSYA]

--gomulu-istemci: Google Cloud'dan indirilen "Desktop app" OAuth istemcisi
(credentials.json) exe'nin içine gömülür. Böylece exe'yi verdiğin kişi Google
Cloud kurulumu yapmadan "Google'a bağlan" diyebilir. Google masaüstü istemcilerinin
anahtarını gizli saymaz, ama exe'yi kime verdiysen senin Cloud projeni kullanır:
proje "Testing" modundaysa o kişiyi test kullanıcısı olarak eklemen gerekir.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"


def make_icon(path: Path) -> None:
    from PIL import Image, ImageDraw

    size = 256
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((8, 8, size - 8, size - 8), radius=56, fill=(67, 56, 202, 255))
    # sayfa
    draw.rounded_rectangle((76, 52, 180, 204), radius=12, outline="white", width=12)
    # onay işareti
    draw.line((100, 132, 122, 156, 160, 108), fill="white", width=14, joint="curve")
    image.save(path, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


def check_client(path: Path) -> None:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if "installed" not in data:
        sys.exit(f"{path} bir 'Desktop app' istemcisi değil. Google Cloud'da Desktop app türü oluştur.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--gomulu-istemci", type=Path, help="exe'ye gömülecek credentials.json")
    args = parser.parse_args()

    BUILD.mkdir(exist_ok=True)
    icon = BUILD / "former.ico"
    make_icon(icon)

    sep = ";"  # Windows'ta --add-data ayırıcısı
    command = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", "Former",
        "--icon", str(icon),
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(BUILD / "pyinstaller"),
        "--specpath", str(BUILD),
        "--add-data", f"{ROOT / 'templates'}{sep}templates",
        "--add-data", f"{ROOT / 'static'}{sep}static",
        "--add-data", f"{ROOT / 'ornek_test.txt'}{sep}.",
        "--collect-data", "googleapiclient",
        "--hidden-import", "anthropic",
    ]

    if args.gomulu_istemci:
        check_client(args.gomulu_istemci)
        embedded = BUILD / "gomulu_istemci.json"
        shutil.copyfile(args.gomulu_istemci, embedded)
        command += ["--add-data", f"{embedded}{sep}."]
        print(f"Not: {args.gomulu_istemci.name} exe'ye gömülüyor. Exe'yi yalnızca güvendiğin kişilerle paylaş.")

    command.append(str(ROOT / "masaustu.py"))
    subprocess.run(command, check=True, cwd=ROOT)

    exe = ROOT / "dist" / "Former.exe"
    report = BUILD / "selftest.txt"
    result = subprocess.run([str(exe), "--selftest", str(report)], timeout=180)
    print(report.read_text(encoding="utf-8").strip() if report.exists() else "selftest raporu yok")
    if result.returncode != 0:
        sys.exit("Selftest başarısız.")
    print(f"Hazır: {exe}")


if __name__ == "__main__":
    main()
