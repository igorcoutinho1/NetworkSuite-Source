import hashlib
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from PySide6.QtCore import QThread, Signal

REPOSITORY = "igorcoutinho1/Network-Diagnostic-Suite"
ARTIFACT = "NetworkDiagnosticSuite.exe"
MAX_BYTES = 300 * 1024 * 1024


def version(text):
    match = re.fullmatch(r"v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})", text)
    if not match:
        raise ValueError("Versão inválida")
    return tuple(map(int, match.groups()))


@dataclass(frozen=True)
class Asset:
    tag: str
    url: str
    size: int
    digest: str


def newer_release(current, data):
    tag = data["tag_name"]
    if data.get("prerelease") or data.get("draft") or version(tag) <= version(current):
        return None
    for asset in data["assets"]:
        if asset["name"] != ARTIFACT:
            continue
        url = asset["browser_download_url"]
        size = asset["size"]
        digest = asset["digest"]
        if (
            url != f"https://github.com/{REPOSITORY}/releases/download/{tag}/{ARTIFACT}"
            or type(size) is not int
            or not 0 < size <= MAX_BYTES
            or not re.fullmatch("sha256:[a-f0-9]{64}", digest)
        ):
            raise ValueError("Metadados inválidos")
        return Asset(tag, url, size, digest[7:])
    raise ValueError("Executável ausente")


class UpdateCheckerWorker(QThread):
    update_found = Signal(object)
    error = Signal(str)

    def __init__(self, current_version):
        super().__init__()
        self.current_version = current_version

    def run(self):
        try:
            response = requests.get(
                f"https://api.github.com/repos/{REPOSITORY}/releases/latest",
                timeout=(5, 10),
                allow_redirects=False,
            )
            if response.status_code != 200:
                raise ValueError("Resposta HTTP inesperada")
            self.update_found.emit(newer_release(self.current_version, response.json()))
        except (requests.RequestException, KeyError, ValueError, TypeError):
            self.error.emit("Não foi possível validar a versão publicada no GitHub.")


class UpdateDownloaderWorker(QThread):
    progress = Signal(int)
    downloaded = Signal(str)
    error = Signal(str)

    def __init__(self, asset, directory):
        super().__init__()
        self.asset = asset
        self.directory = Path(directory)

    def _open(self):
        url = self.asset.url
        for _ in range(4):
            parsed = urlsplit(url)
            if parsed.scheme != "https" or parsed.netloc not in {
                "github.com",
                "release-assets.githubusercontent.com",
                "objects.githubusercontent.com",
            }:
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
            self.directory.mkdir(parents=True, exist_ok=True)
            with (
                self._open() as response,
                tempfile.NamedTemporaryFile(dir=self.directory, suffix=".part", delete=False) as out,
            ):
                part = Path(out.name)
                count = 0
                digest = hashlib.sha256()
                for chunk in response.iter_content(131072):
                    if self.isInterruptionRequested():
                        return
                    count += len(chunk)
                    if count > self.asset.size:
                        raise ValueError("Tamanho divergente")
                    digest.update(chunk)
                    out.write(chunk)
                    self.progress.emit(min(99, 100 * count // self.asset.size))
            if count != self.asset.size or digest.hexdigest() != self.asset.digest:
                raise ValueError("Arquivo incompleto ou alterado")
            if self.isInterruptionRequested():
                return
            dest = self.directory / f"NetworkDiagnosticSuite-{self.asset.tag}-{part.stem}.exe"
            os.replace(part, dest)
            self.progress.emit(100)
            self.downloaded.emit(str(dest))
        except (requests.RequestException, OSError, ValueError, KeyError):
            self.error.emit(
                "Falha no download ou na verificação de integridade. O arquivo foi descartado."
            )
        finally:
            if part is not None:
                try:
                    part.unlink(missing_ok=True)
                except OSError:
                    pass
