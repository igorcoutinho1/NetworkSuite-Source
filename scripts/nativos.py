"""Relaciona as bibliotecas do PyInstaller à origem da compilação e confere o pacote final."""

import hashlib
import json
import platform
import re
import shutil
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.avisos import ROOT, inventory, system_notices, vendor_notices, write_notices

LIBRARY = re.compile(r"\.(?:pyd|dll|so(?:\.\d+)*)$", re.IGNORECASE)
RUNTIME = re.compile(r"(?:msvcp\d+|vcruntime\d+|api-ms-win-|ucrtbase)", re.IGNORECASE)
INDEX = "Bibliotecas nativas"
REVIEW = "Origem a confirmar"


def windows_binaries(entries):
    """O Qt usa Schannel. Preserve as bibliotecas TLS do próprio interpretador."""
    skip = {"libcrypto-3-x64.dll", "libssl-3-x64.dll"}
    python_dir = Path(sys.base_prefix).resolve()
    kept = []
    for dest, source, kind in entries:
        name = dest.replace("\\", "/").split("/")[-1].lower()
        if name == "qopensslbackend.dll":
            continue
        if name in skip and not Path(source).resolve().is_relative_to(python_dir):
            continue
        kept.append((dest, source, kind))
    return kept


def relative(name):
    name = name.replace("\\", "/")
    if not name or ":" in name or any(p in ("", ".", "..") for p in name.split("/")):
        raise ValueError("Caminho interno inválido.")
    if re.match(r"(?:lib)?readline[.]", name.split("/")[-1], re.IGNORECASE):
        raise ValueError("Readline não integra a distribuição gráfica.")
    return name


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def wheel_owners(packages):
    owners = {}
    for name, version, _ in packages:
        for entry in distribution(name).files or ():
            if LIBRARY.search(entry.name):
                owners[entry.locate().resolve()] = f"{name} {version}"
    return owners


def debian_owners(paths):
    """Consulta em lote o banco local. /lib e /usr/lib podem ser o mesmo diretório."""
    if not paths or sys.platform != "linux" or not shutil.which("dpkg-query"):
        return {}
    names = {str(p) for p in paths if str(p).startswith(("/usr/lib/", "/lib/"))}
    names.update(n[4:] for n in list(names) if n.startswith("/usr/lib/"))
    if not names:
        return {}
    result = subprocess.run(
        ["dpkg-query", "-S", *sorted(names)],
        text=True,
        capture_output=True,
        check=False,
        timeout=60,
    )
    # -S retorna 1 também quando apenas parte dos arquivos tem proprietário.
    if result.returncode not in (0, 1):
        raise RuntimeError("Não foi possível consultar o inventário do dpkg.")
    owners = {}
    for line in result.stdout.splitlines():
        pkg, _, path = line.partition(": ")
        if path in names and re.fullmatch(r"[a-z0-9.+-]+(?::[a-z0-9-]+)?", pkg):
            owners[Path(path).resolve()] = pkg
    if not owners:
        return {}
    data = subprocess.check_output(
        [
            "dpkg-query",
            "-W",
            "-f=${binary:Package}\t${Version}\\n",
            *sorted(set(owners.values())),
        ],
        text=True,
        timeout=60,
    )
    versions = dict(line.split("\t") for line in data.splitlines())
    return {
        path: (pkg.split(":")[0], versions[pkg] if pkg in versions else versions[pkg.split(":")[0]])
        for path, pkg in owners.items()
    }


def origin(src, wheels, system, docs):
    if src in system:
        pkg, version = system[src]
        key = f"Linux · {pkg} {version}"
        notice = Path("/usr/share/doc") / pkg / "copyright"
        if notice.is_file() and key not in docs:
            text = notice.read_text(encoding="utf-8", errors="replace").strip()
            if text:
                docs[key] = text
        return key
    if src in wheels:
        return wheels[src]
    if RUNTIME.match(src.name):
        return "Windows · Runtime"
    if src.is_relative_to(Path(sys.base_prefix).resolve()):
        return f"Python {platform.python_version()}"
    return REVIEW


