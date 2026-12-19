"""Consulta manual da publicação estável. Não instala nem abre os arquivos baixados."""

import hashlib
import os
import platform
import re
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from PySide6.QtCore import QThread, Signal

REPOSITORY = "igorcoutinho1/Network-Diagnostic-Suite"
WINDOWS_PACKAGE = "NetworkDiagnosticSuite.exe"
LINUX_PACKAGE = "NetworkDiagnosticSuite-Linux-x86_64.tar.gz"
PACKAGES = {WINDOWS_PACKAGE: "Windows x64", LINUX_PACKAGE: "Linux x86-64"}
MAX_BYTES = 300 * 1024 * 1024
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


@dataclass(frozen=True)
class Asset:
    tag: str
    url: str
    size: int
    digest: str
    name: str = ARTIFACT

    def validate(self):
        version(self.tag)
        if (
            self.name not in PACKAGES
            or self.url != f"https://github.com/{REPOSITORY}/releases/download/{self.tag}/{self.name}"
            or type(self.size) is not int
            or not 0 < self.size <= MAX_BYTES
            or not re.fullmatch("[a-f0-9]{64}", self.digest)
        ):
            raise ValueError("Metadados inválidos")


def newer_release(current, data, artifact=ARTIFACT):
    if artifact not in PACKAGES:
        raise MissingPackage("Sem pacote para esta plataforma.")
    if not isinstance(data, dict):
        raise ValueError("Publicação inválida")
    tag = data["tag_name"]
    if data.get("prerelease") or data.get("draft") or version(tag) <= version(current):
        return None
    assets = data["assets"]
    if not isinstance(assets, list) or not all(isinstance(a, dict) for a in assets):
        raise ValueError("Lista de pacotes inválida")
    candidates = [a for a in assets if a.get("name") == artifact]
    if not candidates:
        raise MissingPackage(f"A versão {tag} ainda não tem pacote para {PACKAGES[artifact]}.")
    if len(candidates) != 1:
        raise ValueError("Pacote duplicado")
    item = candidates[0]
    digest = item.get("digest")
    if (
        item.get("state", "uploaded") != "uploaded"
        or not isinstance(digest, str)
        or not digest.startswith("sha256:")
    ):
        raise ValueError("Pacote sem SHA-256")
    asset = Asset(tag, item["browser_download_url"], item["size"], digest[7:], artifact)
    asset.validate()
    return asset


class UpdateCheckerWorker(QThread):
    update_found = Signal(object)
    error = Signal(str)

    def __init__(self, current_version, artifact=ARTIFACT, parent=None):
        super().__init__(parent)
        self.current_version = current_version
        self.artifact = artifact

    def run(self):
        if self.artifact not in PACKAGES:
            self.error.emit("Não há pacote para esta plataforma.")
            return
        try:
            response = requests.get(CHECK_URL, timeout=(5, 10), allow_redirects=False)
            try:
                if response.status_code in (403, 429):
                    self.error.emit("O GitHub limitou a consulta. Tente novamente mais tarde.")
                    return
                if response.status_code != 200:
                    raise ValueError("Resposta HTTP inesperada")
                result = newer_release(self.current_version, response.json(), self.artifact)
            finally:
                response.close()
            if not self.isInterruptionRequested():
                self.update_found.emit(result)
        except MissingPackage as exc:
            self.error.emit(str(exc))
        except (requests.RequestException, KeyError, ValueError, TypeError, OverflowError):
            self.error.emit("Não foi possível validar a versão publicada no GitHub.")


class UpdateDownloaderWorker(QThread):
    progress = Signal(int)
    downloaded = Signal(str)
    error = Signal(str)
    cancelled = Signal()

    def __init__(self, asset, directory, parent=None):
        super().__init__(parent)
        self.asset = asset
        self.directory = Path(directory)

    def _check(self):
        if self.isInterruptionRequested():
            raise InterruptedError

    def _open(self):
        self.asset.validate()
        url = self.asset.url
        for hop in range(4):
            self._check()
            parsed = urlsplit(url)
            if (
                parsed.scheme != "https"
                or parsed.fragment
                or (hop and parsed.netloc not in CDN)
                or "\\" in url
                or any(ord(c) < 33 for c in url)
            ):
                raise ValueError("Origem inválida")
            response = requests.get(
                url,
                timeout=(5, 15),
                allow_redirects=False,
                stream=True,
                headers={"Accept-Encoding": "identity"},
            )
            if response.is_redirect:
                response.close()
                url = urljoin(url, response.headers["Location"])
                continue
            if response.status_code != 200:
                response.close()
                raise ValueError("Falha HTTP")
            return response
        raise ValueError("Redirecionamentos em excesso")

    def run(self):
        part = None
        try:
            self._check()
            self.asset.validate()
            if self.asset.name != ARTIFACT:
                raise ValueError("Plataforma divergente")
            self.directory.mkdir(parents=True, exist_ok=True)
            with (
                self._open() as response,
                tempfile.NamedTemporaryFile(dir=self.directory, suffix=".part", delete=False) as out,
            ):
                part = Path(out.name)
                count = 0
                digest = hashlib.sha256()
                start = time.monotonic()
                previous = -1
                for chunk in response.iter_content(131072):
                    self._check()
                    count += len(chunk)
                    if count > self.asset.size or time.monotonic() - start > 900:
                        raise ValueError("Limite excedido")
                    digest.update(chunk)
                    out.write(chunk)
                    progress = min(99, 100 * count // self.asset.size)
                    if progress != previous:
                        self.progress.emit(progress)
                        previous = progress
            if count != self.asset.size or digest.hexdigest() != self.asset.digest:
                raise ValueError("Arquivo incompleto ou alterado")
            self._check()
            extension = ".exe" if self.asset.name == WINDOWS_PACKAGE else "-Linux-x86_64.tar.gz"
            dest = self.directory / f"NetworkDiagnosticSuite-{self.asset.tag}-{part.stem}{extension}"
            os.replace(part, dest)
            self.progress.emit(100)
            self.downloaded.emit(str(dest))
        except InterruptedError:
            self.cancelled.emit()
        except (requests.RequestException, OSError, ValueError, KeyError, TypeError):
            if self.isInterruptionRequested():
                self.cancelled.emit()
            else:
                self.error.emit("Não foi possível baixar ou validar o pacote. Tente novamente.")
        finally:
            if part is not None:
                try:
                    part.unlink(missing_ok=True)
                except OSError:
                    self.error.emit("Não foi possível remover o arquivo parcial da pasta Downloads.")
