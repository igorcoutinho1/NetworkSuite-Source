"""Qualidade do caminho IPv4 ativo. Apenas timeouts confirmados entram na perda ICMP."""

import ctypes
import socket
import struct
import subprocess
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from threading import Event

import psutil
from PySide6.QtCore import QThread, Signal

from workers.connectivity_worker import dns_check
from workers.device_worker import classify
from workers.ip_worker import active_interface
from workers.ipv4_route import REFERENCE, current_route
from workers.native_tools import WINDOWS, process_options, tool
from workers.wifi_worker import WifiWorker

INTERVAL = 2
DURATION = 60
UNAVAILABLE = ("unknown", None)
TIMEOUT = ("miss", None)
GAP = "Leitura do Wi-Fi indisponível. Confira a conexão e as permissões."
OTHER = "A rota IPv4 não está no Wi-Fi identificado. Confira o cabo e a VPN."


def windows_echo(source, target):
    # O IPv4 de origem é explícito mesmo em máquinas com várias interfaces.
    dll = ctypes.WinDLL("iphlpapi.dll", use_last_error=True, winmode=0x800)
    ptr, word, dword = ctypes.c_void_p, ctypes.c_uint16, ctypes.c_uint32
    dll.IcmpCreateFile.restype = ptr
    dll.IcmpCloseHandle.argtypes = [ptr]
    send = dll.IcmpSendEcho2Ex
    send.argtypes = [ptr, ptr, ptr, ptr, dword, dword, ptr, word, ptr, ptr, dword, dword]
    send.restype = dword
    handle = dll.IcmpCreateFile()
    if not handle or handle == ptr(-1).value:
        return UNAVAILABLE
    try:
        address, remote = (int.from_bytes(socket.inet_aton(ip), "little") for ip in (source, target))
        reply = ctypes.create_string_buffer(256)
        payload = ctypes.create_string_buffer(b"NDS")
        count = send(
            handle, None, None, None, address, remote, payload, 3, None, reply, len(reply), 1000
        )
        if count:
            origin, status, ms = struct.unpack_from("=III", reply.raw)
            if not status and origin == remote:
                return "ok", float(ms)
        else:
            status = ctypes.get_last_error()
        return TIMEOUT if status == 11010 else UNAVAILABLE
    finally:
        dll.IcmpCloseHandle(handle)


def echo(path, target):
    name, source, gateway = path
    try:
        if WINDOWS:
            return windows_echo(source, target)
        probe = subprocess.run(
            [tool("ping"), "-4", "-n", "-I", name, "-c", "1", "-W", "1", target],
            capture_output=True,
            timeout=1.8,
            **process_options(),
        )
        return classify(probe.returncode, probe.stdout)
    except (OSError, subprocess.SubprocessError, AttributeError):
        return UNAVAILABLE


def tcp_check(source):
    try:
        with socket.create_connection((REFERENCE, 443), timeout=1, source_address=(source, 0)):
            return True
    except OSError:
        return False


def verified_path(data):
    name = data.get("Nome", data.get("Name", ""))
    src = data.get("IP Local da Máquina")
    route = current_route()
    if not name or not src or src == "—" or active_interface() != (name, src) or route.state != "ok":
        return None
    if (not WINDOWS and route.device != name) or (route.source and route.source != src):
        return None
    return name, src, route.gateway


@dataclass(frozen=True)
class Stats:
    replies: int
    missed: int
    unknown: int
    mean: float | None
    jitter: float | None

    @property
    def loss(self):
        n = self.replies + self.missed
        return self.missed * 100 / n if n else None


class Track:
    def __init__(self):
        self.replies = self.missed = self.unknown = self.pairs = 0
        self.total = self.variation = 0.0
        self.last = None

    def add(self, reading):
        state, value = reading
        if state == "ok":
            self.replies += 1
            self.total += value
            if self.last is not None:
                self.pairs += 1
                self.variation += abs(value - self.last)
        elif state == "miss":
            self.missed += 1
        else:
            self.unknown += 1
        self.last = value

    def stats(self):
        return Stats(
            self.replies,
            self.missed,
            self.unknown,
            self.total / self.replies if self.replies else None,
            self.variation / self.pairs if self.pairs else None,
        )


@dataclass(frozen=True)
class Point:
    elapsed: float
    signal: int | None
    local: tuple
    external: tuple
    note: str = ""
    tcp: bool | None = None


@dataclass(frozen=True)
class Result:
    started: float
    radio: dict
    local: Stats
    external: Stats
    dns: str
    samples: tuple[Point, ...]
    events: tuple
    gaps: int
    rounds: int
    tcp_ok: int
    slow_local: int
    slow_external: int
    dns_failures: int = 0
    dns_unknown: int = 0

    def assessment(self):
        a, b = self.local, self.external
        if self.gaps:
            return (
                "warning",
                f"Pausas de coleta após mudança de rota ou falha de leitura · {self.gaps}. Confira Eventos.",
            )
        if a.unknown or b.unknown:
            return "warning", "Há leituras inconclusivas. Confira o utilitário de ping e as permissões."
        if a.missed and not b.missed and b.replies:
            return "warning", "Só o roteador perdeu respostas ICMP. Ele pode limitar o ping."
        if a.missed:
            return (
                "warning",
                "Faltaram respostas ICMP no trecho local. Compare perto do roteador e por cabo.",
            )
        if b.missed:
            if self.tcp_ok:
                return (
                    "warning",
                    f"Sem resposta externa ao ping em {b.missed} rodadas. TCP 443 respondeu em {self.tcp_ok}.",
                )
            return "warning", "Faltaram respostas externas. Compare outro destino em Conectividade."
        if self.dns_failures:
            return (
                "warning",
                f"Os dois pings responderam. Falhas de DNS registradas · {self.dns_failures}.",
            )
        if self.dns_unknown:
            return "warning", "Os dois pings responderam. Houve consulta DNS inconclusiva."
        if self.slow_local:
            return (
                "warning",
                f"Roteador acima de 30 ms em {self.slow_local} rodadas. Compare perto dele.",
            )
        if self.slow_external:
            return (
                "warning",
                f"Internet acima de 100 ms em {self.slow_external} rodadas. Confira outros destinos.",
            )
        return "good", "Roteador e internet responderam em todas as rodadas."


