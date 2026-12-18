import re
import subprocess

from PySide6.QtCore import QThread, Signal

from workers.native_tools import process_options, reap, stop_process, trace_command


def parse_hop(line):
    """tracert escreve os tempos antes do endereço. traceroute -n faz o inverso."""
    match = re.match(r"^\s*(\d+)\s+(.+)$", line)
    if not match:
        return None
    rest = match[2]
    tokens = re.findall(r"<?\d+(?:[.,]\d+)?\s*ms|\*", rest, re.I)
    if not tokens:
        return None
    times = (tokens + ["*"] * 3)[:3]
    values = [
        float(t.lower().replace("ms", "").replace("<", "").replace(",", ".")) for t in times if t != "*"
    ]
    addresses = list(dict.fromkeys(re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", rest)))
    ip = addresses[0] if addresses else "-"
    host = re.search(r"([^\s]+)\s+\[[0-9.]+\]", rest)
    status = "Sucesso" if len(values) == 3 else ("Instável" if values else "Drop")
    if len(addresses) > 1:
        status = "Múltiplas rotas"
    return dict(
        hop=match[1],
        ip=ip,
        hostname=host[1] if host else ip,
        t1=times[0],
        t2=times[1],
        t3=times[2],
        status=status,
        avg=f"{sum(values) / len(values):.6g} ms" if values else "-",
        loss=f"{(3 - len(values)) * 100 / 3:.0f}%",
    )


class TracertWorker(QThread):
    new_hop = Signal(dict)
    error = Signal(str)
    _parse_line = staticmethod(parse_hop)

    def __init__(self, host):
        super().__init__()
        self.host = host
        self._is_running = True
        self.process = None

    def run(self):
        try:
            self.process = subprocess.Popen(
                trace_command(self.host),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                **process_options(),
            )
        except FileNotFoundError:
            self.error.emit("Traceroute indisponível. Confira a instalação do utilitário do sistema.")
            return
        except (OSError, ValueError):
            self.error.emit("Confira o destino e o acesso ao traceroute.")
            return
        seen = False
        try:
            while self._is_running:
                line = self.process.stdout.readline()
                if not line or not self._is_running:
                    break
                row = parse_hop(line)
                if row:
                    self.new_hop.emit(row)
                    seen = True
        finally:
            reap(self.process)
            self.process = None
        if self._is_running and not seen:
            self.error.emit("Nenhum salto encontrado. Confira o destino.")

    def stop(self):
        self._is_running = False
        stop_process(self.process)
