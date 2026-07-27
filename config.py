# config.py
import json
import logging
from typing import Any, Dict
from pathlib import Path
from constants import CONFIG_FILE, REPORTS_DIR

class ConfigManager:
    """
    Gerenciador de configurações da aplicação.
    Implementa um padrão Singleton para acesso global.
    """
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(ConfigManager, cls).__new__(cls)
            cls._instance._initialize()
        return cls._instance

    def _initialize(self) -> None:
        self.default_config: Dict[str, Any] = {
            "theme": "dark",
            "language": "pt_BR",
            "update_interval": 30,
            "export_path": str(REPORTS_DIR),
            "dns_server": "8.8.8.8",
            "speedtest_server": "auto"
        }
        self.config = self.default_config.copy()
        self.load()

    def load(self) -> None:
        """Carrega as configurações do arquivo JSON."""
        if CONFIG_FILE.exists():
            try:
                with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                    user_config = json.load(f)
                    self.config.update(user_config)
            except Exception as e:
                logging.error(f"Erro ao carregar configurações: {e}")
        else:
            self.save() # Cria o arquivo com padrões se não existir

    def save(self) -> None:
        """Salva as configurações atuais no arquivo JSON."""
        try:
            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, indent=4)
        except Exception as e:
            logging.error(f"Erro ao salvar configurações: {e}")

    def get(self, key: str) -> Any:
        """Retorna o valor de uma configuração."""
        return self.config.get(key, self.default_config.get(key))

    def set(self, key: str, value: Any) -> None:
        """Define e salva o valor de uma configuração."""
        self.config[key] = value
        self.save()