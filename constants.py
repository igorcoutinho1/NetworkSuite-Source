import sys
from pathlib import Path

from PySide6.QtCore import QStandardPaths

APP_NAME = "Network Diagnostic Suite"
APP_VERSION = "1.21.0"
RELEASE_CANDIDATE = "RC1"
ROUTE_NAME = "RRT"
ROUTE_TITLE = f"{ROUTE_NAME} · Route in Real Time"
AUTHOR = "Igor Coutinho"
BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
ASSETS_DIR = BASE_DIR / "assets"


def user_path(location, fallback):
    path = QStandardPaths.writableLocation(location)
    return Path(path) if path else Path.home() / fallback


DATA_DIR = user_path(QStandardPaths.GenericDataLocation, ".local/share") / "NetworkDiagnosticSuite"
CONFIG_FILE = DATA_DIR / "settings.json"
LOGS_DIR = DATA_DIR / "logs"
REPORTS_DIR = user_path(QStandardPaths.DocumentsLocation, "Documents") / "Network Diagnostic Suite"
DOWNLOADS_DIR = user_path(QStandardPaths.DownloadLocation, "Downloads")