def prepare(entries, output):
    packages = list(inventory())
    sources = {}
    for dest, source, kind in entries:
        if kind == "SYMLINK" or not LIBRARY.search(dest):
            continue
        name = relative(dest)
        if name in sources:
            raise ValueError(f"Biblioteca repetida: {name}")
        sources[name] = Path(source).resolve(strict=True)
    if not sources:
        raise ValueError("Nenhuma biblioteca encontrada na análise.")
    wheels = wheel_owners(packages)
    system = debian_owners(set(sources.values()) - wheels.keys())
    docs = {}
    if sys.platform == "win32":
        docs["Windows · Runtime"] = (
            "Arquivos de suporte do Windows e do Visual C++. Confira a procedência e os termos "
            "de cada DLL antes de redistribuir.\n"
            "https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files"
        )
    files = {}
    lines = [
        f"{len(sources)} bibliotecas e extensões desta compilação.",
        (
            "A origem indica o pacote que forneceu o arquivo. Componentes internos podem ter "
            "termos próprios. Consulte também as referências do Qt e os avisos por pacote.\n"
        ),
    ]
    for name, src in sorted(sources.items()):
        owner = origin(src, wheels, system, docs)
        files[name] = {"origem": owner, "sha256": digest(src)}
        lines.append(f"{name}  ·  {owner}")
    output.mkdir(parents=True, exist_ok=True)
    docs.update(vendor_notices(files))
    docs.update(system_notices(docs))
    write_notices(output / "avisos.json", packages, {INDEX: "\n".join(lines), **docs})
    (output / "bibliotecas.json").write_text(
        json.dumps(files, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def verify(archive, expected, notices):
    if not expected or INDEX not in notices:
        raise ValueError("Inventário ausente.")
    found = {}
    for raw, entry in archive.toc.items():
        if entry[-1] == "n" or not LIBRARY.search(raw):
            continue
        name = relative(raw)
        if name in found:
            raise ValueError("Entrada duplicada.")
        found[name] = hashlib.sha256(archive.extract(raw)).hexdigest()
    if set(found) != set(expected):
        raise ValueError(f"Lista de bibliotecas divergente: {sorted(set(found) ^ set(expected))}")
    for name, sha in found.items():
        if expected[name]["sha256"] != sha:
            raise ValueError(f"Conteúdo diferente após compilar: {name}")
    for title, text in vendor_notices(expected).items():
        if notices.get(title, "").replace("\r\n", "\n") != text:
            raise ValueError(f"Aviso ausente ou divergente: {title}")
    missing = sorted({f["origem"] for f in expected.values()} - notices.keys())
    return missing


def audit(exe, output):
    from PyInstaller.archive.readers import CArchiveReader

    archive = CArchiveReader(str(exe))
    files = json.loads((output / "bibliotecas.json").read_bytes())
    key = next(k for k in archive.toc if k.replace("\\", "/") == "assets/avisos.json")
    payload = archive.extract(key)
    if payload != (output / "avisos.json").read_bytes():
        raise ValueError("Avisos divergentes no pacote.")
    notices = json.loads(payload)
    missing = verify(archive, files, notices)
    report = {
        "arquivo": exe.name,
        "sha256": digest(exe),
        "sha256_avisos": hashlib.sha256(payload).hexdigest(),
        "entradas_avisos": len(notices),
        "origens_sem_entrada": missing,
        "bibliotecas": files,
    }
    (output / "inventario-nativo.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Inventário nativo · {len(files)} arquivos verificados · {len(notices)} avisos")
    if missing:
        print("Revisar origens sem entrada própria:", ", ".join(missing))
        if sys.platform == "win32" or (sys.platform == "linux" and shutil.which("dpkg-query")):
            raise ValueError("Há bibliotecas sem entrada no inventário da compilação.")


if __name__ == "__main__":
    audit(Path(sys.argv[1]), ROOT / "build")
