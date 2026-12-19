"""Uma verificação de saúde opcional por equipamento cadastrado."""

import re
import time
from dataclasses import dataclass

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtNetwork import QSslSocket, QTcpSocket

PROTOCOLS = {"HTTPS": 443, "HTTP": 80, "TCP": 443}


@dataclass(frozen=True)
class Service:
    protocol: str
    port: int

    def __post_init__(self):
        if self.protocol not in PROTOCOLS or type(self.port) is not int or not 1 <= self.port <= 65535:
            raise ValueError("Serviço ou porta inválida.")


@dataclass(frozen=True)
class Health:
    ok: bool | None
    detail: str
    ms: float | None = None


def check_service(device, service, stop):
    from workers.device_history import clean_host

    host = clean_host(device.host)
    secure = service.protocol == "HTTPS"
    if stop.is_set():
        return None
    if secure and not QSslSocket.supportsSsl():
        return Health(None, "TLS indisponível")
    # O loop local libera o interpretador enquanto o sistema espera por eventos de rede.
    loop = QEventLoop()
    timer = QTimer()
    sock = QSslSocket() if secure else QTcpSocket()
    start = time.monotonic()
    result = None

    def finish(ok, message):
        nonlocal result
        if result is None:
            result = Health(ok, message, (time.monotonic() - start) * 1000)
            loop.quit()

    def deadline():
        if stop.is_set():
            loop.quit()
        elif time.monotonic() - start >= 2.2:
            finish(False, "Tempo esgotado")

    def connected():
        if stop.is_set():
            loop.quit()
            return
        if service.protocol == "TCP":
            finish(True, "Conectado")
            return
        request = f"HEAD / HTTP/1.1\r\nHost: {host}:{service.port}\r\nConnection: close\r\n\r\n".encode(
            "ascii"
        )
        if sock.write(request) != len(request):
            finish(False, "Falha de envio")

    def read_status():
        if result is not None:
            return
        if not sock.canReadLine():
            if sock.bytesAvailable() >= 4096:
                finish(False, "Resposta inválida")
            return
        match = re.match(rb"HTTP/1\.[01] (\d{3})(?: |\r?\n)", bytes(sock.readLine(4096)))
        if not match:
            finish(False, "Resposta inválida")
            return
        code = int(match[1])
        finish(200 <= code < 400, f"HTTP {code}")

    def failed(*_):
        finish(False, "Falha de conexão TLS" if secure else "Falha de conexão")

    available = sock.encrypted if secure else sock.connected
    hooks = [
        (available, connected),
        (sock.readyRead, read_status),
        (sock.errorOccurred, failed),
        (timer.timeout, deadline),
    ]
    for signal, slot in hooks:
        signal.connect(slot)
    try:
        sock.setReadBufferSize(4096)
        timer.start(50)
        if secure:
            sock.setPeerVerifyMode(QSslSocket.VerifyPeer)
            sock.connectToHostEncrypted(host, service.port)
        else:
            sock.connectToHost(host, service.port)
        if result is None and not stop.is_set():
            loop.exec()
        return None if stop.is_set() else result
    finally:
        timer.stop()
        for signal, slot in hooks:
            signal.disconnect(slot)
        sock.abort()
