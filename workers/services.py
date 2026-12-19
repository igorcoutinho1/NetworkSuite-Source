"""Uma verificação de saúde opcional por equipamento cadastrado."""

import re
import time
from dataclasses import dataclass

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
    sock = QSslSocket() if secure else QTcpSocket()
    start = time.monotonic()

    def remaining():
        return max(0, 2200 - int((time.monotonic() - start) * 1000))

    def result(ok, text):
        return Health(ok, text, (time.monotonic() - start) * 1000)

    try:
        sock.setReadBufferSize(4096)
        if secure:
            sock.setPeerVerifyMode(QSslSocket.VerifyPeer)
            sock.connectToHostEncrypted(host, service.port)
            if not sock.waitForEncrypted(remaining()):
                return result(False, "Falha de conexão TLS")
        else:
            sock.connectToHost(host, service.port)
            if not sock.waitForConnected(remaining()):
                return result(False, "Falha de conexão")
        if stop.is_set():
            return None
        if service.protocol == "TCP":
            return result(True, "Conectado")
        # Sem credenciais, cookies, redirecionamentos ou leitura do corpo da resposta.
        request = f"HEAD / HTTP/1.1\r\nHost: {host}:{service.port}\r\nConnection: close\r\n\r\n".encode(
            "ascii"
        )
        if sock.write(request) != len(request):
            return result(False, "Falha de envio")
        while not sock.canReadLine():
            if stop.is_set():
                return None
            if (
                not remaining()
                or sock.bytesAvailable() >= 4096
                or not sock.waitForReadyRead(remaining())
            ):
                return result(False, "Sem resposta HTTP")
        match = re.match(rb"HTTP/1\.[01] (\d{3})(?: |\r?\n)", bytes(sock.readLine(4096)))
        if not match:
            return result(False, "Resposta inválida")
        code = int(match[1])
        return result(200 <= code < 400, f"HTTP {code}")
    finally:
        sock.abort()
