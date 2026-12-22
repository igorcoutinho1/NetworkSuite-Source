"""Preparação local da chave de distribuição. Sem rede, perfil do app ou publicação."""

import hashlib
import os
import secrets
import stat
import sys
from getpass import GetPassWarning, getpass
from pathlib import Path
from tempfile import TemporaryDirectory
from warnings import simplefilter

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
NAME = "distribuicao.pem"
PUBLIC_NAME = "CHAVE-PUBLICA-NDS.txt"
PUBLIC_DIR = "publico"


def vault():
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", ""))
        if not base.is_absolute():
            raise ValueError("Pasta local do Windows indisponível.")
        return base / "NetworkDiagnosticSuite-Assinatura"
    return Path.home() / ".local" / "share" / "NetworkDiagnosticSuite-Assinatura"


def is_link(path):
    return path.is_symlink() or (
        path.exists()
        and bool(getattr(path.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    )


def private_path(path):
    if is_link(path) or path.resolve().is_relative_to(ROOT):
        raise ValueError("Guarde a chave privada fora do repositório e sem links simbólicos.")
    return path.resolve()


def load_key(path, password):
    path = private_path(path)
    if not path.is_file() or not 0 < path.stat().st_size <= 16384:
        raise ValueError("Arquivo de chave inválido.")
    if os.name != "nt" and path.stat().st_mode & 0o077:
        raise ValueError("Restrinja a leitura e a escrita do arquivo ao proprietário.")
    data = path.read_bytes()
    if not data.startswith(b"-----BEGIN ENCRYPTED PRIVATE KEY-----"):
        raise ValueError("Use uma chave privada PKCS8 protegida por senha.")
    try:
        key = serialization.load_pem_private_key(data, password.encode())
    except (ValueError, TypeError) as exc:
        raise ValueError("Chave ou senha inválida. O arquivo foi preservado.") from exc
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("A chave não é Ed25519.")
    return key


def generate_key(path, password, confirm):
    path = private_path(path)
    if len(password.strip()) < 16 or password != confirm:
        raise ValueError("Senha curta ou confirmação diferente.")
    key = Ed25519PrivateKey.generate()
    data = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(password.encode()),
    )
    with open(path, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    restored = load_key(path, password)
    if restored.public_key().public_bytes_raw() != key.public_key().public_bytes_raw():
        raise ValueError("A chave gravada diverge da original. Interrompa a preparação.")
    return restored


def public_info(key):
    public = key.public_key()
    challenge = b"NDS-local-key-check-v1\x00" + secrets.token_bytes(32)
    public.verify(key.sign(challenge), challenge)
    raw = public.public_bytes_raw()
    return f'PUBLIC_KEY_HEX = "{raw.hex()}"\nSHA256_PUBLICA = "{hashlib.sha256(raw).hexdigest()}"\n'


def export_public(folder, key):
    folder = folder / PUBLIC_DIR
    if is_link(folder):
        raise ValueError("Destino simbólico recusado.")
    folder.mkdir(mode=0o700, exist_ok=True)
    path = folder / PUBLIC_NAME
    data = public_info(key)
    if is_link(path):
        raise ValueError("Destino simbólico recusado.")
    if path.exists():
        if not path.is_file() or path.stat().st_size > 512 or path.read_text(encoding="ascii") != data:
            raise ValueError("A chave pública existente é diferente. Confira a cópia de segurança.")
    else:
        with path.open("x", encoding="ascii", newline="\n") as stream:
            stream.write(data)
    return path


def prepare(folder):
    path = folder / NAME
    if is_link(folder) or (folder.exists() and not folder.is_dir()):
        raise ValueError("Pasta de assinatura inválida.")
    private_path(path)
    if is_link(folder / PUBLIC_DIR):
        raise ValueError("Destino simbólico recusado.")
    print("Network Diagnostic Suite  ·  Chave de distribuição")
    print("A chave privada fica neste computador. Não envie o arquivo .pem nem a senha.")
    print("Pasta local:", folder)
    if path.exists():
        print("Chave encontrada. A consulta preserva o arquivo existente.")
        key = load_key(path, getpass("Senha da chave privada: "))
    else:
        public = folder / PUBLIC_DIR / PUBLIC_NAME
        if public.exists() or is_link(public):
            raise ValueError("Só a parte pública foi encontrada. Recupere a chave privada do backup.")
        print(
            "Se já criou uma chave em outra pasta, cancele e use a opção publica do script de assinatura."
        )
        if (
            input("Digite CRIAR para gerar uma nova chave ou pressione Enter para cancelar: ").strip()
            != "CRIAR"
        ):
            print("Operação cancelada.")
            return
        password = getpass("Escolha uma senha de pelo menos 16 caracteres: ")
        confirm = getpass("Confirme a senha: ")
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        key = generate_key(path, password, confirm)
    public = export_public(folder, key)
    print("\nChave conferida. Guarde uma cópia protegida do .pem e a senha em locais separados.")
    print("Para o cadastro, compartilhe somente", public)
    print(public_info(key), end="")


def self_test():
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        secret = secrets.token_urlsafe(32)
        key = generate_key(folder / NAME, secret, secret)
        output = export_public(folder, key)
        if output.read_text(encoding="ascii") != public_info(load_key(folder / NAME, secret)):
            raise ValueError("Falha ao recuperar a chave temporária.")
    print("Teste temporário de geração, leitura e conferência concluído.")


def main():
    simplefilter("error", GetPassWarning)
    if sys.argv[1:] == ["--verificar-inicio"]:
        self_test()
        return 0
    if (
        sys.argv[1:]
        or os.environ.get("CI")
        or os.environ.get("GITHUB_ACTIONS")
        or not sys.stdin.isatty()
    ):
        print("Abra no terminal local, sem argumentos e fora do CI.")
        return 1
    try:
        prepare(vault())
    except (OSError, ValueError, GetPassWarning) as error:
        print("Não foi possível preparar a chave.", error)
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\nOperação interrompida.")
        return 1
    return 0


if __name__ == "__main__":
    result = main()
    if getattr(sys, "frozen", False) and not sys.argv[1:] and sys.stdin.isatty():
        try:
            input("\nPressione Enter para fechar.")
        except (EOFError, KeyboardInterrupt):
            pass
    sys.exit(result)
