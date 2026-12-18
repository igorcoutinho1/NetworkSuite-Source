import logging
import sqlite3
from contextlib import closing

from .constants import DB_FILE
from .models import HistoryItem


class HistoryService:
    def save_result(self, item: HistoryItem) -> bool:
        try:
            DB_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with closing(sqlite3.connect(DB_FILE, timeout=2)) as conn, conn:
                conn.execute("PRAGMA foreign_keys=ON")
                conn.execute("""CREATE TABLE IF NOT EXISTS speedtest_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, timestamp TEXT,
                    server_name TEXT, ping REAL, jitter REAL, download REAL,
                    upload REAL, packet_loss REAL, version TEXT)""")
                conn.execute("""CREATE TABLE IF NOT EXISTS speedtest_latency (
                        test_id INTEGER PRIMARY KEY REFERENCES speedtest_history(id) ON DELETE CASCADE,
                        idle_ms REAL, download_ms REAL, upload_ms REAL,
                        idle_count INTEGER, download_count INTEGER, upload_count INTEGER)""")
                cursor = conn.execute(
                    """INSERT INTO speedtest_history
                    (timestamp,server_name,ping,jitter,download,upload,packet_loss,version)
                    VALUES (?,?,?,?,?,?,?,?)""",
                    (
                        item.timestamp,
                        item.server_name,
                        item.ping,
                        item.jitter,
                        item.download,
                        item.upload,
                        item.packet_loss,
                        item.version,
                    ),
                )
                if item.latency is not None:
                    phases = (item.latency.idle, item.latency.download, item.latency.upload)
                    conn.execute(
                        """INSERT INTO speedtest_latency
                        (test_id,idle_ms,download_ms,upload_ms,idle_count,download_count,upload_count)
                        VALUES(?,?,?,?,?,?,?)""",
                        (cursor.lastrowid, *(p.ms for p in phases), *(p.count for p in phases)),
                    )
            return True
        except (OSError, sqlite3.Error):
            logging.getLogger("NetworkSuite").warning("Histórico de velocidade indisponível.")
            return False
