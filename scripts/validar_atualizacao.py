"""Ensaio completo do atualizador com HTTPS local. Não instala pacotes nem usa o perfil do operador."""

import hashlib
import ipaddress
import json
import os
import shutil
import ssl
import sys
import time
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

import requests
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication

from constants import APP_VERSION
from ui import about_window
from workers import update_worker as update


def tls(folder):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
            critical=False,
        )
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    public, private = folder / "test.crt", folder / "test.key"
    public.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    private.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(public, private)
    private.unlink()
    return context, public


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def exercise(folder, package):
    app = QApplication.instance() or QApplication([])
    target = folder / "downloads"
    target.mkdir()
    previous = target / "versao-anterior"
    previous.write_bytes(b"anterior")
    tag = "v" + APP_VERSION
    base = f"https://github.com/{update.REPOSITORY}/releases/download/{tag}/"
    assets = []
    for name in update.PACKAGES:
        if name == update.ARTIFACT:
            size, digest = package.stat().st_size, sha(package)
        else:
            size, digest = 1, hashlib.sha256(b"x").hexdigest()
        assets.append(
            dict(
                name=name,
                state="uploaded",
                size=size,
                digest="sha256:" + digest,
                browser_download_url=base + name,
            )
        )
    sums = "".join(f"{a['digest'][7:]}  {a['name']}\n" for a in assets).encode()
    expected = sha(package)
    assets.append(
        dict(
            name=update.SUMS,
            state="uploaded",
            size=len(sums),
            digest="sha256:" + hashlib.sha256(sums).hexdigest(),
            browser_download_url=base + update.SUMS,
        )
    )
    release = json.dumps(dict(tag_name=tag, assets=assets, draft=False, prerelease=False)).encode()

    class Handler(BaseHTTPRequestHandler):
        invalid = True

        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            if self.path == "/package":
                self.send_header("Content-Length", str(package.stat().st_size))
                self.end_headers()
                try:
                    with package.open("rb") as file:
                        self.wfile.write(file.read(131072))
                        time.sleep(0.15)
                        shutil.copyfileobj(file, self.wfile)
                except (ConnectionError, ssl.SSLError):
                    pass
                return
            payload = release if self.path == "/release" else (sums.upper() if self.invalid else sums)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    def finish(page):
        deadline = time.monotonic() + 45
        while page.busy and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.005)
        assert not page.busy, "Operação não concluída"
        app.processEvents()

    context, public = tls(folder)
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server, requests.Session() as session:
        session.trust_env = False
        server.socket = context.wrap_socket(server.socket, server_side=True)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def local(url, **kwargs):
            paths = {
                update.CHECK_URL: "release",
                base + update.SUMS: "manifest",
                base + update.ARTIFACT: "package",
            }
            path = paths[url]
            return session.get(
                f"https://127.0.0.1:{server.server_port}/{path}", verify=str(public), **kwargs
            )

        try:
            with (
                patch.object(update.requests, "get", side_effect=local),
                patch.object(about_window, "DOWNLOADS_DIR", target),
            ):
                page = about_window.AboutWindow()
                page.current_version = "v1.20.0"
                page.show()
                page.btn_check_update.click()
                finish(page)
                assert page.asset is None and "manifesto" in page.lbl_update_status.text().lower(), (
                    page.lbl_update_status.text()
                )
                Handler.invalid = False
                page.btn_check_update.click()
                finish(page)
                assert page.asset and page.asset.digest == expected, page.lbl_update_status.text()
                page.btn_download.click()

                def interrupt(progress):
                    if progress < 100:
                        page.btn_cancel.click()

                page.downloader_worker.progress.connect(interrupt)
                finish(page)
                page.downloader_worker.progress.disconnect(interrupt)
                assert "cancelado" in page.lbl_update_status.text().lower()
                assert list(target.iterdir()) == [previous]
                page.btn_download.click()
                finish(page)
                saved = [p for p in target.iterdir() if p != previous]
                assert len(saved) == 1 and sha(saved[0]) == expected and saved[0].suffix != ".part"
                assert page.progress_bar.value() == 100
                saved[0].unlink()
                assert list(target.iterdir()) == [previous] and previous.read_bytes() == b"anterior"
                page.close()
                print(
                    "HTTPS local OK · manifesto recusado, cancelamento, nova tentativa e arquivo anterior preservado"
                )
                print(f"SHA-256 local · {expected}")
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    package = Path(sys.argv[1]).resolve(strict=True)
    if package.name != update.ARTIFACT or package.stat().st_size <= 131072:
        raise ValueError("Use o pacote de homologação da plataforma atual.")
    with TemporaryDirectory() as temp:
        exercise(Path(temp), package)
