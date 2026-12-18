import math
import threading
from time import perf_counter
from urllib.parse import urlsplit

from speedtest import SpeedtestUploadTimeout

from .https_transport import PersistentHTTPS, PhaseMeter, UploadBody, make_transport
from .utils import bps_to_mbps


class InvalidTransfer(RuntimeError):
    pass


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
        except Exception:
            self.tracker.mark_failure()
            self.close()
            raise OSError("Falha de leitura") from None
        self.received += len(data)
        if self.download:
            self.tracker.meter.record(len(data))
        if not self.download and not self.received:
            self.tracker.mark_failure()
        if self.download and not data:
            expected = getattr(self.stream, "headers", {}).get("Content-Length")
            if not self.received or (expected and str(self.received) != str(expected)):
                self.tracker.mark_failure()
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

    def mark_failure(self):
        with self.lock:
            self.failures += 1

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
                raise OSError("Resposta de transferência inválida")
            return CheckedResponse(reply, self, request.data is None)
        except SpeedtestUploadTimeout:
            # O próprio motor encerra os envios ao esgotar a janela de medição.
            raise
        except Exception as exc:
            self.mark_failure()
            raise OSError("Falha na transferência") from exc


class DownloadUploadService:
    def __init__(self, notify=None):
        self.notify = notify
        self.persistent = True
        self.records = {}

    def measure(self, client, phase, cancelled, on_first=None):
        # A API pública da versão 2.1.3 omite a contagem de falhas HTTP.
        original = client._opener
        limit = max(1, min(int(client.config["threads"][phase]), 16))
        pool = make_transport(client, limit, self.persistent)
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
        if not math.isfinite(bps) or bps <= 0 or size <= 0:
            raise InvalidTransfer(f"Sem dados válidos no {phase}. Tente outro servidor.")
        if tracker.failures:
            raise InvalidTransfer(
                f"Falha parcial no {phase} ({tracker.failures} de {tracker.attempts} solicitações). Repita o teste ou troque de servidor."
            )
        if self.notify:
            self.notify(phase, bps_to_mbps(bps))
        return bps_to_mbps(bps)
