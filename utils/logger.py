# utils/logger.py
import logging
from pathlib import Path

def setup_logger(name: str, log_file: str = "app.log", level=logging.INFO) -> logging.Logger:
    """Configura um logger rotativo profissional para auditoria do sistema."""
    
    # Cria a pasta 'logs' na raiz do projeto, caso não exista
    logs_dir = Path("logs")
    logs_dir.mkdir(parents=True, exist_ok=True)
    
    file_path = logs_dir / log_file
    
    # Formatação padronizada de data, nível e mensagem
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] [%(name)s]: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    
    # Handler para salvar no arquivo com codificação UTF-8
    handler = logging.FileHandler(file_path, encoding="utf-8")
    handler.setFormatter(formatter)
    
    logger = logging.getLogger(name)
    logger.setLevel(level)
    
    # Evita duplicação de registros se a função for chamada mais de uma vez
    if not logger.handlers:
        logger.addHandler(handler)
        
    return logger