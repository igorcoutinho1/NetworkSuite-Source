# constants.py
import os
from pathlib import Path

# Informações da Aplicação
APP_NAME = "Network Diagnostic Suite"
APP_VERSION = "1.0.0"
AUTHOR = "Senior Network Engineer"

# Caminhos de Diretórios (Paths)
BASE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BASE_DIR / "assets"
UI_DIR = BASE_DIR / "ui"
LOGS_DIR = BASE_DIR / "logs"
HISTORY_DIR = BASE_DIR / "history"
REPORTS_DIR = Path.home() / "Desktop" # Destino padrão para relatórios

# Garante que pastas dinâmicas existam
LOGS_DIR.mkdir(exist_ok=True)
HISTORY_DIR.mkdir(exist_ok=True)

# Arquivos de Sistema
CONFIG_FILE = BASE_DIR / "settings.json"
HISTORY_FILE = HISTORY_DIR / "history.json"
LOG_FILE = LOGS_DIR / "application.log"