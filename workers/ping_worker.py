# workers/ping_worker.py
import subprocess
import time
import re
from datetime import datetime
from PySide6.QtCore import QThread, Signal
from typing import Dict, Any, Optional

class PingWorker(QThread):
    """
    Worker para executar o Ping em segundo plano e fazer o parsing da saída.
    """
    # Sinais para comunicar com a UI
    new_result = Signal(dict)
    stats_updated = Signal(dict)
    finished = Signal()
    error = Signal(str)

    def __init__(self, host: str, packet_size: int, duration: int) -> None:
        super().__init__()
        self.host = host
        self.packet_size = packet_size
        self.duration = duration  # 0 = Contínuo
        self._is_running = True
        self.process: Optional[subprocess.Popen] = None

        # Estatísticas
        self.sent = 0
        self.received = 0
        self.lost = 0
        self.times = []

    def run(self) -> None:
        # Comando ping do Windows: -4 (força IPv4), -t (infinito), -l (tamanho)
        cmd = ["ping", "-4", "-t", "-l", str(self.packet_size), self.host]
        
        try:
            # CREATE_NO_WINDOW = 0x08000000 para não piscar tela do CMD no Windows
            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                creationflags=0x08000000 
            )
        except Exception as e:
            self.error.emit(f"Erro ao iniciar ping: {e}")
            return

        start_time = time.time()

        # Lê a saída do ping linha por linha em tempo real
        while self._is_running and self.process.poll() is None:
            if self.duration > 0 and (time.time() - start_time) >= self.duration:
                self.stop()
                break

            line = self.process.stdout.readline()
            if not line:
                break
                
            line = line.strip()
            if not line or "Pinging" in line or "Disparando" in line or "Estatísticas" in line:
                continue

            self._parse_line(line)
            self._emit_stats()

        self.finished.emit()

    def _parse_line(self, line: str) -> None:
        """Faz o parsing da linha de saída do ping suportando IPv4 e IPv6."""
        self.sent += 1
        timestamp = datetime.now().strftime("%H:%M:%S")
        
        result = {
            "time_str": timestamp,
            "host": self.host,
            "ip": "-",
            "ms": "-",
            "ttl": "-",
            "status": "Falha"
        }

        # Regex atualizada: 
        # 1. Permite caracteres Hexadecimais e '%' para IPv6
        # 2. Torna o bloco do TTL opcional (?:.*?TTL=(\d+))? no final
        match = re.search(r'(?:from|de)\s+([a-fA-F0-9\.:%]+).*?(?:time|tempo)[=<]\s*(\d+)\s*ms(?:.*?TTL=(\d+))?', line, re.IGNORECASE)
        
        if match:
            ip = match.group(1)
            ms = match.group(2)
            ttl = match.group(3) if match.group(3) else "-" # Retorna "-" se for IPv6 e não tiver TTL
            
            ms_int = int(ms)
            self.received += 1
            self.times.append(ms_int)
            
            result.update({
                "ip": ip,
                "ms": ms_int,
                "ttl": ttl,
                "status": "Sucesso"
            })
        else:
            self.lost += 1
            # Se a linha contém timeout ou falha geral
            if "timed out" in line.lower() or "esgotado" in line.lower() or "host" in line.lower() or "falha" in line.lower():
                result["status"] = "Timeout"

        self.new_result.emit(result)

    def _emit_stats(self) -> None:
        """Calcula e emite as estatísticas consolidadas."""
        loss_pct = (self.lost / self.sent) * 100 if self.sent > 0 else 0
        min_ms = min(self.times) if self.times else 0
        max_ms = max(self.times) if self.times else 0
        avg_ms = sum(self.times) / len(self.times) if self.times else 0

        stats = {
            "sent": self.sent,
            "received": self.received,
            "lost": self.lost,
            "loss_pct": loss_pct,
            "min": min_ms,
            "max": max_ms,
            "avg": avg_ms
        }
        self.stats_updated.emit(stats)

    def stop(self) -> None:
        """Encerra a thread e mata o subprocesso."""
        self._is_running = False
        if self.process:
            self.process.terminate()
        self.wait()