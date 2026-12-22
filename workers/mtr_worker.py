# workers/mtr_worker.py
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from typing import Any

from PySide6.QtCore import QThread, Signal

from workers.native_tools import (
    parse_rtt,
    ping_command,
    process_options,
    reap,
    stop_process,
    trace_command,
)
from workers.tracert_worker import parse_hop


def ping_single_hop(data: dict) -> dict:
    """Função isolada para executar um único ping. Usada pelo ThreadPool."""
    if data["ip"] == "Timeout":
        return data

    # Tenta resolver o Hostname apenas uma vez (no primeiro ciclo do ping)
    if not data.get("resolved_name"):
        try:
            # Como estamos em um ThreadPool, isso não travará a interface nem os outros saltos!
            hostname = socket.gethostbyaddr(data["ip"])[0]
            data["display_name"] = f"{hostname} [{data['ip']}]"
        except OSError:
            # Se falhar ou não tiver DNS reverso, mantém apenas o IP
            data["display_name"] = data["ip"]
        data["resolved_name"] = True

    try:
        proc = subprocess.Popen(
            ping_command(data["ip"], 1),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            **process_options(),
        )
        try:
            out, _ = proc.communicate(timeout=4)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            out = ""
        data["sent"] += 1
        ms = parse_rtt(out)
        if ms is not None:
            data["recv"] += 1
            if data["recv"] > 1 and data["last"] != "-":
                data["jitter"] = round(abs(ms - data["last"]), 3)
            data["last"] = ms
            data["total"] = data.get("total", 0) + ms
            data["best"] = ms if data["recv"] == 1 else min(data["best"], ms)
            data["worst"] = max(data["worst"], ms)
            data["avg"] = round(data["total"] / data["recv"], 3)
            data["status"] = "Online"
        else:
            data["last"] = "-"
            data["status"] = "Falha"
        data["loss"] = round(100 * (data["sent"] - data["recv"]) / data["sent"])
    except OSError:
        data["status"] = "Erro"

    return data


class MTRWorker(QThread):
    """Worker MTR com paralelismo real via ThreadPoolExecutor."""

    hop_discovered = Signal(dict)
    stats_updated = Signal(dict)
    error = Signal(str)

    def __init__(self, host: str) -> None:
        super().__init__()
        self.stopped = Event()
        self.host = host
        self._is_running = True
        self.tracert_proc = None
        self.hops: dict[int, dict[str, Any]] = {}

    def run(self) -> None:
        try:
            self.tracert_proc = proc = subprocess.Popen(
                trace_command(self.host, quick=True),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                **process_options(),
            )
        except FileNotFoundError:
            self.error.emit("Instale o utilitário traceroute para acompanhar a rota neste sistema.")
            return
        except (ValueError, OSError):
            self.error.emit("Confira o destino e o acesso ao utilitário de rota.")
            return
        try:
            while self._is_running:
                line = proc.stdout.readline()
                if not line or not self._is_running:
                    break
                hop = parse_hop(line)
                if not hop:
                    continue
                number = int(hop["hop"])
                ip = hop["ip"] if hop["ip"] != "-" else "Timeout"
                data = dict(
                    hop=number,
                    ip=ip,
                    display_name=ip,
                    sent=0,
                    recv=0,
                    loss=0,
                    best=0,
                    avg=0,
                    worst=0,
                    last=0,
                    jitter=0,
                    status="Iniciando",
                    resolved_name=False,
                )
                self.hops[number] = data
                self.hop_discovered.emit(data.copy())
                if ip == self.host or number >= 30:
                    break
        finally:
            reap(proc)
            self.tracert_proc = None
        if not self.hops:
            if self._is_running:
                self.error.emit("Nenhum salto encontrado. Verifique o destino.")
            return

        with ThreadPoolExecutor(max_workers=30) as executor:
            while self._is_running:
                futures = {
                    hop_num: executor.submit(ping_single_hop, data)
                    for hop_num, data in self.hops.items()
                }

                for future in futures.values():
                    if not self._is_running:
                        break
                    updated_data = future.result()
                    self.stats_updated.emit(updated_data.copy())

                self.stopped.wait(1)

    def stop(self) -> None:
        self._is_running = False
        self.stopped.set()
        stop_process(self.tracert_proc)
