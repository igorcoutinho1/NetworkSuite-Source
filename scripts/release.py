"""Valida a versão e os pacotes. Publica apenas via --publish no job de tags."""

import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

SOURCE = "igorcoutinho1/NetworkSuite-Source"
PUBLIC = "igorcoutinho1/Network-Diagnostic-Suite"
ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ("NetworkDiagnosticSuite.exe", "NetworkDiagnosticSuite-Linux-x86_64.tar.gz")
LIMIT = 300 * 1024 * 1024


def validate_tag(tag, root=ROOT):
    match = re.fullmatch(r"v([0-9]{1,6})\.([0-9]{1,6})\.([0-9]{1,6})", tag)
    if not match:
        raise ValueError("Use uma tag estável no formato v1.2.3.")
    version = tag[1:]
    constants = (root / "constants.py").read_text(encoding="utf-8")
    info = (root / "version.txt").read_text(encoding="utf-8")
    if not re.search(rf'^APP_VERSION = "{re.escape(version)}"$', constants, re.M):
        raise ValueError("A tag não corresponde à versão da suíte.")
    parts = ", ".join(match.groups())
    required = [f"{field}=({parts}, 0)" for field in ("filevers", "prodvers")]
    required.extend(
        f"StringStruct('{field}', '{version}')" for field in ("FileVersion", "ProductVersion")
    )
    if not all(field in info for field in required):
        raise ValueError("O recurso de versão do Windows está desatualizado.")


def identity(path):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= LIMIT:
        raise ValueError(f"Pacote ausente ou inválido: {path.name}")
    with path.open("rb") as stream:
        return path.stat().st_size, hashlib.file_digest(stream, "sha256").hexdigest()


def prepare(folder):
    files = {name: identity(folder / name) for name in PACKAGES}
    sums = folder / "SHA256SUMS"
    with sums.open("x", encoding="ascii", newline="\n") as stream:
        for name, (_, digest) in files.items():
            stream.write(f"{digest}  {name}\n")
    files[sums.name] = identity(sums)
    return files


def verify_draft(data, tag, files):
    if data["tag_name"] != tag or data["draft"] is not True or data["prerelease"] is not False:
        raise ValueError("Rascunho divergente.")
    assets = data["assets"]
    if len(assets) != len(files) or {item["name"] for item in assets} != set(files):
        raise ValueError("A lista de arquivos no GitHub está incompleta ou incorreta.")
    for item in assets:
        size, digest = files[item["name"]]
        if item["state"] != "uploaded" or item["size"] != size or item["digest"] != "sha256:" + digest:
            raise ValueError("O tamanho ou o SHA-256 do arquivo enviado é diferente do pacote testado.")


def gh(*args):
    return subprocess.run(["gh", *args], check=True, stdout=subprocess.PIPE, encoding="utf-8").stdout


def publish(tag, folder, files):
    validate_tag(tag)
    if (
        os.environ.get("GITHUB_REPOSITORY") != SOURCE
        or os.environ.get("GITHUB_EVENT_NAME") != "push"
        or os.environ.get("GITHUB_REF") != "refs/tags/" + tag
        or not os.environ.get("GH_TOKEN")
    ):
        raise RuntimeError(
            "A publicação exige uma tag do repositório de origem e o token de publicação."
        )
    if set(files) != {*PACKAGES, "SHA256SUMS"} or any(
        identity(folder / name) != files[name] for name in files
    ):
        raise ValueError("Os arquivos mudaram após a validação.")
    latest = json.loads(gh("release", "view", "--repo", PUBLIC, "--json", "tagName"))["tagName"]
    if not re.fullmatch(r"v?[0-9]+\.[0-9]+\.[0-9]+", latest) or tuple(
        map(int, latest.lstrip("v").split("."))
    ) >= tuple(map(int, tag[1:].split("."))):
        raise RuntimeError("Já existe uma versão estável igual ou mais recente.")
    notes = (
        f"Network Diagnostic Suite {tag} para Windows x64 e Linux x86-64.\n\n"
        "No Windows, baixe o arquivo .exe. No Linux, extraia o .tar.gz e abra NetworkDiagnosticSuite. "
        "Confira o SHA-256 do download em SHA256SUMS. A atualização é manual e mantém o perfil do usuário."
    )
    gh(
        "release",
        "create",
        tag,
        "--repo",
        PUBLIC,
        "--draft",
        "--title",
        f"Versão {tag}",
        "--notes",
        notes,
        *(str(folder / name) for name in files),
    )
    release = json.loads(gh("release", "view", tag, "--repo", PUBLIC, "--json", "databaseId"))
    endpoint = f"repos/{PUBLIC}/releases/{int(release['databaseId'])}"
    verify_draft(json.loads(gh("api", endpoint)), tag, files)
    gh("api", "--method", "PATCH", endpoint, "-F", "draft=false", "-f", "make_latest=true")


def check_channel(root=ROOT):
    text = (root / "constants.py").read_text(encoding="utf-8")
    if not re.search(r'^RELEASE_CANDIDATE = ""$', text, re.M):
        raise RuntimeError("A compilação de homologação não pode ser publicada como estável.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("tag")
    parser.add_argument("--packages", type=Path)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    validate_tag(args.tag)
    if args.publish:
        check_channel()
    if args.publish and not args.packages:
        parser.error("Informe a pasta dos pacotes.")
    if args.packages:
        files = prepare(args.packages)
        if args.publish:
            publish(args.tag, args.packages, files)


if __name__ == "__main__":
    main()
