"""Operações locais do responsável pela distribuição. Nunca enviar a chave privada ao CI."""

import argparse
import os
import sys
from getpass import GetPassWarning, getpass
from pathlib import Path
from warnings import simplefilter

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import release
from scripts.chave_local import generate_key, load_key, private_path, public_info
from utils import release_trust as trust


def generate(path):
    path = private_path(path)
    key = generate_key(
        path,
        getpass("Senha para proteger a chave privada (mínimo de 16 caracteres) "),
        getpass("Confirme a senha "),
    )
    print(public_info(key), end="")


def confirm_public(path):
    expected = f'PUBLIC_KEY_HEX = "{trust.PUBLIC_KEY_HEX}"\nSHA256_PUBLICA = "{trust.fingerprint()}"\n'
    if (
        path.is_symlink()
        or not path.is_file()
        or path.stat().st_size > 512
        or path.read_text(encoding="ascii") != expected
    ):
        raise ValueError("A chave pública fornecida diverge da compilação.")
    print("Chave da compilação conferida.", trust.fingerprint())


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
    key = load_key(path, getpass("Senha da chave privada "))
    if key.public_key().public_bytes_raw() != trust.public_key().public_bytes_raw():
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
    sub.add_parser("publica").add_argument("key", type=Path)
    sub.add_parser("conferir").add_argument("public_file", type=Path)
    signer = sub.add_parser("assinar")
    signer.add_argument("key", type=Path)
    signer.add_argument("tag")
    signer.add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.command == "gerar":
        generate(args.key)
    elif args.command == "conferir":
        confirm_public(args.public_file)
    elif args.command == "publica":
        print(public_info(load_key(args.key, getpass("Senha da chave privada "))), end="")
    else:
        sign(args.key, args.tag, args.folder)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, GetPassWarning) as exc:
        sys.exit(str(exc))
    except (KeyboardInterrupt, EOFError):
        sys.exit("Operação interrompida.")
