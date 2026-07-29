# workers/update_worker.py
import urllib.request
import json
import os
from PySide6.QtCore import QThread, Signal

class UpdateCheckerWorker(QThread):
    # Sinais: tem_atualizacao, versao_recente, link_download
    update_found = Signal(bool, str, str)
    error = Signal(str)

    def __init__(self, current_version: str):
        super().__init__()
        self.current_version = current_version
        # URL da API pública do seu repositório de lançamentos
        self.api_url = "https://api.github.com/repos/igorcoutinho1/Network-Diagnostic-Suite/releases/latest"

    def run(self):
        try:
            # Faz a requisição simulando um navegador
            req = urllib.request.Request(self.api_url, headers={'User-Agent': 'NetworkSuite-App'})
            with urllib.request.urlopen(req, timeout=10) as response:
                data = json.loads(response.read().decode())
            
            latest_version = data.get("tag_name", "")
            
            # Compara a versão atual com a do GitHub
            if latest_version and latest_version != self.current_version:
                download_url = ""
                # Procura o arquivo .exe nos anexos do lançamento (assets)
                for asset in data.get("assets", []):
                    if asset.get("name", "").endswith(".exe"):
                        download_url = asset.get("browser_download_url")
                        break
                
                self.update_found.emit(True, latest_version, download_url)
            else:
                self.update_found.emit(False, latest_version, "")
                
        except Exception as e:
            self.error.emit(f"Falha ao checar atualizações: {str(e)}")


class UpdateDownloaderWorker(QThread):
    progress = Signal(int)
    finished = Signal(str)
    error = Signal(str)

    def __init__(self, download_url: str, save_path: str):
        super().__init__()
        self.download_url = download_url
        self.save_path = save_path

    def run(self):
        try:
            req = urllib.request.Request(self.download_url, headers={'User-Agent': 'NetworkSuite-App'})
            with urllib.request.urlopen(req, timeout=15) as response:
                total_size = int(response.headers.get('Content-Length', 0))
                downloaded = 0
                
                with open(self.save_path, 'wb') as f:
                    while True:
                        chunk = response.read(8192) # Baixa em pedaços de 8KB
                        if not chunk:
                            break
                        f.write(chunk)
                        downloaded += len(chunk)
                        
                        if total_size > 0:
                            percent = int((downloaded / total_size) * 100)
                            self.progress.emit(percent)
            
            self.finished.emit(self.save_path)
        except Exception as e:
            self.error.emit(f"Falha no download: {str(e)}")