def advice(point):
    if point.note:
        return point.note
    if point.external[0] != "ok":
        if point.external[0] == "unknown" and point.tcp:
            return "TCP 443 respondeu. Não foi possível medir ICMP externo."
        if point.tcp:
            return "TCP 443 respondeu. O destino externo pode limitar o ICMP."
        if point.local[0] == "ok":
            return "O roteador respondeu. Sem confirmação externa por ICMP ou TCP 443."
        return "Sem confirmação dos dois destinos. Confira o Wi-Fi e as permissões de ping."
    if point.local[0] != "ok":
        return "A internet respondeu. O roteador pode limitar o ICMP."
    if point.local[1] > 30:
        return "Resposta local acima de 30 ms. Repita perto do roteador para comparar."
    if point.external[1] > 100:
        return "Resposta externa acima de 100 ms. Compare com outro destino em Conectividade."
    return "Roteador e internet responderam."


class Session:
    def __init__(self):
        self.started = time.time()
        self.local, self.external = Track(), Track()
        self.samples = deque(maxlen=120)
        self.events = deque(maxlen=30)
        self.dns = "—"
        self.dns_failures = self.dns_unknown = 0
        self.gaps = self.rounds = 0
        self.previous = None
        self.tcp_ok = self.slow_local = self.slow_external = 0

    def record_dns(self, reading):
        self.dns = reading.detail + " · " + reading.duration
        self.dns_failures += int(reading.ok is False)
        self.dns_unknown += int(reading.ok is None)

    def record(self, radio, point):
        self.local.add(point.local)
        self.external.add(point.external)
        self.rounds += 1
        self.samples.append(point)
        self.tcp_ok += int(point.tcp is True and point.external[0] == "miss")
        self.slow_local += int((point.local[1] or 0) > 30)
        self.slow_external += int((point.external[1] or 0) > 100)
        state = (point.note, point.local[0], point.external[0], point.tcp, advice(point))
        if point.note and (not self.previous or not self.previous[0]):
            self.gaps += 1
        if state != self.previous:
            note = advice(point)
            if (
                point.local[0] == point.external[0] == "ok"
                and point.local[1] <= 30
                and point.external[1] <= 100
            ):
                note = "Ambos responderam." if self.previous else "Início da medição."
            self.events.append((point.elapsed, note))
        self.previous = state
        return Result(
            self.started,
            radio,
            self.local.stats(),
            self.external.stats(),
            self.dns,
            tuple(self.samples),
            tuple(self.events),
            self.gaps,
            self.rounds,
            self.tcp_ok,
            self.slow_local,
            self.slow_external,
            self.dns_failures,
            self.dns_unknown,
        )


class WifiQualityWorker(QThread):
    progress = Signal(object)
    error = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cancel = Event()
        self.continuous = False

    def begin(self, continuous):
        self.continuous = continuous
        self.cancel.clear()
        self.start()

    def stop(self):
        self.cancel.set()

    def run(self):
        reader = WifiWorker()
        session = Session()
        start = time.monotonic()
        identity = None
        next_dns = 0
        radio = {}
        with ThreadPoolExecutor(max_workers=3) as pool:
            while not self.cancel.is_set():
                tick = time.monotonic()
                elapsed = tick - start
                if not self.continuous and elapsed >= DURATION:
                    break
                note = ""
                try:
                    data = reader.read()
                    path = verified_path(data)
                    if not path:
                        note = OTHER
                    elif identity and identity != (path, data.get("SSID")):
                        note = "Rede, endereço ou gateway mudou. Aguardando a conexão inicial."
                except FileNotFoundError:
                    self.error.emit("Confira o netsh do Windows ou o nmcli do NetworkManager no Linux.")
                    return
                except (OSError, subprocess.SubprocessError, ValueError, psutil.Error):
                    note = GAP
                if self.cancel.is_set():
                    break
                if note and not identity:
                    self.error.emit(note)
                    return
                if not note:
                    identity = (path, data.get("SSID"))
                    radio = data
                    local = pool.submit(echo, path, path[2])
                    external = pool.submit(echo, path, REFERENCE)
                    dns = pool.submit(dns_check) if elapsed >= next_dns else None
                    a, b = local.result(), external.result()
                    tcp = tcp_check(path[1]) if b[0] != "ok" and not self.cancel.is_set() else None
                    if dns:
                        dns = dns.result()
                    if verified_path(data) != path:
                        note = OTHER
                    elif dns:
                        session.record_dns(dns)
                        next_dns = elapsed + 10
                if note:
                    point = Point(elapsed, None, UNAVAILABLE, UNAVAILABLE, note)
                else:
                    point = Point(elapsed, radio["signal_percent"], a, b, tcp=tcp)
                if not self.cancel.is_set():
                    self.progress.emit(session.record(radio, point))
                deadline = tick + INTERVAL
                if not self.continuous:
                    deadline = min(deadline, start + DURATION)
                self.cancel.wait(max(0, deadline - time.monotonic()))
