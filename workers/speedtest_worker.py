# workers/speedtest_worker.py
import sys
import os

# ====================================================================
# FIX ABSOLUTO PARA O SPEEDTEST NO PYINSTALLER (--noconsole)
# Fornece um arquivo físico real (buraco negro) para enganar a 
# biblioteca, impedindo que ela tente imprimir logs e crashe o app.
# ====================================================================
_devnull_w = open(os.devnull, 'w')
_devnull_r = open(os.devnull, 'r')

if getattr(sys, 'stdout', None) is None or not hasattr(sys.stdout, 'fileno'):
    sys.stdout = _devnull_w
if getattr(sys, 'stderr', None) is None or not hasattr(sys.stderr, 'fileno'):
    sys.stderr = _devnull_w
if getattr(sys, 'stdin', None) is None or not hasattr(sys.stdin, 'fileno'):
    sys.stdin = _devnull_r
# ====================================================================

import speedtest
import logging
from datetime import datetime
from PySide6.QtCore import QThread, Signal

from workers.speedtest_engine.models import HistoryItem
from workers.speedtest_engine.constants import APP_VERSION
from workers.speedtest_engine.location_service import LocationService
from workers.speedtest_engine.server_selector import ServerSelector
from workers.speedtest_engine.ping_service import PingService
from workers.speedtest_engine.jitter_service import JitterService
from workers.speedtest_engine.download_upload_service import DownloadUploadService
from workers.speedtest_engine.history_service import HistoryService

class SpeedtestWorker(QThread):
    progress_msg = Signal(str)
    progress_val = Signal(int)
    result = Signal(dict)
    error = Signal(str)
    finished = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.logger = logging.getLogger("SpeedTest.Worker")
        self.location_service = LocationService()
        self.server_selector = ServerSelector()
        self.ping_service = PingService()
        self.jitter_service = JitterService()
        self.transfer_service = DownloadUploadService()
        self.history_service = HistoryService()

    def _check_cancel(self) -> bool:
        if self.isInterruptionRequested():
            self.logger.warning("Interrupção solicitada pelo usuário.")
            return True
        return False

    def run(self) -> None:
        try:
            self.progress_msg.emit("Obtendo dados de rede e geolocalização...")
            self.progress_val.emit(10)
            client_loc = self.location_service.get_location()
            if self._check_cancel(): return
            
            self.progress_msg.emit(f"Buscando provedor: {client_loc.isp} em todo o país...")
            self.progress_val.emit(25)
            servers = self.server_selector.fetch_servers(client_loc, self._check_cancel)
            
            # Pega os Top 5 melhores candidatos (ISP + Menor Distância)
            best_servers = self.server_selector.get_best_servers(servers, client_loc, limit=5)
            if not best_servers or self._check_cancel(): raise ConnectionError("Nenhum servidor viável encontrado.")
            
            self.progress_msg.emit("Triangulando o servidor perfeito via física (Latência Real)...")
            self.progress_val.emit(40)
            
            # TRIANGULAÇÃO FÍSICA: Dispara 4 pings ICMP rápidos para os 5 melhores e vê quem ganha
            lowest_ping = float('inf')
            target_server = best_servers[0]
            
            for srv in best_servers:
                if self._check_cancel(): return
                try:
                    p_res, _ = self.ping_service.execute_icmp_ping(srv.host, count=4, is_cancelled=self._check_cancel)
                    if 0 < p_res.avg_rtt < lowest_ping:
                        lowest_ping = p_res.avg_rtt
                        target_server = srv
                except:
                    continue

            # Faz o teste de Jitter rigoroso no servidor vencedor
            self.progress_msg.emit(f"Servidor alvo definido: {target_server.sponsor}. Calculando Jitter...")
            ping_result, rtt_list = self.ping_service.execute_icmp_ping(target_server.host, count=10, is_cancelled=self._check_cancel)
            if self._check_cancel(): return
            
            jitter = self.jitter_service.calculate_jitter(rtt_list)
            
            # GARGALO REMOVIDO: secure=False desliga o HTTPS e tira o processador Python do limite de 180 Mbps!
            st = speedtest.Speedtest(secure=False)
            
            # Converte e injeta no motor da biblioteca burlando a property
            speedtest_server_dict = {
                "url": target_server.url, "lat": str(target_server.lat), "lon": str(target_server.lon),
                "name": target_server.name, "country": target_server.country, "sponsor": target_server.sponsor,
                "id": str(target_server.server_id), "host": target_server.host, "d": target_server.distance,
                "latency": ping_result.avg_rtt
            }
            st._best = speedtest_server_dict

            self.progress_msg.emit(f"Iniciando teste de Download ({target_server.sponsor})...")
            self.progress_val.emit(60)
            dl_result = self.transfer_service.run_download(st, self._check_cancel)
            if self._check_cancel(): return

            self.progress_msg.emit("Iniciando teste de Upload...")
            self.progress_val.emit(85)
            ul_result = self.transfer_service.run_upload(st, self._check_cancel)
            if self._check_cancel(): return

            self.progress_msg.emit("Finalizando testes...")
            self.progress_val.emit(95)

            history_item = HistoryItem(
                timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                server_name=f"{target_server.sponsor} ({target_server.name})",
                city=client_loc.city,
                ping=ping_result.avg_rtt,
                jitter=jitter,
                download=dl_result.download_mbps,
                upload=ul_result.upload_mbps,
                packet_loss=ping_result.packet_loss,
                isp=client_loc.isp,
                ip=client_loc.ip,
                lat=client_loc.lat,
                lon=client_loc.lon,
                version=APP_VERSION
            )
            self.history_service.save_result(history_item)

            results_dict = {
                "server": target_server.sponsor,
                "location": f"{target_server.name}, {target_server.country}",
                "distance": f"{target_server.distance:.2f} km",
                "ping": f"{ping_result.avg_rtt:.1f} ms",
                "jitter": f"{jitter:.1f} ms",
                "loss": f"{ping_result.packet_loss:.1f}%",
                "download": f"{dl_result.download_mbps:.2f} Mbps",
                "upload": f"{ul_result.upload_mbps:.2f} Mbps",
                "isp": client_loc.isp,
                "ip": client_loc.ip
            }
            self.progress_val.emit(100)
            self.result.emit(results_dict)

        except Exception as e:
            self.logger.error(f"Falha na rotina de Speed Test: {e}")
            self.error.emit(f"Erro no teste: {str(e)}")
        finally:
            self.finished.emit()

    def stop(self) -> None:
        self.requestInterruption()