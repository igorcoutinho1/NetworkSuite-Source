from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from constants import APP_NAME, APP_VERSION, AUTHOR, DOWNLOADS_DIR, RELEASE_CANDIDATE
from ui.dashboard import panel
from ui.notices import NoticesDialog
from utils import release_trust as trust
from utils.theme import label, tone
from workers.update_worker import (
    ARTIFACT,
    LINUX_PACKAGE,
    PACKAGES,
    UpdateCheckerWorker,
    UpdateDownloaderWorker,
)


class AboutWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.current_version = f"v{APP_VERSION}"
        self.checker_worker = self.downloader_worker = self.asset = None
        self.busy = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)
        layout.addWidget(label("Sobre", "title"))
        box, body = panel()
        title = QHBoxLayout()
        title.addWidget(label(APP_NAME, "section"), 1)
        self.btn_notices = QPushButton("Licenças e avisos")
        self.btn_notices.clicked.connect(self.open_notices)
        title.addWidget(self.btn_notices)
        body.addLayout(title)
        body.addWidget(
            label(f"{self.current_version} {RELEASE_CANDIDATE}   ·   Desenvolvido por {AUTHOR}")
        )
        signing = QHBoxLayout()
        self.btn_fingerprint = QPushButton("Copiar SHA-256")
        self.btn_fingerprint.setAccessibleName("Copiar impressão digital da chave pública")
        self.btn_fingerprint.clicked.connect(self.copy_fingerprint)
        try:
            mark = trust.fingerprint()
            self.fingerprint = mark
            status = label(f"Chave Ed25519   ·   {mark[:12]}…{mark[-12:]}")
            status.setAccessibleName("SHA-256 da chave pública " + mark)
            status.setToolTip("SHA-256 da chave pública\n" + mark)
        except trust.SignatureError:
            self.fingerprint = None
            self.btn_fingerprint.hide()
            status = label("Chave de distribuição pendente. Downloads de atualização bloqueados.")
            tone(status, "warning")
        status.setWordWrap(True)
        signing.addWidget(status, 1)
        signing.addWidget(self.btn_fingerprint)
        body.addLayout(signing)
        layout.addWidget(box)
        box, body = panel()
        head = QHBoxLayout()
        head.addWidget(label("Atualizações", "section"), 1)
        head.addWidget(label(PACKAGES.get(ARTIFACT, "Plataforma sem pacote")))
        body.addLayout(head)
        self.lbl_update_status = label("A consulta é manual e considera as versões estáveis do GitHub.")
        self.lbl_update_status.setWordWrap(True)
        body.addWidget(self.lbl_update_status)
        self.package = label("")
        self.package.setWordWrap(True)
        self.package.setTextFormat(Qt.PlainText)
        self.package.setAccessibleName("Arquivo, tamanho e SHA-256")
        self.package.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self.package.hide()
        body.addWidget(self.package)
        self.progress_bar = QProgressBar()
        self.progress_bar.setAccessibleName("Progresso do download")
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(6)
        self.progress_bar.hide()
        body.addWidget(self.progress_bar)
        controls = QHBoxLayout()
        self.btn_check_update = QPushButton("Verificar atualizações")
        self.btn_check_update.setEnabled(ARTIFACT is not None)
        self.btn_download = QPushButton("Baixar para " + PACKAGES.get(ARTIFACT, ""))
        self.btn_download.hide()
        self.btn_cancel = QPushButton("Cancelar")
        self.btn_cancel.hide()
        self.btn_check_update.clicked.connect(self.check_for_updates)
        self.btn_download.clicked.connect(self.start_download)
        self.btn_cancel.clicked.connect(self.cancel)
        for button in (self.btn_check_update, self.btn_download, self.btn_cancel):
            controls.addWidget(button)
        controls.addStretch()
        body.addLayout(controls)
        layout.addWidget(box)
        info = label(
            "O download exige assinatura Ed25519 e manifesto válidos. A suíte confere o SHA-256 antes de salvar o arquivo em Downloads. A instalação é manual."
        )
        info.setWordWrap(True)
        layout.addWidget(info)
        layout.addStretch()

    def open_notices(self):
        dialog = NoticesDialog(self)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.open()

    def copy_fingerprint(self):
        if self.fingerprint:
            QApplication.clipboard().setText(self.fingerprint)
            self.btn_fingerprint.setText("SHA-256 copiado")

    def message(self, text, kind="secondary"):
        self.lbl_update_status.setText(text)
        tone(self.lbl_update_status, kind)

    def check_for_updates(self):
        if self.busy or not ARTIFACT:
            return
        self.busy = True
        self.btn_check_update.setEnabled(False)
        self.btn_download.hide()
        self.package.hide()
        self.asset = None
        self.btn_cancel.setEnabled(True)
        self.btn_cancel.show()
        self.message("Consultando a versão e o manifesto no GitHub…")
        if self.checker_worker is None:
            self.checker_worker = UpdateCheckerWorker(
                self.current_version,
                ARTIFACT,
                self,
                candidate=bool(RELEASE_CANDIDATE) and self.current_version == f"v{APP_VERSION}",
            )
            self.checker_worker.update_found.connect(self.on_update_checked)
            self.checker_worker.error.connect(self.on_update_error)
            self.checker_worker.cancelled.connect(self.on_cancelled)
            self.checker_worker.finished.connect(self._ready)
        self.checker_worker.start()

    def _ready(self):
        self.busy = False
        self.btn_check_update.setEnabled(ARTIFACT is not None)
        self.btn_download.setEnabled(True)
        self.btn_cancel.hide()
        self.progress_bar.hide()

    def on_update_checked(self, asset):
        self.asset = asset
        if asset is None:
            self.message("Nenhuma versão mais recente disponível.", "good")
        else:
            self.message(
                f"Versão {asset.tag} para {PACKAGES[asset.name]}   ·   Assinatura e manifesto válidos.",
                "info",
            )
            size = f"{asset.size / 1000000:.1f}".replace(".", ",")
            self.package.setText(f"{asset.name}   ·   {size} MB\nSHA-256    {asset.digest}")
            self.package.show()
            self.btn_download.show()

    def start_download(self):
        if self.busy or self.asset is None or self.asset.name != ARTIFACT:
            return
        self.busy = True
        self.btn_download.setEnabled(False)
        self.btn_check_update.setEnabled(False)
        self.btn_cancel.setEnabled(True)
        self.btn_cancel.show()
        self.progress_bar.setValue(0)
        self.progress_bar.show()
        self.message("Baixando e verificando o pacote…")
        if self.downloader_worker is None:
            self.downloader_worker = UpdateDownloaderWorker(self.asset, DOWNLOADS_DIR, self)
            self.downloader_worker.progress.connect(self.progress_bar.setValue)
            self.downloader_worker.downloaded.connect(self.on_download_finished)
            self.downloader_worker.cancelled.connect(self.on_cancelled)
            self.downloader_worker.error.connect(self.on_update_error)
            self.downloader_worker.finished.connect(self._ready)
        self.downloader_worker.asset = self.asset
        self.downloader_worker.start()

    def cancel(self):
        for worker in (self.checker_worker, self.downloader_worker):
            if worker and worker.isRunning():
                self.btn_cancel.setEnabled(False)
                self.message("Cancelando…")
                worker.requestInterruption()
                break

    def on_cancelled(self):
        self.message("Consulta cancelada." if self.asset is None else "Download cancelado.")

    def on_update_error(self, message):
        self.message(message, "error")

    def on_download_finished(self, filename):
        self.btn_download.hide()
        self.package.setText(filename + "\nSHA-256    " + self.asset.digest)
        if self.asset.name == LINUX_PACKAGE:
            self.message(
                "Pacote verificado. Extraia em uma nova pasta e feche a versão atual antes de abrir o aplicativo.",
                "good",
            )
        else:
            self.message(
                "Arquivo verificado. Feche a versão atual antes de abrir o novo executável.", "good"
            )
