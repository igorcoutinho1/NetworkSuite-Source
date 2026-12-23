"""Reúne os avisos dos pacotes instalados na compilação. Não consulta a rede."""

import json
import platform
import sys
import sysconfig
from importlib.metadata import distribution
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.auditar_dependencias import ROOT, inventory

QT = {"PySide6-Essentials", "shiboken6"}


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
