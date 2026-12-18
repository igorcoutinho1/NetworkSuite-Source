# workers/network_info_worker.py
import socket

import psutil
import requests
from PySide6.QtCore import QThread, Signal


class NetworkInfoWorker(QThread):
    """Worker para coletar dados básicos da rede sem travar a interface."""

    info_gathered = Signal(dict)
    error = Signal(str)

    def run(self) -> None:
        try:
            info = {
                "local_ip": "Desconhecido",
                "public_ip": "Buscando...",
                "mac_address": "Desconhecido",
                "interface": "Desconhecida",
            }

            # 1. Obter Interface Ativa e IP Local
            # Conecta a um IP externo na porta 80 (não envia dados) apenas para ver qual placa de rede o SO usa
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("8.8.8.8", 80))
                info["local_ip"] = s.getsockname()[0]

            # 2. Obter MAC Address e Nome da Interface através do psutil
            interfaces = psutil.net_if_addrs()
            stats = psutil.net_if_stats()

            for interface_name, addrs in interfaces.items():
                if stats[interface_name].isup:  # Verifica se a placa está ligada
                    for addr in addrs:
                        if addr.address == info["local_ip"]:
                            info["interface"] = interface_name
                            # Busca o MAC Address na mesma interface
                            for a in addrs:
                                if a.family == psutil.AF_LINK:
                                    info["mac_address"] = a.address.replace("-", ":").upper()
                            break

            # 3. Obter IP Público (com timeout curto para não demorar)
            try:
                resp = requests.get("https://api.myip.com", timeout=3)
                if resp.status_code == 200:
                    info["public_ip"] = resp.json().get("ip", "Desconhecido")
            except (requests.RequestException, ValueError, AttributeError):
                info["public_ip"] = "Inacessível (Sem Internet?)"

            self.info_gathered.emit(info)

        except Exception as e:
            self.error.emit(f"Erro ao coletar dados da rede: {e}")
