"""Consulta e download manuais do canal estável. Nunca executa o pacote recebido."""

import hashlib
import json
import os
import platform
import re
import sys
import tempfile
import time
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from PySide6.QtCore import QThread, Signal

from utils import release_trust as trust

REPOSITORY = trust.REPOSITORY
WINDOWS_PACKAGE = "NetworkDiagnosticSuite.exe"
LINUX_PACKAGE = "NetworkDiagnosticSuite-Linux-x86_64.tar.gz"
PACKAGES = {WINDOWS_PACKAGE: "Windows x64", LINUX_PACKAGE: "Linux x86-64"}
SUMS = trust.SUMS
SIGNATURE = trust.SIGNATURE
MAX_BYTES = trust.LIMIT
MAX_METADATA = 1024 * 1024
CHECK_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
CDN = {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}


def platform_asset(system, machine):
    if machine.lower() not in {"x86_64", "amd64", "x64"}:
        return None
    return {"linux": LINUX_PACKAGE, "win32": WINDOWS_PACKAGE}.get(system)


ARTIFACT = platform_asset(sys.platform, platform.machine())


def version(text):
    match = re.fullmatch(r"v?([0-9]{1,6})\.([0-9]{1,6})\.([0-9]{1,6})", text)
    if not match:
        raise ValueError("Versão inválida")
    return tuple(map(int, match.groups()))


class MissingPackage(ValueError):
    pass


class InvalidManifest(ValueError):
    pass


@dataclass(frozen=True)
class Asset:
    tag: str
    url: str
    size: int
    digest: str
    name: str = ARTIFACT
    proof: tuple = ()

    def verify_proof(self):
        if len(self.proof) != 2:
            raise trust.SignatureError("Pacote sem assinatura.")
        entries, signature = self.proof
        files = dict(entries)
        if files.get(self.name) != (self.size, self.digest):
            raise trust.SignatureError("O pacote diverge da assinatura.")
        trust.verify(self.tag, files, signature)

    def validate(self):
        version(self.tag)
        if (
            self.name not in (*PACKAGES, SUMS, SIGNATURE)
            or self.url != f"https://github.com/{REPOSITORY}/releases/download/{self.tag}/{self.name}"
            or type(self.size) is not int
            or not 0 < self.size <= (MAX_BYTES if self.name in PACKAGES else 1024)
            or not re.fullmatch("[a-f0-9]{64}", self.digest)
        ):
            raise ValueError("Metadados inválidos")


def asset_for(data, name):
    assets = data["assets"]
    if not isinstance(assets, list) or not all(isinstance(a, dict) for a in assets):
        raise ValueError("Lista de pacotes inválida")
    candidates = [a for a in assets if a.get("name") == name]
    if not candidates and name in PACKAGES:
        raise MissingPackage(f"A versão {data['tag_name']} ainda não tem pacote para {PACKAGES[name]}.")
    if len(candidates) != 1:
        raise ValueError("Arquivo ausente ou duplicado")
    item = candidates[0]
    digest = item.get("digest")
    if (
        item.get("state") != "uploaded"
        or not isinstance(digest, str)
        or not digest.startswith("sha256:")
    ):
        raise ValueError("Arquivo sem SHA-256")
    asset = Asset(data["tag_name"], item["browser_download_url"], item["size"], digest[7:], name)
    asset.validate()
    return asset


def newer_release(current, data, artifact=ARTIFACT, *, candidate=False):
    if artifact not in PACKAGES:
        raise MissingPackage("Sem pacote para esta plataforma.")
    if not isinstance(data, dict) or any(type(data.get(f)) is not bool for f in ("draft", "prerelease")):
        raise ValueError("Publicação inválida")
    if data["prerelease"] or data["draft"]:
        return None
    remote, installed = version(data["tag_name"]), version(current)
    if remote < installed or (remote == installed and not candidate):
        return None
    return asset_for(data, artifact)


def anonymous(request):
    # As consultas são públicas, inclusive em computadores com credenciais em .netrc.
    request.headers.pop("Authorization", None)
    return request


def fetch(url):
    return requests.get(
        url,
        timeout=(5, 10),
        allow_redirects=False,
        stream=True,
        headers={"Accept-Encoding": "identity"},
        auth=anonymous,
    )


def open_asset(asset, check):
    asset.validate()
    url = asset.url
    for hop in range(4):
        check()
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or parsed.fragment
            or (hop and parsed.netloc not in CDN)
            or "\\" in url
            or any(ord(c) < 33 for c in url)
        ):
            raise ValueError("Origem inválida")
        response = fetch(url)
        if response.is_redirect:
            response.close()
            url = urljoin(url, response.headers["Location"])
            continue
        if response.status_code != 200:
            response.close()
            raise ValueError("Falha HTTP")
        return response
    raise ValueError("Redirecionamentos em excesso")


def stream(response, limit, check, *, exact=False):
    encoding = response.headers.get("Content-Encoding", "identity")
    length = response.headers.get("Content-Length")
    if encoding.lower() != "identity" or (
        length is not None
        and (
            not re.fullmatch(r"[0-9]{1,10}", length)
            or int(length) > limit
            or (exact and int(length) != limit)
        )
    ):
        raise ValueError("Cabeçalhos incompatíveis")
    count = 0
    for chunk in response.iter_content(min(limit + 1, 131072)):
        check()
        count += len(chunk)
        if count > limit:
            raise ValueError("Limite excedido")
        yield chunk
    check()
    if (length is not None and count != int(length)) or (exact and count != limit):
        raise ValueError("Arquivo incompleto")


