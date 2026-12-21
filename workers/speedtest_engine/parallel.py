"""Medição HTTPS por tempo, sem a fila de tamanhos predefinida pelo speedtest-cli."""

import re
import secrets
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from time import perf_counter
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, getproxies

import urllib3

from .diagnostics import InvalidTransfer, describe, validate_download
from .https_transport import EDGE_UPLOAD, PersistentHTTPS, PhaseMeter

WINDOW = 8.0
MAX_BYTES = 1_000_000_000
MAX_REQUESTS = 256
MAX_IMAGE = 16_000_000
DIMENSIONS = (500, 750, 1500, 2500)
SIZES = (128_000, 512_000, 2_000_000, 4_000_000)
STREAMS = (1, 4, 8)


class Body:
    """Cada fluxo mantém um cursor próprio no mesmo bloco imutável."""

    def __init__(self, payload, check):
        self.payload = memoryview(payload)
        self.check = check
        self.pos = 0

    def __len__(self):
        return len(self.payload)

    def read(self, size=65536):
        self.check()
        start = self.pos
        self.pos = min(len(self.payload), self.pos + size) if size >= 0 else len(self.payload)
        return self.payload[start : self.pos]


def transfer(pool, url, payload, check, *, edge_size=None):
    headers = {"Cache-Control": "no-cache, no-store"}
    body = None
    if payload is not None:
        body = Body(payload, check)
        headers["Content-length"] = str(len(body))
        if edge_size is not None:
            headers["Content-type"] = "application/octet-stream"
    reply = pool.open(Request(url, data=body, headers=headers))
    try:
        check()
        content_type = reply.headers.get("Content-Type", "").lower()
        if (
            "html" in content_type
            or reply.headers.get("Content-Encoding", "identity").lower() != "identity"
        ):
            raise InvalidTransfer("O servidor retornou uma resposta incompatível.")
        if edge_size is not None and not reply.headers.get("cf-ray"):
            raise InvalidTransfer("A rede alternativa não confirmou a resposta")
        if body is not None:
            ack = reply.read(4097)
            check()
            if edge_size is not None:
                # __up confirma o POST por HTTP, sem o campo size do upload.php.
                if body.pos != len(body) or len(ack) > 4096 or ack.lstrip().startswith(b"<"):
                    raise InvalidTransfer("A rede alternativa não confirmou o upload")
                return len(body)
            match = re.fullmatch(rb"size=(\d{1,10})", ack.strip())
            if (
                body.pos < len(body)
                or len(ack) > 4096
                or not (match and int(match[1]) == len(body) or ack.strip().lower() == b"ok")
            ):
                raise InvalidTransfer("O servidor não confirmou o volume do upload.")
            return len(body)
        total = 0
        declared = reply.headers.get("Content-Length")
        if declared and (
            not str(declared).isdigit() or len(str(declared)) > 12 or int(declared) > MAX_IMAGE
        ):
            raise InvalidTransfer("Tamanho de download incompatível.")
        while chunk := reply.read(131072):
            check()
            if not total:
                validate_download(reply.headers, chunk)
            total += len(chunk)
            if total > (edge_size or MAX_IMAGE):
                raise InvalidTransfer("Resposta acima do limite do teste.")
        if not total:
            raise InvalidTransfer("Resposta vazia do servidor")
        if (
            total < 1024
            or (declared and total != int(declared))
            or (edge_size is not None and total != edge_size)
        ):
            raise InvalidTransfer("Download incompleto.")
        return total
    finally:
        reply.close()
        reply.release_conn()


def check_upload(server, cancelled):
    """Uma única confirmação de 32 KiB, sem salvar nem estimar Mbps."""

    def check():
        if cancelled():
            raise InterruptedError

    check()
    pool = PersistentHTTPS(server.url, 1, timeout=urllib3.Timeout(connect=2, read=3))
    try:
        payload = b"content1=" + b"x" * (32768 - 9)
        if server.url == EDGE_UPLOAD:
            return transfer(pool, server.url, payload, check, edge_size=len(payload))
        return transfer(pool, server.url, payload, check)
    finally:
        pool.close()


