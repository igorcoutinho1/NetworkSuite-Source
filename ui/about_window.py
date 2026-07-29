# ui/about_window.py
import os
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QLabel, QPushButton, 
                               QProgressBar, QMessageBox, QHBoxLayout)
from PySide6.QtCore import Qt
from workers.update_worker import UpdateCheckerWorker, UpdateDownloaderWorker

class AboutWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        # AQUI FICA A VERSÃO ATUAL DO SEU APLICATIVO
        self.current_version = "v1.2.2" 
        
        self.checker_worker = None
        self.downloader_worker = None
        self.download_url = ""
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setSpacing(20)

        # Título e Logo
        title = QLabel("Network Diagnostic Suite")
        title.setStyleSheet("font-size: 24pt; font-weight: bold; color: #FFFFFF;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        
        version_lbl = QLabel(f"Versão Atual: {self.current_version}")
        version_lbl.setStyleSheet("font-size: 14pt; color: #00C851; font-weight: bold;")
        version_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(version_lbl)

        desc = QLabel("Desenvolvido por Igor Coutinho\n\nUma suíte profissional completa para diagnóstico de infraestrutura de redes, mapeamento de portas e testes de conectividade.")
        desc.setStyleSheet("color: #AAAAAA; font-size: 11pt;")
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc.setWordWrap(True)
        layout.addWidget(desc)
        
        layout.addSpacing(20)

        # --- ÁREA DE ATUALIZAÇÃO ---
        self.btn_check_update = QPushButton("🔄 Verificar Atualizações")
        self.btn_check_update.setFixedHeight(45)
        self.btn_check_update.setStyleSheet("font-weight: bold; font-size: 11pt;")
        self.btn_check_update.clicked.connect(self.check_for_updates)
        layout.addWidget(self.btn_check_update, alignment=Qt.AlignmentFlag.AlignCenter)

        self.lbl_update_status = QLabel("")
        self.lbl_update_status.setStyleSheet("color: #E0E0E0;")
        self.lbl_update_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.lbl_update_status)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(15)
        self.progress_bar.setVisible(False) # Escondida por padrão
        layout.addWidget(self.progress_bar)

        self.btn_download = QPushButton("⬇️ Baixar Nova Versão")
        self.btn_download.setFixedHeight(45)
        self.btn_download.setStyleSheet("background-color: #007E33; color: white; font-weight: bold;")
        self.btn_download.setVisible(False)
        self.btn_download.clicked.connect(self.start_download)
        layout.addWidget(self.btn_download, alignment=Qt.AlignmentFlag.AlignCenter)

        layout.addStretch()

    def check_for_updates(self):
        self.btn_check_update.setEnabled(False)
        self.lbl_update_status.setText("Consultando servidores do GitHub...")
        self.lbl_update_status.setStyleSheet("color: #FFBB33;")
        
        self.checker_worker = UpdateCheckerWorker(self.current_version)
        self.checker_worker.update_found.connect(self.on_update_checked)
        self.checker_worker.error.connect(self.on_update_error)
        self.checker_worker.start()

    def on_update_checked(self, has_update: bool, latest_version: str, download_url: str):
        self.btn_check_update.setEnabled(True)
        
        if has_update:
            if not download_url:
                self.lbl_update_status.setText(f"Versão {latest_version} disponível! (Executável ainda não anexado no GitHub).")
                self.lbl_update_status.setStyleSheet("color: #FFBB33;")
                return

            self.download_url = download_url
            self.lbl_update_status.setText(f"🚀 Nova versão encontrada: {latest_version}!")
            self.lbl_update_status.setStyleSheet("color: #00C851; font-weight: bold;")
            self.btn_download.setVisible(True)
        else:
            self.lbl_update_status.setText("✅ Você já está usando a versão mais recente.")
            self.lbl_update_status.setStyleSheet("color: #00C851;")

    def on_update_error(self, message: str):
        self.btn_check_update.setEnabled(True)
        self.lbl_update_status.setText("Erro ao conectar com o servidor.")
        self.lbl_update_status.setStyleSheet("color: #FF4444;")
        QMessageBox.warning(self, "Erro de Atualização", message)

    def start_download(self):
        self.btn_download.setEnabled(False)
        self.btn_check_update.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(0)
        self.lbl_update_status.setText("Baixando atualização para a sua pasta de Downloads...")
        
        # Pega a pasta "Downloads" padrão do usuário do Windows
        downloads_folder = os.path.join(os.path.expanduser('~'), 'Downloads')
        save_path = os.path.join(downloads_folder, "NetworkDiagnosticSuite_Update.exe")

        self.downloader_worker = UpdateDownloaderWorker(self.download_url, save_path)
        self.downloader_worker.progress.connect(self.progress_bar.setValue)
        self.downloader_worker.finished.connect(self.on_download_finished)
        self.downloader_worker.error.connect(self.on_update_error)
        self.downloader_worker.start()

    def on_download_finished(self, save_path: str):
        self.progress_bar.setVisible(False)
        self.lbl_update_status.setText("Download concluído com sucesso!")
        self.lbl_update_status.setStyleSheet("color: #00C851; font-weight: bold;")
        QMessageBox.information(self, "Atualização Baixada", f"O novo arquivo executável foi salvo em:\n\n{save_path}\n\nFeche o aplicativo atual e abra o novo para atualizar.")