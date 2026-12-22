"""Cliente TCP para um servidor iPerf3 indicado pelo operador."""

import ipaddress
import json
import math
import os
import socket
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import Event

import psutil
from PySide6.QtCore import QThread, Signal

from workers.native_tools import WINDOWS, process_options

NETWORKS = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
DURATIONS = (5, 10, 20)
FLOWS = (1, 4)
CAPS = (0, 100, 250, 500, 1000)
BINARY = "iperf3.exe" if WINDOWS else "iperf3"
MISSING = "Selecione o executável local do iPerf3 em Configurar iPerf3."
BAD_RESULT = "Resultado incompleto ou incompatível. Confira a versão do iPerf3 nos dois computadores."
CHANGED = "A interface ou o IP de origem mudou. Repita o teste com a mesma conexão."
MAX_OUTPUT = 512 * 1024


class LanError(Exception):
    pass


@dataclass(frozen=True)
class Plan:
    host: str
    port: int = 5201
    seconds: int = 5
    streams: int = 1
    cap: int = 0

    def __post_init__(self):
        try:
            addr = ipaddress.IPv4Address(self.host)
        except ipaddress.AddressValueError as exc:
            raise LanError("Informe o IPv4 privado do servidor, por exemplo 192.168.1.20.") from exc
        if not isinstance(self.host, str) or not any(
            n.network_address < addr < n.broadcast_address for n in NETWORKS
        ):
            raise LanError("Use o IPv4 de outro equipamento em uma rede privada autorizada.")
        if (
            type(self.port) is not int
            or not 1 <= self.port <= 65535
            or any(
                type(v) is not int or v not in choices
                for v, choices in ((self.seconds, DURATIONS), (self.streams, FLOWS), (self.cap, CAPS))
            )
        ):
            raise LanError("Confira a porta e os parâmetros do teste.")


@dataclass(frozen=True)
class Link:
    name: str
    address: str


@dataclass(frozen=True)
class Reading:
    mbps: float
    size: int
    seconds: float
    retransmits: int | None
    samples: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class Result:
    plan: Plan
    link: Link
    started: float
    sent: Reading
    received: Reading


def locate(selected):
    if selected:
        candidates = [Path(selected)]
    elif WINDOWS:
        candidates = (
            [Path(os.environ["ProgramFiles"]) / "iperf3" / BINARY]
            if "ProgramFiles" in os.environ
            else []
        )
    else:
        candidates = [Path(d) / BINARY for d in ("/usr/bin", "/usr/local/bin")]
    for file in candidates:
        if not file.is_absolute() or file.name.lower() != BINARY:
            continue
        if WINDOWS and (file.drive.startswith("\\") or not file.drive):
            continue
        if file.is_file() and os.access(file, os.X_OK):
            resolved = file.resolve(strict=True)
            if WINDOWS and (resolved.drive.startswith("\\") or resolved.suffix.lower() != ".exe"):
                continue
            return str(resolved)
    raise LanError(MISSING)


def route(plan):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect((plan.host, plan.port))
        source = probe.getsockname()[0]
    names = []
    for name, items in psutil.net_if_addrs().items():
        for item in items:
            if item.family != socket.AF_INET:
                continue
            if plan.host in (item.address, item.broadcast):
                raise LanError(
                    "Escolha o IP de outro computador, fora dos endereços locais e de broadcast."
                )
            if item.address == source:
                names.append(name)
    if len(names) != 1 or ipaddress.IPv4Address(source).is_loopback:
        raise LanError("Não foi possível confirmar a interface até o servidor.")
    return Link(names[0], source)


