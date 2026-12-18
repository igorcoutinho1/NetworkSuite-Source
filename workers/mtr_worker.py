# workers/mtr_worker.py
import re
import socket
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from PySide6.QtCore import QThread, Signal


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

    # Ping rápido: -4 (Força IPv4), 1 pacote (-n 1), Timeout 1 seg (-w 1000)
    cmd = ["ping", "-4", "-n", "1", "-w", "1000", data["ip"]]
    try:
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, creationflags=0x08000000
        )
        out, _ = proc.communicate()

        data["sent"] += 1

        # Tenta extrair o tempo do ping
        ms_match = re.search(r"(?:time|tempo)[=<]\s*(\d+)\s*ms", out, re.IGNORECASE)

        if ms_match:
            ms = int(ms_match.group(1))
            data["recv"] += 1

            # Calcula Jitter
            if data["last"] and data["last"] != "-":
                data["jitter"] = abs(ms - int(data["last"]))

            data["last"] = ms
            data["history"].append(ms)

            # Atualiza min, max, avg
            if data["best"] == 0 or ms < data["best"]:
                data["best"] = ms
            data["worst"] = max(data["worst"], ms)

            data["avg"] = sum(data["history"]) // len(data["history"])
            data["status"] = "Online"
        else:
            data["last"] = "-"
            data["status"] = "Falha"

        # Atualiza Perda %
        if data["sent"] > 0:
            data["loss"] = int(((data["sent"] - data["recv"]) / data["sent"]) * 100)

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
        self.host = host
        self._is_running = True
        self.tracert_proc = None
        self.hops: dict[int, dict[str, Any]] = {}

    def run(self) -> None:
        # FASE 1: Descobrir a Rota (tracert rápido sem DNS, FORÇANDO IPv4 com -4)
        cmd_tracert = ["tracert", "-4", "-d", "-h", "30", "-w", "800", self.host]
        try:
            self.tracert_proc = tracert_proc = subprocess.Popen(
                cmd_tracert,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                creationflags=0x08000000,
            )
        except (OSError, ValueError) as e:
            self.error.emit(f"Erro ao iniciar MTR: {e}")
            return

        while self._is_running and tracert_proc.poll() is None:
            line = tracert_proc.stdout.readline()
            if not line:
                break

            line = line.strip()
            if not line or any(
                x in line for x in ["Rastreando", "Tracing", "sobre", "over", "Conclu", "Complete"]
            ):
                continue

            hop_match = re.match(r"^(\d+)\s+(.*)", line)
            if hop_match:
                hop_num = int(hop_match.group(1))
                remainder = hop_match.group(2)

                times_regex = r"(<?\d+\s+ms|\*)"
                host_ip_str = re.sub(times_regex, "", remainder, flags=re.IGNORECASE).strip()

                if (
                    "esgotado" in host_ip_str.lower()
                    or "timeout" in host_ip_str.lower()
                    or "request" in host_ip_str.lower()
                    or not host_ip_str
                ):
                    ip = "Timeout"
                else:
                    ip = host_ip_str.split()[-1]

                self.hops[hop_num] = {
                    "hop": hop_num,
                    "ip": ip,
                    "display_name": ip,
                    "sent": 0,
                    "recv": 0,
                    "loss": 0,
                    "best": 0,
                    "avg": 0,
                    "worst": 0,
                    "last": 0,
                    "jitter": 0,
                    "history": [],
                    "status": "Iniciando",
                    "resolved_name": False,
                }
                self.hop_discovered.emit(self.hops[hop_num])

                if ip != "Timeout" and (ip == self.host or hop_num >= 30):
                    tracert_proc.terminate()
                    break

        if tracert_proc.poll() is None:
            tracert_proc.terminate()
        tracert_proc.stdout.close()
        tracert_proc.wait()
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
                    self.stats_updated.emit(updated_data)

                time.sleep(1)

    def stop(self) -> None:
        self._is_running = False
        proc = self.tracert_proc
        if proc and proc.poll() is None:
            proc.terminate()
