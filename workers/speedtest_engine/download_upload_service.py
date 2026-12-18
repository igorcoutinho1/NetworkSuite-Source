import math
import threading
from time import perf_counter
from urllib.parse import urlsplit

from speedtest import SpeedtestUploadTimeout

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
            data = self.stream.read(size)
        except Exception:
            self.tracker.mark_failure()
            self.stream.close()
            raise
        self.received += len(data)
        if not self.download and not self.received:
            self.tracker.mark_failure()
        if self.download and not data:
            expected = getattr(self.stream, "headers", {}).get("Content-Length")
            if not self.received or (expected and str(self.received) != str(expected)):
                self.tracker.mark_failure()
        return data

    def close(self):
        self.stream.close()


class CheckedOpener:
    def __init__(self, opener, cancelled, on_first):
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
                if self.attempts == 1 and self.on_first:
                    self.on_first()
            reply = self.opener.open(request, *args, **kwargs)
            if (
                getattr(reply, "status", 200) != 200
                or urlsplit(getattr(reply, "url", request.full_url)).scheme != "https"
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
    def __init__(self):
        self.records = {}

    def measure(self, client, phase, cancelled, on_first=None):
        # A API pública da versão 2.1.3 omite a contagem de falhas HTTP.
        original = client._opener
        tracker = CheckedOpener(original, cancelled, on_first)
        client._opener = tracker
        try:
            limit = max(1, min(int(client.config["threads"][phase]), 16))
            started = perf_counter()
            bps = getattr(client, phase)(threads=limit)
            elapsed = perf_counter() - started
        finally:
            client._opener = original
        if cancelled():
            raise InterruptedError
        size = client.results.bytes_received if phase == "download" else client.results.bytes_sent
        self.records[phase] = dict(
            bytes=size, seconds=elapsed, attempts=tracker.attempts, failures=tracker.failures
        )
        if not math.isfinite(bps) or bps <= 0 or size <= 0:
            raise InvalidTransfer(f"Sem dados válidos no {phase}. Tente outro servidor.")
        if tracker.failures:
            raise InvalidTransfer(
                f"Falha parcial no {phase} ({tracker.failures} de {tracker.attempts} solicitações). Repita o teste ou troque de servidor."
            )
        return bps_to_mbps(bps)