def arguments(plan, link, reverse):
    args = [
        "-4",
        "-c",
        plan.host,
        "-B",
        link.address,
        "-p",
        str(plan.port),
        "-t",
        str(plan.seconds),
        "-P",
        str(plan.streams),
        "-i",
        "1",
        "-J",
        "--connect-timeout",
        "3500",
    ]
    if plan.cap:
        # O iPerf3 aplica o alvo -b a cada fluxo.
        args.extend(("-b", str(plan.cap * 1_000_000 // plan.streams)))
    if reverse:
        args.append("-R")
    return args


def explain(message):
    message = str(message).casefold()
    if "busy" in message:
        return "O servidor iPerf3 está ocupado. Aguarde o fim do outro teste."
    if "refused" in message:
        return "Conexão recusada. Confira se o servidor iPerf3 está ativo na porta escolhida."
    if "timed out" in message or "unreachable" in message:
        return "Servidor sem resposta. Confira o endereço, a rota e a porta autorizada."
    if "unknown option" in message or "unrecognized option" in message:
        return "Esta versão do iPerf3 não aceita as opções do teste. Confira a instalação local."
    return BAD_RESULT


def number(value):
    if type(value) not in (float, int) or not math.isfinite(value) or value < 0:
        raise ValueError
    return value


def parse_output(raw, plan, link, reverse):
    """Use a soma do receptor em ambos os sentidos, mesmo quando este PC envia."""
    try:
        obj = json.loads(raw)
        if "error" in obj:
            raise LanError(explain(obj["error"]))
        start = obj["start"]
        expected_rate = plan.cap * 1_000_000 // plan.streams
        test = start["test_start"]
        peers = start["connected"]
        if (
            test["protocol"] != "TCP"
            or test["reverse"] != int(reverse)
            or test.get("bidir")
            or test["num_streams"] != plan.streams
            or test["duration"] != plan.seconds
            or any(part.get("target_bitrate", expected_rate) != expected_rate for part in (start, test))
            or len(peers) != plan.streams
            or any(
                peer["local_host"] != link.address
                or peer["remote_host"] != plan.host
                or peer["remote_port"] != plan.port
                for peer in peers
            )
        ):
            raise ValueError
        end = obj["end"]
        received = end["sum_received"]
        size = received["bytes"]
        duration = number(received["seconds"])
        rate = number(received["bits_per_second"])
        if (
            type(size) is not int
            or size <= 0
            or rate <= 0
            or not plan.seconds * 0.9 <= duration <= plan.seconds + 5
        ):
            raise ValueError
        if not math.isclose(size * 8 / duration, rate, rel_tol=0.02):
            raise ValueError
        retrans = end["sum_sent"].get("retransmits")
        if retrans is not None and (type(retrans) is not int or retrans < 0):
            raise ValueError
        samples = []
        for row in obj.get("intervals", []):
            data = row["sum"]
            if data.get("omitted") or number(data["seconds"]) < 0.25:
                continue
            second = number(data["end"])
            if second > plan.seconds + 5 or (samples and second <= samples[-1][0]):
                raise ValueError
            samples.append((second, number(data["bits_per_second"]) / 1e6))
        return Reading(rate / 1e6, size, duration, retrans, tuple(samples))
    except (TypeError, ValueError, KeyError, AttributeError, OverflowError, RecursionError) as exc:
        raise LanError(BAD_RESULT) from exc


def client_environment():
    # O iPerf3 escolhido pelo usuário não precisa das credenciais do processo pai.
    allowed = {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "LANG", "TZ"}
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    if WINDOWS:
        env["PATH"] = str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32")
    else:
        env.update(PATH=os.defpath, LC_ALL="C")
    return env


def invoke(binary, args, stop, timeout):
    if stop.is_set():
        raise InterruptedError
    options = process_options()
    try:
        proc = subprocess.Popen(
            [binary, *args],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=str(Path(binary).parent),
            env=client_environment(),
            creationflags=options["creationflags"],
        )
    except OSError as exc:
        raise LanError(
            "O iPerf3 não iniciou. Verifique o executável e as bibliotecas da instalação."
        ) from exc

    # A espera síncrona pelo QProcess pode reter o GIL e atrasar a interface.
    # Drene os dois canais separadamente, com limite até para uma saída inválida.
    deadline = time.monotonic() + timeout
    with proc, ThreadPoolExecutor(max_workers=2) as readers:
        out = readers.submit(proc.stdout.read, MAX_OUTPUT + 1)
        err = readers.submit(proc.stderr.read, MAX_OUTPUT + 1)
        try:
            while proc.poll() is None:
                if stop.wait(0.05):
                    raise InterruptedError
                if time.monotonic() > deadline:
                    raise LanError("O teste excedeu o tempo previsto. Verifique o servidor iPerf3.")
                if any(f.done() and len(f.result()) > MAX_OUTPUT for f in (out, err)):
                    raise LanError(BAD_RESULT)
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait()
        output, errors = out.result(), err.result()
        if len(output) + len(errors) > MAX_OUTPUT:
            raise LanError(BAD_RESULT)
        if proc.returncode:
            raise LanError(explain((errors + output).decode("utf-8", "replace")))
        return output


class LanWorker(QThread):
    stage = Signal(bool, str)
    measured = Signal(bool, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cancel = Event()
        self.result = None
        self.error = ""

    def begin(self, plan, selected=""):
        self.plan = plan
        self.selected = selected
        self.result = None
        self.error = ""
        self.cancel.clear()
        self.start()

    def stop(self):
        self.cancel.set()

    def run(self):
        try:
            plan = self.plan
            binary = locate(self.selected)
            link = route(plan)
            started = time.time()
            values = []
            for reverse in (False, True):
                if self.cancel.is_set():
                    return
                if reverse and route(plan) != link:
                    raise LanError(CHANGED)
                self.stage.emit(reverse, link.name)
                raw = invoke(binary, arguments(plan, link, reverse), self.cancel, plan.seconds + 10)
                if self.cancel.is_set():
                    return
                if route(plan) != link:
                    raise LanError(CHANGED)
                reading = parse_output(raw, plan, link, reverse)
                self.measured.emit(reverse, reading)
                values.append(reading)
                if not reverse and self.cancel.wait(0.35):
                    return
            self.result = Result(plan, link, started, *values)
        except InterruptedError:
            self.cancel.set()
        except LanError as exc:
            self.error = str(exc)
        except (OSError, psutil.Error, ValueError, RuntimeError):
            self.error = "Confira a instalação do iPerf3 e a rota até o servidor."
