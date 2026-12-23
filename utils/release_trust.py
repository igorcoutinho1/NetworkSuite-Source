"""O binário confia apenas na chave incorporada durante a compilação."""

import hashlib
import json
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

REPOSITORY = "igorcoutinho1/Network-Diagnostic-Suite"
PLATFORMS = {
    "NetworkDiagnosticSuite.exe": "windows-x86_64",
    "NetworkDiagnosticSuite-Linux-x86_64.tar.gz": "linux-x86_64",
}
LIMIT = 300 * 1024 * 1024
SUMS = "SHA256SUMS"
SIGNATURE = "SHA256SUMS.sig"
# Chave pública Ed25519 confirmada pelo responsável pela distribuição.
PUBLIC_KEY_HEX = "4634e318b146afdf6c6043d9a832e22b114d9be19b26bd67662aafc7afa719d5"


class SignatureError(ValueError):
    pass


def public_key():
    if not re.fullmatch("[0-9a-f]{64}", PUBLIC_KEY_HEX):
        raise SignatureError("Chave pública de distribuição ausente ou inválida.")
    return Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUBLIC_KEY_HEX))


def fingerprint():
    return hashlib.sha256(public_key().public_bytes_raw()).hexdigest()


def manifest(files):
    return "".join(f"{files[name][1]}  {name}\n" for name in PLATFORMS).encode("ascii")


def signed_bytes(tag, files):
    if not re.fullmatch(r"v(?:0|[1-9]\d{0,5})(?:\.(?:0|[1-9]\d{0,5})){2}", tag, re.ASCII):
        raise SignatureError("Tag inválida.")
    packages = []
    for name, platform in PLATFORMS.items():
        size, digest = files[name]
        if type(size) is not int or not 0 < size <= LIMIT or not re.fullmatch("[a-f0-9]{64}", digest):
            raise SignatureError("Metadados inválidos.")
        packages.append(dict(name=name, platform=platform, size=size, sha256=digest))
    document = dict(
        format="nds-release-v1",
        repository=REPOSITORY,
        tag=tag,
        packages=packages,
        manifest_sha256=hashlib.sha256(manifest(files)).hexdigest(),
    )
    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode("ascii")


def verify(tag, files, signature):
    if not isinstance(signature, bytes) or len(signature) != 64:
        raise SignatureError("Assinatura ausente ou incompleta.")
    try:
        public_key().verify(signature, signed_bytes(tag, files))
    except InvalidSignature as exc:
        raise SignatureError("Assinatura de distribuição inválida.") from exc