def verified_file(asset, check):
    with closing(open_asset(asset, check)) as response:
        body = b"".join(stream(response, asset.size, check, exact=True))
    if hashlib.sha256(body).hexdigest() != asset.digest:
        raise InvalidManifest
    return body


def verify_manifest(data, check):
    try:
        packages = [asset_for(data, name) for name in PACKAGES]
        files = {p.name: (p.size, p.digest) for p in packages}
        expected = trust.manifest(files)
        sums = asset_for(data, SUMS)
        if sums.size != len(expected) or verified_file(sums, check) != expected:
            raise InvalidManifest
    except (ValueError, TypeError, KeyError) as exc:
        raise InvalidManifest from exc
    try:
        if len(data["assets"]) != len(files) + 2:
            raise ValueError
        asset = asset_for(data, SIGNATURE)
        if asset.size != 64:
            raise ValueError
        signature = verified_file(asset, check)
        trust.verify(data["tag_name"], files, signature)
        return tuple(files.items()), signature
    except (KeyError, ValueError, TypeError) as exc:
        raise trust.SignatureError from exc


class Transfer(QThread):
    deadline = float("inf")
    error = Signal(str)
    cancelled = Signal()

    def _check(self):
        if self.isInterruptionRequested():
            raise InterruptedError
        if time.monotonic() > self.deadline:
            raise TimeoutError

    def failure(self, message):
        if self.isInterruptionRequested():
            self.cancelled.emit()
        else:
            self.error.emit(message)


class UpdateCheckerWorker(Transfer):
    update_found = Signal(object)

    def __init__(self, current_version, artifact=ARTIFACT, parent=None, *, candidate=False):
        super().__init__(parent)
        self.current_version = current_version
        self.candidate = candidate
        self.artifact = artifact

    def run(self):
        self.deadline = time.monotonic() + 45
        if self.artifact not in PACKAGES:
            self.error.emit("Não há pacote para esta plataforma.")
            return
        try:
            self._check()
            with closing(fetch(CHECK_URL)) as response:
                if response.status_code in (403, 429):
                    self.failure("O GitHub limitou a consulta. Tente novamente mais tarde.")
                    return
                if response.status_code != 200:
                    raise ValueError("Resposta HTTP inesperada")
                data = json.loads(b"".join(stream(response, MAX_METADATA, self._check)))
            result = newer_release(self.current_version, data, self.artifact, candidate=self.candidate)
            if result is not None:
                result = replace(result, proof=verify_manifest(data, self._check))
            self._check()
            self.update_found.emit(result)
        except InterruptedError:
            self.cancelled.emit()
        except MissingPackage as exc:
            self.failure(str(exc))
        except trust.SignatureError:
            self.failure("Não foi possível confirmar a assinatura Ed25519. Download bloqueado.")
        except InvalidManifest:
            self.failure(
                "O manifesto da versão está ausente ou diverge dos pacotes. Download bloqueado."
            )
        except (
            requests.RequestException,
            OSError,
            KeyError,
            ValueError,
            TypeError,
            OverflowError,
            RecursionError,
        ):
            self.failure("Não foi possível validar a versão publicada no GitHub.")


class UpdateDownloaderWorker(Transfer):
    progress = Signal(int)
    downloaded = Signal(str)

    def __init__(self, asset, directory, parent=None):
        super().__init__(parent)
        self.asset = asset
        self.directory = Path(directory)

    def _open(self):
        return open_asset(self.asset, self._check)

    def run(self):
        part = None
        self.deadline = time.monotonic() + 900
        try:
            self._check()
            self.asset.validate()
            if self.asset.name != ARTIFACT:
                raise ValueError("Plataforma divergente")
            self.asset.verify_proof()
            self.directory.mkdir(parents=True, exist_ok=True)
            with (
                self._open() as response,
                tempfile.NamedTemporaryFile(dir=self.directory, suffix=".part", delete=False) as out,
            ):
                part = Path(out.name)
                count = 0
                digest = hashlib.sha256()
                previous = -1
                for chunk in stream(response, self.asset.size, self._check, exact=True):
                    count += len(chunk)
                    digest.update(chunk)
                    out.write(chunk)
                    progress = min(99, 100 * count // self.asset.size)
                    if progress != previous:
                        self.progress.emit(progress)
                        previous = progress
                if digest.hexdigest() != self.asset.digest:
                    raise ValueError("Arquivo alterado")
                out.flush()
                out.seek(0)
                signature = b"MZ" if self.asset.name == WINDOWS_PACKAGE else b"\x1f\x8b\x08"
                if out.read(len(signature)) != signature:
                    raise ValueError("Formato incompatível com esta plataforma")
                os.fsync(out.fileno())
            self._check()
            extension = ".exe" if self.asset.name == WINDOWS_PACKAGE else "-Linux-x86_64.tar.gz"
            dest = self.directory / f"NetworkDiagnosticSuite-{self.asset.tag}-{part.stem}{extension}"
            # Não substitua um arquivo já presente, mesmo se o nome temporário for reutilizado.
            if os.name == "nt":
                os.rename(part, dest)
                part = None
            else:
                os.link(part, dest)
            self.progress.emit(100)
            self.downloaded.emit(str(dest))
        except InterruptedError:
            self.cancelled.emit()
        except (requests.RequestException, OSError, ValueError, KeyError, TypeError):
            self.failure("Não foi possível baixar ou validar o pacote. Tente novamente.")
        finally:
            if part is not None:
                try:
                    part.unlink(missing_ok=True)
                except OSError:
                    self.error.emit("Não foi possível remover o arquivo parcial da pasta Downloads.")
