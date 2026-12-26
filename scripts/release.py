"""Valida a versão e os pacotes. Publica somente com assinatura externa e acionamento manual."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utils import release_trust as trust

ROOT = Path(__file__).resolve().parents[1]

SOURCE = "igorcoutinho1/NetworkSuite-Source"
PUBLIC = trust.REPOSITORY
PACKAGES = tuple(trust.PLATFORMS)
LIMIT = trust.LIMIT


def validate_tag(tag, root=ROOT):
    match = re.fullmatch(r"v(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})", tag)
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
    with (folder / trust.SUMS).open("xb") as stream:
        stream.write(trust.manifest(files))
    files[trust.SUMS] = identity(folder / trust.SUMS)
    return files


def inspect_packages(folder):
    files = {name: identity(folder / name) for name in (*PACKAGES, trust.SUMS)}
    expected = trust.manifest(files)
    if files[trust.SUMS] != (len(expected), hashlib.sha256(expected).hexdigest()):
        raise ValueError("SHA256SUMS diverge dos pacotes.")
    return files


def verify_local(tag, folder):
    files = inspect_packages(folder)
    signature = folder / trust.SIGNATURE
    files[signature.name] = identity(signature)
    if files[signature.name][0] != 64:
        raise ValueError("Tamanho da assinatura inválido.")
    trust.verify(tag, files, signature.read_bytes())
    return files


def verify_remote(data, tag, files, *, draft):
    if data["tag_name"] != tag or data["draft"] is not draft or data["prerelease"] is not False:
        raise ValueError("Versão ou estado da publicação divergente.")
    assets = data["assets"]
    if len(assets) != len(files) or {item["name"] for item in assets} != set(files):
        raise ValueError("A lista de arquivos no GitHub está incompleta ou incorreta.")
    for item in assets:
        name = item["name"]
        if (
            not draft
            and item.get("browser_download_url")
            != f"https://github.com/{PUBLIC}/releases/download/{tag}/{name}"
        ):
            raise ValueError("Origem do download público incorreta.")
        size, digest = files[name]
        if item["state"] != "uploaded" or item["size"] != size or item["digest"] != "sha256:" + digest:
            raise ValueError("O tamanho ou o SHA-256 do arquivo enviado é diferente do pacote testado.")


def gh(*args):
    return subprocess.run(["gh", *args], check=True, stdout=subprocess.PIPE, encoding="utf-8").stdout


def release_notes(tag, root=ROOT):
    notes = (root / "RELEASE_NOTES.md").read_text(encoding="utf-8")
    if not notes.startswith(f"# Network Diagnostic Suite {tag}\n"):
        raise ValueError("As notas não correspondem à versão.")
    return notes


def validate_stable(tag, root=ROOT):
    """Confere a identidade antes de preparar os pacotes para o responsável."""
    validate_tag(tag, root)
    check_channel(root)
    release_notes(tag, root)
    pin = (root / "tests" / "sha256_chave_publica.txt").read_text(encoding="ascii").strip()
    if not re.fullmatch("[0-9a-f]{64}", pin) or pin != trust.fingerprint():
        raise ValueError("A chave pública diverge da referência de homologação.")
    return pin


def publish(tag, folder, files):
    validate_tag(tag)
    if verify_local(tag, folder) != files:
        raise ValueError("Os arquivos mudaram após a validação.")
    check_channel()
    if (
        os.environ.get("GITHUB_REPOSITORY") != SOURCE
        or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
        or os.environ.get("GITHUB_REF") != "refs/tags/" + tag
        or not os.environ.get("GH_TOKEN")
    ):
        raise RuntimeError(
            "A publicação exige uma tag do repositório de origem e o token de publicação."
        )
    latest = json.loads(gh("release", "view", "--repo", PUBLIC, "--json", "tagName"))["tagName"]
    if not re.fullmatch(r"v?[0-9]+\.[0-9]+\.[0-9]+", latest) or tuple(
        map(int, latest.lstrip("v").split("."))
    ) >= tuple(map(int, tag[1:].split("."))):
        raise RuntimeError("Já existe uma versão estável igual ou mais recente.")
    notes = release_notes(tag)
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
    verify_remote(json.loads(gh("api", endpoint)), tag, files, draft=True)
    gh("api", "--method", "PATCH", endpoint, "-F", "draft=false", "-f", "make_latest=true")

    verify_latest(tag, files)


def verify_latest(tag, files):
    for attempt in range(4):
        live = json.loads(gh("api", f"repos/{PUBLIC}/releases/latest"))
        if live.get("tag_name") == tag:
            verify_remote(live, tag, files, draft=False)
            return
        if attempt < 3:
            time.sleep(2**attempt)
    raise RuntimeError(
        "O canal público não aponta para a versão esperada. Confira a release antes de repetir."
    )


def check_channel(root=ROOT):
    text = (root / "constants.py").read_text(encoding="utf-8")
    if not re.search(r'^RELEASE_CANDIDATE = ""$', text, re.M):
        raise RuntimeError("A compilação de homologação não pode ser publicada como estável.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("tag")
    parser.add_argument("--packages", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--stable", action="store_true")
    mode.add_argument("--publish", action="store_true")
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--verify-live", action="store_true")
    args = parser.parse_args()
    if args.stable or args.publish:
        print("Chave pública SHA-256", validate_stable(args.tag))
    else:
        validate_tag(args.tag)
    if args.publish or args.verify or args.verify_live:
        if not args.packages:
            parser.error("Informe a pasta dos pacotes.")
        files = verify_local(args.tag, args.packages)
        print("Assinatura Ed25519, manifesto e dois pacotes conferidos.")
        if args.publish:
            publish(args.tag, args.packages, files)
        elif args.verify_live:
            verify_latest(args.tag, files)
    elif args.packages:
        prepare(args.packages)


if __name__ == "__main__":
    main()
