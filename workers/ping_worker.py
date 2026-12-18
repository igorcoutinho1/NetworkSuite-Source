import re
import subprocess
import time
from datetime import datetime

from PySide6.QtCore import QThread, Signal

from workers.native_tools import (
    parse_rtt,
    ping_command,
    process_options,
    reap,
    stop_process,
)


class PingWorker(QThread):
    new_result = Signal(dict)
    stats_updated = Signal(dict)
    error = Signal(str)

    def __init__(self, host, packet_size, duration):
        super().__init__()
        self.host = host
        self.packet_size = packet_size
        self.duration = duration
        self._is_running = True
        self.process = None
        self.sent = self.received = self.lost = 0
        self.total = 0.0
        self.low = self.high = None
        self._last_seq = 0

    def run(self):
        try:
            cmd = ping_command(self.host, size=self.packet_size)
            self.process = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **process_options()
            )
        except FileNotFoundError:
            self.error.emit("Comando ping indisponível.")
            return
        except (OSError, ValueError):
            self.error.emit("Confira o destino e o acesso ao ping.")
            return
        start = time.monotonic()
        try:
            while self._is_running:
                line = self.process.stdout.readline()
                if not line or not self._is_running:
                    break
                if self.duration and time.monotonic() - start >= self.duration:
                    break
                if self._parse_line(line.strip()):
                    self._emit_stats()
        finally:
            reap(self.process)
            self.process = None
        if self._is_running and not self.sent:
            self.error.emit("Sem dados. Confira o destino e as permissões.")

    def _parse_line(self, line):
        ms = parse_rtt(line)
        address = re.search(r"(?:from|de)\s+(\d{1,3}(?:\.\d{1,3}){3})\b", line, re.I)
        ttl = re.search(r"\bttl=(\d+)", line, re.I)
        timeout = re.search(
            r"timed out|esgotado|unreachable|inacessível|falha geral|general failure|no answer yet",
            line,
            re.I,
        )
        if "DUP!" in line or not ((ms is not None and address) or timeout):
            return False
        # No Linux, -O informa uma ausência antes de enviar o pacote seguinte.
        seq = re.search(r"icmp_seq[= ](\d+)", line)
        if seq:
            index = int(seq[1])
            if index <= self._last_seq:
                return False
            self._last_seq = index
        self.sent += 1
        if ms is not None:
            self.received += 1
            self.total += ms
            self.low = ms if self.low is None else min(ms, self.low)
            self.high = ms if self.high is None else max(ms, self.high)
        else:
            self.lost += 1
        self.new_result.emit(
            dict(
                time_str=datetime.now().strftime("%H:%M:%S"),
                host=self.host,
                ip=address[1] if address else "-",
                ms=ms if ms is not None else "-",
                ttl=ttl[1] if ttl else "-",
                status="Sucesso" if ms is not None else "Sem resposta",
            )
        )
        return True

    def _emit_stats(self):
        self.stats_updated.emit(
            dict(
                sent=self.sent,
                received=self.received,
                lost=self.lost,
                loss_pct=100 * self.lost / max(1, self.sent),
                min=self.low or 0,
                max=self.high or 0,
                avg=self.total / max(1, self.received),
            )
        )

    def stop(self):
        self._is_running = False
        stop_process(self.process)
