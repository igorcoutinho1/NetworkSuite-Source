# workers/speedtest_engine/constants.py
import sys
from pathlib import Path

if getattr(sys, 'frozen', False):
    BASE_DIR = Path(sys._MEIPASS)
else:
    BASE_DIR = Path(__file__).resolve().parent.parent.parent

TIMEOUT_SEC = 5
# AUMENTADO PARA FORÇAR SATURAÇÃO DE FIBRA ÓTICA
MAX_THREADS_DOWNLOAD = 64
MAX_THREADS_UPLOAD = 32
PING_PACKETS = 10
APP_VERSION = "1.0.0"

LOCATION_APIS = [
    "http://ip-api.com/json/",
    "https://ipinfo.io/json",
    "https://api.myip.com"
]

LOG_FILE = BASE_DIR / "logs" / "speedtest.log"
DB_FILE = BASE_DIR / "database" / "history.sqlite"