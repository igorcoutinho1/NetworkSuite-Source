"""Operações locais do responsável pela distribuição. Nunca enviar a chave privada ao CI."""

import argparse
import os
import sys
from getpass import GetPassWarning, getpass
from pathlib import Path
from warnings import simplefilter

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import release
from utils import release_trust as trust


def private_path(path):
    if path.is_symlink() or path.resolve().is_relative_to(release.ROOT):
        raise ValueError("Guarde a chave privada fora do repositório e sem links simbólicos.")
    return path.resolve()


def generate(path):
    path = private_path(path)
    password = getpass("Senha para proteger a chave privada (mínimo de 16 caracteres) ")
    if len(password) < 16 or password != getpass("Confirme a senha "):
        raise ValueError("Senha curta ou confirmação diferente.")
    key = Ed25519PrivateKey.generate()
    blob = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(password.encode()),
    )
    with open(path, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
        stream.write(blob)
    print(f'PUBLIC_KEY_HEX = "{key.public_key().public_bytes_raw().hex()}"')


def sign(path, tag, folder):
    release.validate_tag(tag)
    release.check_channel()
    print("Chave pública SHA-256", trust.fingerprint())
    files = release.inspect_packages(folder)
    for name, (size, digest) in files.items():
        print(name, size, digest)
    path = private_path(path)
    if path.is_relative_to(folder.resolve()):
        raise ValueError("Separe a chave da pasta dos pacotes.")
    if input("Depois de conferir os hashes, digite a tag para autorizar a assinatura ") != tag:
        raise ValueError("Assinatura cancelada.")
    try:
        key = serialization.load_pem_private_key(
            path.read_bytes(), getpass("Senha da chave privada ").encode()
        )
    except (ValueError, TypeError) as exc:
        raise ValueError("Chave ou senha inválida.") from exc
    if (
        not isinstance(key, Ed25519PrivateKey)
        or key.public_key().public_bytes_raw() != trust.public_key().public_bytes_raw()
    ):
        raise ValueError("A chave privada não corresponde à chave pública da versão.")
    signature = key.sign(trust.signed_bytes(tag, files))
    trust.verify(tag, files, signature)
    with (folder / trust.SIGNATURE).open("xb") as stream:
        stream.write(signature)
    release.verify_local(tag, folder)
    print("Assinatura pública para o campo assinatura do GitHub Actions")
    print(signature.hex())


def main():
    if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS"):
        raise RuntimeError("Use o computador local de assinatura.")
    simplefilter("error", GetPassWarning)
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("gerar").add_argument("key", type=Path)
    signer = sub.add_parser("assinar")
    signer.add_argument("key", type=Path)
    signer.add_argument("tag")
    signer.add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.command == "gerar":
        generate(args.key)
    else:
        sign(args.key, args.tag, args.folder)


if __name__ == "__main__":
    main()
