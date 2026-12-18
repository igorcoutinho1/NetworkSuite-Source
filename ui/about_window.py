import sys

from PySide6.QtWidgets import (
    QHBoxLayout,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from constants import APP_NAME, APP_VERSION, AUTHOR, DOWNLOADS_DIR
from ui.dashboard import panel
from utils.theme import label, tone
from workers.update_worker import UpdateCheckerWorker, UpdateDownloaderWorker


class AboutWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.current_version = f"v{APP_VERSION}"
        self.checker_worker = self.downloader_worker = self.asset = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)
        layout.addWidget(label("Sobre", "title"))
        box, body = panel()
        body.addWidget(label(APP_NAME, "section"))
        body.addWidget(label(f"{self.current_version}   /   Desenvolvido por {AUTHOR}"))
        layout.addWidget(box)
        box, body = panel()
        body.addWidget(label("Atualizações", "section"))
        self.lbl_update_status = label("O download é manual. O arquivo é verificado antes de ser salvo.")
        self.lbl_update_status.setWordWrap(True)
        body.addWidget(self.lbl_update_status)
        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(6)
        self.progress_bar.hide()
        body.addWidget(self.progress_bar)
        controls = QHBoxLayout()
        self.btn_check_update = QPushButton("Verificar atualizações")
        self.btn_download = QPushButton("Baixar para Windows")
        self.btn_download.hide()
        self.btn_check_update.clicked.connect(self.check_for_updates)
        self.btn_download.clicked.connect(self.start_download)
        controls.addWidget(self.btn_check_update)
        controls.addWidget(self.btn_download)
        controls.addStretch()
        body.addLayout(controls)
        layout.addWidget(box)
        layout.addStretch()

    def check_for_updates(self):
        self.btn_check_update.setEnabled(False)
        self.btn_download.hide()
        self.asset = None
        self.lbl_update_status.setText("Consultando o GitHub…")
        tone(self.lbl_update_status, "secondary")
        self.checker_worker = UpdateCheckerWorker(self.current_version)
        self.checker_worker.update_found.connect(self.on_update_checked)
        self.checker_worker.error.connect(self.on_update_error)
        self.checker_worker.finished.connect(self._ready)
        self.checker_worker.start()

    def _ready(self):
        self.btn_check_update.setEnabled(True)
        self.btn_download.setEnabled(True)
        self.progress_bar.hide()

    def on_update_checked(self, asset):
        self.asset = asset
        if asset is None:
            self.lbl_update_status.setText("Nenhuma versão mais recente disponível")
        elif sys.platform != "win32":
            self.lbl_update_status.setText(f"A versão {asset.tag} está disponível apenas para Windows.")
        else:
            self.lbl_update_status.setText(f"Versão {asset.tag} disponível para Windows")
            self.btn_download.show()

    def start_download(self):
        if self.asset is None or sys.platform != "win32":
            return
        self.btn_download.setEnabled(False)
        self.btn_check_update.setEnabled(False)
        self.progress_bar.setValue(0)
        self.progress_bar.show()
        self.lbl_update_status.setText("Baixando e verificando SHA-256…")
        self.downloader_worker = UpdateDownloaderWorker(self.asset, DOWNLOADS_DIR)
        self.downloader_worker.progress.connect(self.progress_bar.setValue)
        self.downloader_worker.downloaded.connect(self.on_download_finished)
        self.downloader_worker.error.connect(self.on_update_error)
        self.downloader_worker.finished.connect(self._ready)
        self.downloader_worker.start()

    def on_update_error(self, message):
        self.lbl_update_status.setText(message)
        tone(self.lbl_update_status, "error")

    def on_download_finished(self, filename):
        self.btn_download.hide()
        self.lbl_update_status.setText(
            f"Arquivo verificado. Feche esta versão antes de abrir {filename}"
        )
        tone(self.lbl_update_status, "good")
