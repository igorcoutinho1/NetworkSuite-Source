"""Reúne os avisos dos pacotes instalados na compilação. Não consulta a rede."""

import hashlib
import json
import re
import platform
import sys
import sysconfig
from importlib.metadata import distribution
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.auditar_dependencias import ROOT, inventory

QT = {"PySide6-Essentials", "shiboken6"}


# Cópias dos textos originais. O processo de compilação não consulta os fornecedores.
VENDOR = (
    (
        re.compile(r"libicu(?:uc|data|i18n)\.so\.73"),
        "ICU 73 · Qt",
        "ICU-73.2.txt",
        "https://github.com/unicode-org/icu/blob/release-73-2/icu4c/LICENSE",
        "f3005e195ff74d8812cc1f182a1c446fab678d70a10e3dada497585befee5416",
    ),
    (
        re.compile(r"lib(?:crypto|ssl)-3\.dll", re.I),
        "OpenSSL 3 · Windows",
        "OpenSSL-3.5.10.txt",
        "https://github.com/openssl/openssl/blob/openssl-3.5.10/LICENSE.txt",
        "7d5450cb2d142651b8afa315b5f238efc805dad827d91ba367d8516bc9d49e7a",
    ),
)


def vendor_notices(files):
    names = {name.rsplit("/", 1)[-1] for name in files}
    result = {}
    for pattern, title, filename, source, checksum in VENDOR:
        matches = sorted(name for name in names if pattern.fullmatch(name))
        if not matches:
            continue
        path = ROOT / "scripts" / "licencas" / filename
        text = path.read_text(encoding="utf-8")
        if hashlib.sha256(text.encode()).hexdigest() != checksum:
            raise ValueError(f"Texto de licença divergente: {filename}")
        result[title] = f"{', '.join(matches)}\n{source}\n\n{text}"
    return result


def system_notices(docs, folder=Path("/usr/share/common-licenses")):
    """Inclui as licenças referenciadas pelo Ubuntu para consulta em outras distros."""
    referenced = set()
    for title, text in docs.items():
        if title.startswith("Linux · "):
            referenced.update(re.findall(r"/usr/share/common-licenses/([\w.+-]+)", text))
    result = {}
    for name in sorted({item.rstrip(".") for item in referenced}):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+-]*", name):
            continue
        path = (folder / name).resolve()
        if path.parent == folder.resolve() and path.is_file():
            result[f"Linux · Licença {name}"] = path.read_text(encoding="utf-8")
    return result


def wheel_notices(package):
    docs = []
    for entry in sorted(package.files or [], key=str):
        if not entry.parts[0].endswith(".dist-info") or ".." in entry.parts:
            continue
        if not any(
            term in entry.name.lower() for term in ("license", "licence", "notice", "copying", "authors")
        ):
            continue
        content = entry.read_text(encoding="utf-8")
        docs.append(entry.name + "\n\n" + content)
    return "\n\n".join(docs)


def collect(packages):
    license_dir = ROOT / "assets" / "licenses"
    result = {
        "Qt · licenças": (
            "A suíte usa Qt 6 via PySide6 e Shiboken. Os textos abaixo acompanham a distribuição.\n"
            "https://doc.qt.io/qtforpython-6/licenses.html\n"
            "https://doc.qt.io/qt-6/licenses-used-in-qt.html\n"
            "https://download.qt.io/official_releases/QtForPython/\n\n"
            + "\n\n".join(
                (license_dir / name).read_text(encoding="utf-8")
                for name in ("LGPL-3.0.txt", "GPL-3.0.txt")
            )
        )
    }
    candidates = (
        Path(sys.base_prefix) / "LICENSE.txt",
        Path(sysconfig.get_path("stdlib")) / "LICENSE.txt",
    )
    python_text = next((p.read_text(encoding="utf-8") for p in candidates if p.is_file()), "")
    result[f"Python {platform.python_version()}"] = (
        "https://docs.python.org/3/license.html\n\n" + python_text
    )
    for name, version, declared in packages:
        docs = wheel_notices(distribution(name))
        if name in QT:
            docs = "Consulte também Qt · licenças.\n\n" + docs
        if not docs:
            print(f"Revisar {name} · texto da licença não encontrado nos metadados.")
            docs = (
                "A distribuição instalada não forneceu um texto separado. Consulte o projeto na origem."
            )
        result[f"{name} {version}"] = f"{declared}\nhttps://pypi.org/project/{name}/{version}/\n\n{docs}"
    return result


def write_notices(output, packages, native=None):
    content = collect(packages)
    if native:
        content.update(native)
    encoded = json.dumps(content, ensure_ascii=False).encode("utf-8")
    if len(encoded) > 4 * 1024 * 1024:
        raise ValueError("O inventário excede 4 MiB. Confira os arquivos da compilação.")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(encoded)
    print(f"Avisos de terceiros · {len(content)} entradas · {len(encoded)} bytes")


if __name__ == "__main__":
    write_notices(ROOT / "build" / "avisos.json", inventory())
