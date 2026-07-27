# utils/theme.py
import logging
from PySide6.QtWidgets import QApplication
from constants import ASSETS_DIR

def apply_theme(app: QApplication) -> None:
    """
    Lê o arquivo de estilo QSS e aplica à instância principal do QApplication.
    """
    qss_file = ASSETS_DIR / "style.qss"
    
    if qss_file.exists():
        try:
            with open(qss_file, "r", encoding="utf-8") as f:
                app.setStyleSheet(f.read())
            logging.info("Tema Dark (QSS) aplicado com sucesso.")
        except Exception as e:
            logging.error(f"Erro ao ler e aplicar style.qss: {e}")
    else:
        logging.warning(f"Arquivo de estilo não encontrado em: {qss_file}")