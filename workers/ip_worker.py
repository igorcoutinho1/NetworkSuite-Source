# workers/ip_worker.py
import time
import socket
import requests
import psutil
from PySide6.QtCore import QThread, Signal
from typing import Dict, Any

class NetworkStatusWorker(QThread):
    """
    Worker executado em segundo plano para capturar dados da rede.
    Atualiza o rodapé a cada 30 segundos.
    """
    data_updated = Signal(dict)

    def __init__(self, interval: int = 30) -> None:
        super().__init__()
        self.interval = interval
        self._is_running = True

    def get_public_ip(self) -> str:
        """Tenta obter o IP público sem travar a interface."""
        try:
            response = requests.get('https://api.ipify.org', timeout=3)
            if response.status_code == 200:
                return response.text
        except requests.RequestException:
            pass
        return "Desconhecido"

    def run(self) -> None:
        while self._is_running:
            hostname = socket.gethostname()
            
            try:
                local_ip = socket.gethostbyname(hostname)
            except Exception:
                local_ip = "127.0.0.1"

            pub_ip = self.get_public_ip()
            status = "Online 🟢" if pub_ip != "Desconhecido" else "Offline 🔴"

            # Estatísticas de interfaces de rede (Ex: pacote sent/recv)
            net_io = psutil.net_io_counters()

            data: Dict[str, Any] = {
                "hostname": hostname,
                "local_ip": local_ip,
                "public_ip": pub_ip,
                "status": status,
                "gateway": "Auto", # Implementação futura profunda de rotas
                "dns": "Auto",
                "bytes_sent": net_io.bytes_sent,
                "bytes_recv": net_io.bytes_recv
            }
            
            self.data_updated.emit(data)
            
            # Sleep fragmentado para permitir interrupção rápida (stop)
            for _ in range(self.interval * 10):
                if not self._is_running:
                    break
                time.sleep(0.1)

    def stop(self) -> None:
        """Interrompe a thread de forma segura."""
        self._is_running = False
        self.wait()