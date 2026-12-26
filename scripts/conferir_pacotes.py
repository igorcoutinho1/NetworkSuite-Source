"""Confere os dois artefatos da compilação e reúne avisos para revisão, sem executar os binários."""

import argparse
import hashlib
import json
import sys
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import nativos, release

WINDOWS, LINUX = release.PACKAGES
ELF = "NetworkDiagnosticSuite"
NOTICE_LIMIT = 4 * 1024 * 1024


def read_linux(package, destination):
    """Grava somente o executável em diretório temporário, sem extrair caminhos do tar."""
    sums = None
    seen = set()
    with tarfile.open(package, "r|gz") as archive:
        for member in archive:
            name = member.name
            if name not in (ELF, "SHA256SUMS") or name in seen or not member.isfile():
                raise ValueError("Membro duplicado ou inesperado no pacote Linux.")
            seen.add(name)
            limit = release.LIMIT if name == ELF else 128
            if member.sparse is not None or not 0 < member.size <= limit:
                raise ValueError("Tamanho ou formato inválido no pacote Linux.")
            stream = archive.extractfile(member)
            if name == ELF:
                with destination.open("xb") as target:
                    while chunk := stream.read(1024 * 1024):
                        target.write(chunk)
            else:
                sums = stream.read()
    if seen != {ELF, "SHA256SUMS"}:
        raise ValueError("Pacote Linux incompleto.")
    expected = f"{nativos.digest(destination)}  {ELF}\n".encode("ascii")
    if sums != expected:
        raise ValueError("O SHA-256 interno do Linux não confere.")


def verify_notices(notices, count):
    if (
        not isinstance(notices, dict)
        or len(notices) != count
        or not all(isinstance(item, str) and item.strip() for item in notices.values())
        or "Qt · licenças" not in notices
        or nativos.REVIEW in notices
    ):
        raise ValueError("Avisos incompletos ou origem a confirmar.")
    qt = notices["Qt · licenças"].replace("\r\n", "\n")
    for name in ("LGPL-3.0.txt", "GPL-3.0.txt"):
        original = (release.ROOT / "assets" / "licenses" / name).read_text(encoding="utf-8").strip()
        if not original or original not in qt:
            raise ValueError(f"Texto de licença ausente ou divergente: {name}")


def verify_inventory(exe, inventory):
    if inventory.is_symlink() or not 0 < inventory.stat().st_size <= NOTICE_LIMIT:
        raise ValueError("Inventário ausente ou inválido.")
    data = json.loads(inventory.read_bytes())
    if data["arquivo"] != exe.name or data["sha256"] != nativos.digest(exe):
        raise ValueError("O inventário pertence a outro executável.")
    from PyInstaller.archive.readers import CArchiveReader

    archive = CArchiveReader(str(exe))
    names = [k for k in archive.toc if k.replace("\\", "/") == "assets/avisos.json"]
    if len(names) != 1 or not 0 < archive.toc[names[0]][2] <= NOTICE_LIMIT:
        raise ValueError("Arquivo de avisos inválido.")
    payload = archive.extract(names[0])
    if hashlib.sha256(payload).hexdigest() != data["sha256_avisos"]:
        raise ValueError("Hash dos avisos divergente.")
    notices = json.loads(payload)
    verify_notices(notices, data["entradas_avisos"])
    files = data["bibliotecas"]
    if data["origens_sem_entrada"] != [] or nativos.verify(archive, files, notices):
        raise ValueError("Biblioteca sem aviso correspondente.")
    index = set(notices[nativos.INDEX].splitlines())
    for path, info in files.items():
        if f"{path}  ·  {info['origem']}" not in index:
            raise ValueError("A atribuição de uma biblioteca diverge do índice incorporado.")
    return data, notices


def review(folder, inventories, output):
    if folder.is_symlink() or {p.name for p in folder.iterdir()} != set(release.PACKAGES):
        raise ValueError("Separe apenas os dois pacotes em uma pasta nova.")
    original = {name: release.identity(folder / name) for name in release.PACKAGES}
    with TemporaryDirectory() as scratch:
        linux = Path(scratch) / ELF
        read_linux(folder / LINUX, linux)
        results = {
            os_name: verify_inventory(exe, inventories / os_name / "inventario-nativo.json")
            for os_name, exe in (("windows", folder / WINDOWS), ("linux", linux))
        }
    if any(release.identity(folder / name) != original[name] for name in release.PACKAGES):
        raise ValueError("Um pacote mudou durante a revisão.")
    output.mkdir(parents=True, exist_ok=False)
    for system, (report, notices) in results.items():
        (output / f"inventario-{system}.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        with (output / f"avisos-{system}.txt").open("w", encoding="utf-8") as doc:
            for title, body in notices.items():
                doc.write(f"\n{'=' * 72}\n{title}\n{'=' * 72}\n\n{body}\n")
        print(f"{system} · {len(report['bibliotecas'])} bibliotecas · {len(notices)} avisos conferidos")
    (output / "SHA256SUMS").write_bytes(release.trust.manifest(original))
    print("Revisão técnica concluída. Licenças e testes em campo exigem conferência separada.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pacotes", type=Path)
    parser.add_argument("inventarios", type=Path)
    parser.add_argument("saida", type=Path)
    args = parser.parse_args()
    review(args.pacotes, args.inventarios, args.saida)
