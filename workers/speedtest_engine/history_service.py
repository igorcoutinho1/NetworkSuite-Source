# workers/speedtest_engine/history_service.py
import sqlite3
import logging
from .models import HistoryItem
from .constants import DB_FILE

class HistoryService:
    """
    Serviço de persistência em Banco de Dados SQLite.
    Salva os resultados dos testes para relatórios e comparações futuras.
    """
    def __init__(self) -> None:
        self.logger = logging.getLogger("SpeedTest.HistoryService")
        self._initialize_db()

    def _initialize_db(self) -> None:
        """Cria o banco de dados e a tabela caso não existam."""
        DB_FILE.parent.mkdir(parents=True, exist_ok=True)
        
        try:
            with sqlite3.connect(DB_FILE) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS speedtest_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp TEXT,
                        server_name TEXT,
                        city TEXT,
                        ping REAL,
                        jitter REAL,
                        download REAL,
                        upload REAL,
                        packet_loss REAL,
                        isp TEXT,
                        ip TEXT,
                        lat REAL,
                        lon REAL,
                        version TEXT
                    )
                """)
                conn.commit()
        except sqlite3.Error as e:
            self.logger.error(f"Erro ao inicializar banco de dados: {e}")

    def save_result(self, item: HistoryItem) -> bool:
        """Insere um novo resultado de teste no histórico."""
        try:
            with sqlite3.connect(DB_FILE) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO speedtest_history (
                        timestamp, server_name, city, ping, jitter, download, upload,
                        packet_loss, isp, ip, lat, lon, version
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    item.timestamp, item.server_name, item.city, item.ping, item.jitter,
                    item.download, item.upload, item.packet_loss, item.isp, item.ip,
                    item.lat, item.lon, item.version
                ))
                conn.commit()
                self.logger.info("Resultado salvo no histórico com sucesso.")
                return True
        except sqlite3.Error as e:
            self.logger.error(f"Erro ao salvar histórico no SQLite: {e}")
            return False