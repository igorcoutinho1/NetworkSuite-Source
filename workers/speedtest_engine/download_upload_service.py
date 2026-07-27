# workers/speedtest_engine/download_upload_service.py
import logging
from typing import Callable
from .models import SpeedResult
from .utils import bps_to_mbps
from .constants import MAX_THREADS_DOWNLOAD, MAX_THREADS_UPLOAD

class DownloadUploadService:
    """
    Serviço dedicado exclusivamente ao tráfego de dados pesados.
    Controla as Threads de download e upload para saturar a banda.
    """
    def __init__(self) -> None:
        self.logger = logging.getLogger("SpeedTest.TransferService")

    def run_download(self, speedtest_instance, is_cancelled: Callable[[], bool]) -> SpeedResult:
        """Executa teste de Download multi-thread."""
        if is_cancelled(): return SpeedResult(0.0, 0.0, 0)
        
        self.logger.info(f"Iniciando Download com {MAX_THREADS_DOWNLOAD} threads...")
        try:
            # A execução do download é injetada na engine original para manter a exatidão
            download_bps = speedtest_instance.download(threads=MAX_THREADS_DOWNLOAD)
            mbps = bps_to_mbps(download_bps)
            return SpeedResult(download_mbps=mbps, upload_mbps=0.0, threads_used=MAX_THREADS_DOWNLOAD)
        except Exception as e:
            self.logger.error(f"Falha no teste de Download: {e}")
            raise RuntimeError("Erro ao realizar teste de Download da rede.")

    def run_upload(self, speedtest_instance, is_cancelled: Callable[[], bool]) -> SpeedResult:
        """Executa teste de Upload multi-thread."""
        if is_cancelled(): return SpeedResult(0.0, 0.0, 0)
        
        self.logger.info(f"Iniciando Upload com {MAX_THREADS_UPLOAD} threads...")
        try:
            upload_bps = speedtest_instance.upload(threads=MAX_THREADS_UPLOAD)
            mbps = bps_to_mbps(upload_bps)
            return SpeedResult(download_mbps=0.0, upload_mbps=mbps, threads_used=MAX_THREADS_UPLOAD)
        except Exception as e:
            self.logger.error(f"Falha no teste de Upload: {e}")
            raise RuntimeError("Erro ao realizar teste de Upload da rede.")