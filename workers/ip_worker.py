import ipaddress
import socket
import threading
import time

import psutil
import requests
from PySide6.QtCore import QThread, Signal


def active_interface():
    """A consulta de rota UDP não envia um pacote de aplicação."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("8.8.8.8", 80))
            address = probe.getsockname()[0]
        for name, addresses in psutil.net_if_addrs().items():
            if any(item.address == address for item in addresses):
                return name, address
        return "", address
    except OSError:
        return "", ""


class TrafficWorker(QThread):
    sample = Signal(dict)

    def __init__(self):
        super().__init__()
        self.stopping = threading.Event()

    def run(self):
        previous = None
        while not self.stopping.is_set():
            try:
                name, ip = active_interface()
                stats = psutil.net_io_counters(pernic=True).get(name)
                now = time.monotonic()
                down = up = None
                if stats and previous and (name, ip) == previous[:2]:
                    elapsed = now - previous[2]
                    rx = stats.bytes_recv - previous[3]
                    tx = stats.bytes_sent - previous[4]
                    if 0 < elapsed < 4 and min(rx, tx) >= 0:
                        down = rx * 8 / elapsed / 1e6
                        up = tx * 8 / elapsed / 1e6
                previous = (name, ip, now, stats.bytes_recv, stats.bytes_sent) if stats else None
                self.sample.emit(dict(name=name, ip=ip, down=down, up=up, time=now))
            except (OSError, psutil.Error, RuntimeError):
                previous = None
                self.sample.emit(dict(name="", ip="", down=None, up=None, time=time.monotonic()))
            self.stopping.wait(1)

    def stop(self):
        self.stopping.set()


class NetworkStatusWorker(QThread):
    data_updated = Signal(dict)

    def __init__(self, interval=30, enabled=True):
        super().__init__()
        self.enabled = enabled
        self.interval = interval
        self._refresh = threading.Event()

    def configure(self, interval, enabled=True):
        self.enabled = enabled
        self.interval = interval
        self._refresh.set()

    def run(self):
        while not self.isInterruptionRequested():
            self._refresh.clear()
            if self.isInterruptionRequested():
                return
            if not self.enabled:
                self._refresh.wait()
                continue
            address = ""
            try:
                with requests.get(
                    "https://api.ipify.org", timeout=(3, 4), stream=True, allow_redirects=False
                ) as reply:
                    if reply.status_code == 200:
                        address = str(
                            ipaddress.ip_address(
                                next(reply.iter_content(65), b"").decode("ascii").strip()
                            )
                        )
            except (requests.RequestException, OSError, ValueError):
                pass
            if self.isInterruptionRequested():
                return
            if self._refresh.is_set():
                continue
            self.data_updated.emit(
                {"public_ip": address, "status": "Online" if address else "IP indisponível"}
            )
            self._refresh.wait(self.interval)

    def stop(self):
        self.requestInterruption()
        self._refresh.set()