class ParallelHTTPS:
    def __init__(self, streams, notify=None):
        if type(streams) is not int or streams not in STREAMS:
            raise ValueError("Quantidade de conexões inválida.")
        self.streams = streams
        self.notify = notify
        self.records = {}
        self.failed_record = {}

    def measure(self, target, phase, cancelled, on_first=None):
        if phase not in ("download", "upload"):
            raise ValueError("Etapa inválida.")
        proxies = getproxies()
        if proxies.get("https") or proxies.get("all"):
            raise InvalidTransfer(
                "Há um proxy configurado. Use o modo clássico para respeitar a rota do sistema."
            )
        if cancelled():
            raise InterruptedError
        upload = phase == "upload"
        edge = target.url == EDGE_UPLOAD
        endpoint = urlsplit(target.url)
        folder = endpoint.path.rpartition("/")[0]
        nonce = secrets.token_hex(12)
        blocks = (
            [
                b"content1="
                + b"0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ" * ((n - 9) // 36)
                + b"0" * ((n - 9) % 36)
                for n in SIZES
            ]
            if upload
            else []
        )
        pool = PersistentHTTPS(target.url, self.streams)
        meter = PhaseMeter(phase, self.notify)
        lock = Lock()
        aborted = Event()
        total = reserved = attempts = active = peak = 0
        end = None
        failure = None

        def check():
            if cancelled() or aborted.is_set():
                raise InterruptedError
            if perf_counter() - start > WINDOW + 12:
                raise InvalidTransfer("O servidor excedeu o limite de tempo. Tente outro servidor.")

        def stream():
            nonlocal total, reserved, attempts, active, peak, end, failure
            level = 0
            try:
                while True:
                    check()
                    block = blocks[level] if upload else None
                    allowance = len(block) if upload else (SIZES[level] if edge else MAX_IMAGE)
                    with lock:
                        if (
                            attempts >= MAX_REQUESTS
                            or total + reserved + allowance > MAX_BYTES
                            or perf_counter() - start >= WINDOW
                        ):
                            return
                        reserved += allowance
                        attempts += 1
                        active += 1
                        peak = max(peak, active)
                        ticket = attempts
                    path = (
                        endpoint.path
                        if upload
                        else f"{folder}/random{DIMENSIONS[level]}x{DIMENSIONS[level]}.jpg"
                    )
                    query = f"nds={nonce}-{ticket}"
                    if edge and not upload:
                        path = "/__down"
                        query += f"&bytes={allowance}"
                    if upload and endpoint.query:
                        query = endpoint.query + "&" + query
                    url = urlunsplit((endpoint.scheme, endpoint.netloc, path, query, ""))
                    before = perf_counter()
                    if edge:
                        count = transfer(pool, url, block, check, edge_size=allowance)
                    else:
                        count = transfer(pool, url, block, check)
                    with lock:
                        finished = end = perf_counter()
                        total += count
                        reserved -= allowance
                        active -= 1
                    meter.record(count)
                    # Em links lentos, reduza os lotes para encurtar a última rodada.
                    elapsed = finished - before
                    if elapsed < 0.24:
                        level = min(level + 1, len(SIZES) - 1)
                    elif elapsed > 0.85:
                        level = max(0, level - 1)
            except Exception as exc:
                with lock:
                    if failure is None:
                        failure = exc
                    aborted.set()

        try:
            if on_first:
                on_first()
            meter.begin()
            start = perf_counter()
            with ThreadPoolExecutor(
                max_workers=self.streams, thread_name_prefix="speed-https"
            ) as workers:
                tasks = [workers.submit(stream) for _ in range(self.streams)]
                for task in tasks:
                    task.result()
        finally:
            pool.close()
        if cancelled() or isinstance(failure, InterruptedError):
            raise InterruptedError
        seconds = (end if end is not None and failure is None else perf_counter()) - start
        record = dict(
            bytes=total,
            seconds=seconds,
            attempts=attempts,
            limit=self.streams,
            peak=peak,
            failures=int(failure is not None),
            pooled=True,
        )
        if failure is not None:
            self.failed_record = record
            raise InvalidTransfer(describe(failure)) from failure
        if not total or seconds <= 0:
            raise InvalidTransfer("A etapa terminou sem uma transferência completa")
        self.records[phase] = record
        result = total * 8 / seconds / 1_000_000
        if self.notify:
            self.notify(phase, result)
        return result
