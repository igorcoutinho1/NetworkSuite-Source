import math
import threading
from collections import Counter
from time import perf_counter
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, OpenerDirector

from speedtest import SpeedtestUploadTimeout

from .diagnostics import InvalidTransfer, Rejected, describe, validate_download
from .https_transport import PersistentHTTPS, PhaseMeter, UploadBody, make_transport
from .utils import bps_to_mbps


class NoRedirect(HTTPRedirectHandler):
    handler_order = 100

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        fp.close()
        raise Rejected(code)


class CheckedResponse:
    """O speedtest-cli absorve erros de leitura. Conte-os antes dessa etapa."""

    def __init__(self, stream, tracker, download):
        self.stream = stream
        self.tracker = tracker
        self.download = download
        self.received = 0

    def read(self, size=-1):
        try:
            # O cliente lê só 11 bytes da confirmação. Consuma confirmações
            # pequenas por inteiro para que o socket possa voltar ao pool.
            if not self.download and isinstance(self.tracker.opener, PersistentHTTPS):
                size = 4096
            data = self.stream.read(size)
            if not self.received:
                headers = getattr(self.stream, "headers", {})
                if self.download:
                    validate_download(headers, data)
                elif not data:
                    raise InvalidTransfer("Confirmação de upload vazia")
                elif "html" in headers.get("Content-Type", "").lower() or data.lstrip().startswith(b"<"):
                    raise InvalidTransfer(
                        "O servidor devolveu uma página em vez da confirmação de upload"
                    )
        except Exception as exc:
            self.tracker.mark_failure(describe(exc))
            self.close()
            raise OSError("Falha de leitura") from None
        self.received += len(data)
        if self.download:
            self.tracker.meter.record(len(data))
        if self.download and not data:
            expected = getattr(self.stream, "headers", {}).get("Content-Length")
            if self.received < 1024 or (expected and str(self.received) != str(expected)):
                self.tracker.mark_failure("Download incompleto")
        return data

    def close(self):
        self.stream.close()
        if isinstance(self.tracker.opener, PersistentHTTPS):
            self.stream.release_conn()


class CheckedOpener:
    def __init__(self, opener, cancelled, on_first, meter):
        self.meter = meter
        self.on_first = on_first
        self.cancelled = cancelled
        self.opener = opener
        self.lock = threading.Lock()
        self.attempts = 0
        self.failures = 0
        self.causes = Counter()

    def mark_failure(self, reason):
        with self.lock:
            self.failures += 1
            self.causes[reason] += 1

    def open(self, request, *args, **kwargs):
        try:
            if self.cancelled():
                raise InterruptedError
            if urlsplit(request.full_url).scheme != "https":
                raise OSError("Servidor sem HTTPS")
            with self.lock:
                self.attempts += 1
                if self.attempts == 1:
                    self.meter.begin()
                    if self.on_first:
                        self.on_first()
            if request.data is not None:
                request.data = UploadBody(request.data, self.meter)
                request.add_header("Content-length", str(len(request.data)))
            reply = self.opener.open(request, *args, **kwargs)
            if getattr(reply, "status", 200) != 200 or (
                not isinstance(self.opener, PersistentHTTPS)
                and urlsplit(getattr(reply, "url", request.full_url)).scheme != "https"
            ):
                reply.close()
                if getattr(reply, "status", 200) != 200:
                    raise Rejected(reply.status)
                raise InvalidTransfer("Redirecionamento para fora de HTTPS recusado")
            return CheckedResponse(reply, self, request.data is None)
        except SpeedtestUploadTimeout:
            # O próprio motor encerra os envios ao esgotar a janela de medição.
            raise
        except Exception as exc:
            self.mark_failure(describe(exc))
            raise OSError("Falha na transferência") from exc


class DownloadUploadService:
    def __init__(self, notify=None):
        self.notify = notify
        self.persistent = True
        self.records = {}
        self.failed_record = {}

    def measure(self, client, phase, cancelled, on_first=None):
        # A API pública da versão 2.1.3 omite a contagem de falhas HTTP.
        original = client._opener
        limit = max(1, min(int(client.config["threads"][phase]), 16))
        pool = make_transport(client, limit, self.persistent)
        if (
            pool is None
            and isinstance(original, OpenerDirector)
            and not any(isinstance(h, NoRedirect) for h in original.handlers)
        ):
            original.add_handler(NoRedirect())
        tracker = CheckedOpener(pool or original, cancelled, on_first, PhaseMeter(phase, self.notify))
        client._opener = tracker
        try:
            started = perf_counter()
            bps = getattr(client, phase)(threads=limit)
            elapsed = perf_counter() - started
        finally:
            client._opener = original
            if pool is not None:
                pool.close()
        if cancelled():
            raise InterruptedError
        size = client.results.bytes_received if phase == "download" else client.results.bytes_sent
        self.records[phase] = dict(
            bytes=size,
            seconds=elapsed,
            attempts=tracker.attempts,
            failures=tracker.failures,
            pooled=pool is not None,
        )
        self.failed_record = self.records[phase]
        if tracker.causes:
            cause = tracker.causes.most_common(1)[0][0]
            raise InvalidTransfer(cause)
        if not tracker.attempts:
            raise InvalidTransfer("A janela do teste terminou antes da primeira requisição")
        if size <= 0:
            raise InvalidTransfer("A etapa terminou sem transferir bytes")
        if not math.isfinite(bps) or bps <= 0:
            raise InvalidTransfer("Taxa inválida para o tempo e volume medidos")
        self.failed_record = {}
        if self.notify:
            self.notify(phase, bps_to_mbps(bps))
        return bps_to_mbps(bps)
