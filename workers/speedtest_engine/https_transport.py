"""Transporte das transferências HTTPS do speedtest-cli 2.1.3."""

import secrets
import ssl
import time
from threading import Lock
from urllib.parse import urlsplit, urlunsplit
from urllib.request import OpenerDirector, Request, getproxies

import urllib3

from constants import APP_VERSION

from .diagnostics import InvalidTransfer, Rejected, validate_download

EDGE_UPLOAD = "https://speed.cloudflare.com/__up"
EDGE_DOWNLOAD = "https://speed.cloudflare.com/__down"


class PhaseMeter:
    """Taxa parcial dos bytes desta etapa. O resultado final vem do motor."""

    def __init__(self, phase, notify, clock=time.monotonic):
        self.phase = phase
        self.notify = notify
        self.clock = clock
        self.start = None
        self.last = None
        self.total = 0
        self.lock = Lock()

    def begin(self):
        self.start = self.last = self.clock()

    def record(self, count):
        if not count or self.notify is None:
            return
        with self.lock:
            self.total += count
            now = self.clock()
            if self.start is None or now - self.last < 0.20:
                return
            self.last = now
            self.notify(self.phase, self.total * 8 / (now - self.start) / 1_000_000)


class UploadBody:
    def __init__(self, source, meter):
        self.source = source
        self.meter = meter
        self.total = source.total
        # Alguns tamanhos da biblioteca diferem do buffer realmente gerado.
        with source.data.getbuffer() as view:
            self.length = len(view)

    def __len__(self):
        return self.length

    def read(self, size=10240):
        chunk = self.source.read(size)
        self.meter.record(len(chunk))
        return chunk


def origin(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.username is not None or not parts.hostname:
        raise ValueError("Endereço de medição inválido.")
    return parts.hostname, parts.port or 443


class PersistentHTTPS:
    """Um pool limitado ao servidor escolhido, sem repetição nem redirecionamento."""

    def __init__(self, url, limit, context=None, *, timeout=None):
        self.endpoint = origin(url)
        self.pool = urllib3.HTTPSConnectionPool(
            *self.endpoint,
            maxsize=limit,
            block=True,
            timeout=timeout or urllib3.Timeout(connect=5, read=8),
            retries=False,
            cert_reqs=ssl.CERT_REQUIRED,
            ssl_context=context or ssl.create_default_context(),
            blocksize=65536,
        )

    def open(self, request):
        if origin(request.full_url) != self.endpoint:
            raise OSError("Servidor divergente")
        url = urlsplit(request.full_url)
        path = url.path or "/"
        if url.query:
            path += "?" + url.query
        headers = dict(request.header_items())
        headers.update(
            {"Accept-Encoding": "identity", "User-Agent": f"NetworkDiagnosticSuite/{APP_VERSION}"}
        )
        if request.data is not None:
            headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
        response = self.pool.urlopen(
            request.get_method(),
            path,
            headers=headers,
            body=request.data,
            pool_timeout=10,
            redirect=False,
            retries=False,
            preload_content=False,
            decode_content=False,
        )
        if response.status != 200:
            response.close()
            response.release_conn()
            raise Rejected(response.status)
        return response

    def close(self):
        self.pool.close()


def make_transport(client, limit, enabled):
    # Preserva o transporte fornecido pelo chamador e as políticas locais de proxy.
    if enabled and isinstance(client._opener, OpenerDirector):
        if direct_connection():
            return PersistentHTTPS(client.best["url"], limit)
    return None


def check_download(server, parallel=False):
    """Prova curta de download. As amostras ficam fora da taxa e da latência sob carga."""
    endpoint = urlsplit(server.url)
    size = 500 if parallel else 350
    folder = endpoint.path.rpartition("/")[0]
    url = urlunsplit(
        (
            endpoint.scheme,
            endpoint.netloc,
            f"{folder}/random{size}x{size}.jpg",
            "x=" + secrets.token_hex(10),
            "",
        )
    )
    edge = server.url == EDGE_UPLOAD
    if edge:
        url = f"{EDGE_DOWNLOAD}?bytes=1024&nds={secrets.token_hex(10)}"
    pool = PersistentHTTPS(server.url, 1, timeout=urllib3.Timeout(connect=2, read=3))
    try:
        response = pool.open(Request(url, headers={"Cache-Control": "no-cache"}))
        try:
            data = response.read(1025 if edge else 1024)
            validate_download(response.headers, data)
            if edge and (not response.headers.get("cf-ray") or len(data) != 1024):
                raise InvalidTransfer("Amostra da rede alternativa incompatível")
            if len(data) < 1024:
                raise InvalidTransfer("Amostra de download incompleta")
        finally:
            response.close()
            response.release_conn()
    finally:
        pool.close()


def direct_connection():
    proxies = getproxies()
    return not (proxies.get("https") or proxies.get("all"))
