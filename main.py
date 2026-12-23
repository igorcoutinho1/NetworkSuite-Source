# ruff: noqa: E402
# O modo windowed exige restaurar os streams antes de importar o speedtest-cli.
import sys


class DummyStream:
    """O PyInstaller em modo windowed pode omitir os streams do processo."""

    def __init__(self, fd):
        self.fd = fd

    def write(self, data):
        return len(data)

    def read(self, size=-1):
        return ""

    def flush(self):
        pass

    def fileno(self):
        return self.fd

    def isatty(self):
        return False


for fd, name in enumerate(("stdin", "stdout", "stderr")):
    if getattr(sys, name, None) is None:
        setattr(sys, name, DummyStream(fd))

import sqlite3

from PySide6.QtCore import QSize, Qt, QThread, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from config import ConfigManager
from constants import (
    APP_NAME,
    APP_VERSION,
    ASSETS_DIR,
    DATA_DIR,
    RELEASE_CANDIDATE,
    ROUTE_NAME,
    ROUTE_TITLE,
)
from ui.about_window import AboutWindow
from ui.backup import finish_restore
from ui.check_history import ChecksWindow
from ui.connectivity_window import ConnectivityWindow
from ui.dashboard import DashboardWindow
from ui.devices_window import DevicesWindow
from ui.lan_window import LanWindow
from ui.mtr_window import MTRWindow
from ui.noc_window import NocWindow
from ui.nslookup_window import NSLookupWindow
from ui.ping_window import PingWindow
from ui.port_scanner_window import PortScannerWindow
from ui.settings_window import SettingsWindow
from ui.speedtest_window import SpeedtestWindow
from ui.splash import SplashScreen
from ui.tcp_path_window import TCPPathWindow
from ui.tracert_window import TracertWindow
from ui.wifi_window import WifiWindow
from utils.logger import setup_logger
from utils.theme import apply_theme, icon, label, mono, prepare_table, tone
from workers.ip_worker import NetworkStatusWorker, TrafficWorker
from workers.profile_backup import BackupError
from workers.profile_restore import profile_session

PAGES = [
    ("dashboard", "Visão geral", DashboardWindow),
    ("noc", "Painel NOC", NocWindow),
    ("connectivity", "Conectividade", ConnectivityWindow),
    ("devices", "Equipamentos", DevicesWindow),
    ("ping", "Ping", PingWindow),
    ("tracert", "Traceroute", TracertWindow),
    ("nslookup", "Consulta DNS", NSLookupWindow),
    ("mtr", ROUTE_NAME, MTRWindow),
    ("speedtest", "Teste de velocidade", SpeedtestWindow),
    ("lan", "Rede local", LanWindow),
    ("wifi", "Wi-Fi", WifiWindow),
    ("ports", "Portas TCP", PortScannerWindow),
    ("tcp_path", "Caminho TCP", TCPPathWindow),
    ("checks", "Histórico", ChecksWindow),
    ("about", "Sobre", AboutWindow),
    ("settings", "Configurações", SettingsWindow),
]


class MainWindow(QMainWindow):
    def __init__(self, *, monitor=True):
        super().__init__()
        self.config = ConfigManager()
        self.setWindowTitle(f"{APP_NAME} {RELEASE_CANDIDATE} v{APP_VERSION}".replace("  ", " "))
        self.setWindowIcon(QIcon(str(ASSETS_DIR / "icons" / "app_icon.png")))
        self.resize(1280, 760)
        self.setMinimumSize(1024, 600)
        self._closing = False
        self.restore_request = None
        self._kiosk = False
        self._compact = None
        self._manual_sidebar = None
        self._public_ip = ""
        self._local_ip = ""
        self._setup_ui()
        if monitor:
            self.checks_view.attach(self)
            if self.config.get("start_noc"):
                self.btn_noc.click()
            self._start_background_workers()

    def _setup_ui(self):
        central = QWidget()
        central.setObjectName("root")
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.sidebar = QFrame()
        self.sidebar.setObjectName("sidebar")
        layout.addWidget(self.sidebar)
        bar = QVBoxLayout(self.sidebar)
        bar.setContentsMargins(12, 12, 12, 12)
        bar.setSpacing(2)
        header = QHBoxLayout()
        self.logo = label("")
        self.logo.setPixmap(self.windowIcon().pixmap(28, 28))
        self.brand = label("Network Suite", "brand")
        self.toggle = QToolButton()
        self.toggle.setObjectName("flat")
        self.toggle.setIcon(icon("toggle"))
        self.toggle.setFixedSize(32, 32)
        self.toggle.clicked.connect(self._toggle_sidebar)
        header.addWidget(self.logo)
        header.addWidget(self.brand, 1)
        header.addWidget(self.toggle, 0, Qt.AlignCenter)
        bar.addLayout(header)
        bar.addSpacing(6)
        self.stacked_widget = QStackedWidget()
        self.buttons = []
        for key, title, ctor in PAGES:
            if key == "checks":
                bar.addStretch()
            if key in ("ping", "about"):
                divider = QFrame()
                divider.setObjectName("divider")
                divider.setFixedHeight(1)
                bar.addSpacing(2)
                bar.addWidget(divider)
                bar.addSpacing(2)
            page = ctor()
            setattr(self, ("port_scanner" if key == "ports" else key) + "_view", page)
            self.stacked_widget.addWidget(page)
            btn = QPushButton()
            btn.setObjectName("nav")
            btn.setAccessibleName(title)
            btn.setIcon(icon(key))
            btn.setIconSize(QSize(18, 18))
            btn.setCheckable(True)
            btn.setAutoExclusive(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(
                lambda checked=False, view=page: self.stacked_widget.setCurrentWidget(view)
            )
            setattr(self, "btn_" + key, btn)
            self.buttons.append(btn)
            bar.addWidget(btn)
            for table in page.findChildren(QTableWidget):
                prepare_table(table)
            for attr in ("btn_start", "btn_refresh", "btn_check_update", "btn_save"):
                if hasattr(page, attr) and getattr(page, attr).property("primary") is None:
                    getattr(page, attr).setProperty("primary", True)
        self.settings_view.backup.restore_requested.connect(self._restore_after_close)
        self.devices_view.inventory.noc_days = self.config.get("noc_days")
        self.noc_view.bind(self.devices_view)
        self.lan_view.internet_busy = lambda: self.speedtest_view.worker is not None
        self.speedtest_view.lan_busy = lambda: self.lan_view.running
        self.lan_view.busy_changed.connect(
            lambda active: self._show_monitor_status(self.btn_lan, active)
        )
        self.noc_view.fullscreen.connect(self.toggle_noc)
        self.noc_view.inventory_requested.connect(self.btn_devices.click)
        self.checks_view.devices_requested.connect(self.device_history)
        self.checks_view.stability_requested.connect(self.speedtest_view.monitor.open_history)
        self.connectivity_view.open_dns.connect(self.btn_nslookup.click)
        self.connectivity_view.monitoring.connect(
            lambda active: self._show_monitor_status(self.btn_connectivity, active)
        )
        self.devices_view.monitoring.connect(
            lambda active: self._show_monitor_status(self.btn_devices, active)
        )
        self.btn_dashboard.setChecked(True)
        self._set_compact(self.width() < 1160)
        right = QVBoxLayout()
        right.setSpacing(0)
        right.addWidget(self.stacked_widget, 1)
        self.footer = QFrame()
        self.footer.setObjectName("footer")
        row = QHBoxLayout(self.footer)
        row.setContentsMargins(20, 4, 16, 4)
        row.setSpacing(12)
        self.lbl_status = label("Verificando rede")
        self.lbl_ip_local = mono(label("IP local   —"))
        self.lbl_ip_publico = mono(label("IP público   Oculto"))
        self.eye = QToolButton()
        self.eye.setObjectName("flat")
        self.eye.setFixedSize(28, 28)
        self.eye.setCheckable(True)
        self.eye.setVisible(self.config.get("lookup_public_ip"))
        self.eye.setChecked(self.config.get("show_public_ip"))
        self.eye.toggled.connect(self._display_address)
        row.addWidget(self.lbl_status)
        row.addStretch()
        row.addWidget(self.lbl_ip_local)
        row.addSpacing(12)
        row.addWidget(self.lbl_ip_publico)
        row.addWidget(self.eye)
        self._display_address()
        right.addWidget(self.footer)
        layout.addLayout(right, 1)
        self.settings_view.saved.connect(self._settings_changed)

    def device_history(self):
        self.btn_devices.click()
        devices = self.devices_view
        if devices.loaded and devices.devices and not devices.busy:
            devices.open_history()
        elif devices.busy:
            devices.history_after_load = True

    def toggle_noc(self):
        if self._kiosk:
            self._kiosk = False
            self.sidebar.show()
            self.footer.show()
            self.noc_view.manage.show()
            self.noc_view.expand.setText("Tela cheia")
            if self._was_max:
                self.showMaximized()
            else:
                self.showNormal()
                self.restoreGeometry(self._size_before)
        else:
            self.btn_noc.click()
            self._was_max = self.isMaximized()
            self._size_before = self.saveGeometry()
            self._kiosk = True
            self.sidebar.hide()
            self.footer.hide()
            self.noc_view.manage.hide()
            self.noc_view.expand.setText("Sair da tela cheia")
            self.showFullScreen()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_F11 or (self._kiosk and event.key() == Qt.Key_Escape):
            if not event.isAutoRepeat():
                self.toggle_noc()
            event.accept()
            return
        super().keyPressEvent(event)

    def _show_monitor_status(self, button, active):
        button.setProperty("monitoring", active)
        button.setToolTip(
            button.accessibleName() + " em monitoramento"
            if active
            else (button.accessibleName() if self._compact else "")
        )
        button.style().unpolish(button)
        button.style().polish(button)

    def _toggle_sidebar(self):
        self._manual_sidebar = not self._compact
        self._set_compact(self._manual_sidebar)

    def _set_compact(self, value):
        if value == self._compact:
            return
        self._compact = value
        self.sidebar.setFixedWidth(68 if value else 224)
        self.logo.setVisible(not value)
        self.brand.setVisible(not value)
        action = "Expandir menu" if value else "Recolher menu"
        self.toggle.setToolTip(action)
        self.toggle.setAccessibleName(action)
        for btn in self.buttons:
            btn.setProperty("compact", value)
            btn.setText("" if value else "  " + btn.accessibleName())
            btn.setToolTip(
                btn.accessibleName() + " em monitoramento"
                if btn.property("monitoring")
                else ROUTE_TITLE
                if btn is self.btn_mtr
                else (btn.accessibleName() if value else "")
            )
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "buttons") and self._manual_sidebar is None:
            self._set_compact(self.width() < 1160)

    def _settings_changed(self):
        self.devices_view.inventory.noc_days = self.config.get("noc_days")
        if self.checks_view.worker.isRunning():
            self.checks_view.worker.submit("policy", self.checks_view.policy())
        if not self.config.get("lookup_public_ip"):
            self._public_ip = ""
        self._display_address()
        self.eye.setVisible(self.config.get("lookup_public_ip"))
        self.eye.setChecked(self.config.get("show_public_ip"))
        if hasattr(self, "net_worker"):
            self.net_worker.configure(
                self.config.get("refresh_interval"), self.config.get("lookup_public_ip")
            )

    def _start_background_workers(self):
        self.net_worker = NetworkStatusWorker(
            interval=self.config.get("refresh_interval"), enabled=self.config.get("lookup_public_ip")
        )
        self.net_worker.data_updated.connect(self._update_footer)
        self.traffic = TrafficWorker()
        self.traffic.sample.connect(self._traffic_sample)
        self.traffic.start()
        self.net_worker.start()

    def _traffic_sample(self, sample):
        new_ip = sample["ip"]
        if self._local_ip != new_ip:
            self._local_ip = new_ip
            self._public_ip = ""
            self.net_worker.configure(
                self.config.get("refresh_interval"), self.config.get("lookup_public_ip")
            )
        self.speedtest_view.set_interface(sample["name"], new_ip)
        self.dashboard_view.on_traffic(sample)
        self._display_address()

    def _update_footer(self, data):
        if not self.config.get("lookup_public_ip"):
            return
        self._public_ip = data.get("public_ip", "")
        self._display_address()

    def _display_address(self):
        show = self.eye.isChecked()

        action = "Ocultar IP público" if show else "Mostrar IP público"
        if self.eye.toolTip() != action:
            self.eye.setIcon(icon("hide" if show else "show"))
            self.eye.setToolTip(action)
            self.eye.setAccessibleName(action)
        self.lbl_ip_local.setText("IP local   " + (self._local_ip or "—"))
        self.lbl_ip_publico.setText(
            "IP público   " + ((self._public_ip or "Indisponível") if show else "Oculto")
        )
        if not self.config.get("lookup_public_ip"):
            self.lbl_ip_publico.setText("IP público   Consulta desativada")
        text = "Online" if self._public_ip else ("Rede local" if self._local_ip else "Sem rota IPv4")
        if self.lbl_status.text() != text:
            self.lbl_status.setText(text)
            tone(self.lbl_status, "good" if self._public_ip else "secondary")

    def _restore_after_close(self, request):
        self.restore_request = request
        self.setEnabled(False)
        QTimer.singleShot(0, self.close)

    def closeEvent(self, event):
        workers = [getattr(self, key, None) for key in ("net_worker", "traffic")]
        for index in range(self.stacked_widget.count()):
            page = self.stacked_widget.widget(index)
            if page is self.checks_view:
                continue
            workers.extend(
                getattr(page, key, None)
                for key in (
                    "worker",
                    "monitor_worker",
                    "checker_worker",
                    "downloader_worker",
                    "storage",
                    "report_worker",
                )
            )
        active = [w for w in workers if isinstance(w, QThread) and w.isRunning()]
        if active:
            event.ignore()
            if not self._closing:
                self._closing = True
                self.setEnabled(False)
                self.lbl_status.setText("Encerrando tarefas…")
                for worker in active:
                    worker.requestInterruption()
                    if hasattr(worker, "stop"):
                        worker.stop()
            QTimer.singleShot(80, self.close)
            return
        journal = self.checks_view.worker
        if journal.isRunning():
            event.ignore()
            self.setEnabled(False)
            self._closing = True
            journal.finish()
            QTimer.singleShot(60, self.close)
            return
        self.devices_view.tray.hide()
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    loopback = "--verificar-loopback" in sys.argv
    smoke = loopback or "--verificar-inicio" in sys.argv
    logger = setup_logger("NetworkSuite", "main.log")
    apply_theme(app)
    app.setWindowIcon(QIcon(str(ASSETS_DIR / "icons" / "app_icon.png")))
    if smoke:
        return run_window(app, logger, smoke, loopback)
    try:
        with profile_session(DATA_DIR):
            code = run_window(app, logger, smoke, loopback)
    except (OSError, sqlite3.Error, BackupError) as exc:
        detail = (
            str(exc) if isinstance(exc, BackupError) else "Verifique o acesso à pasta de dados locais."
        )
        QMessageBox.warning(None, "Perfil indisponível", detail)
        return 1
    if not code and app.restore_request is not None:
        return finish_restore(app.restore_request)
    return code


def run_window(app, logger, smoke, loopback):
    splash = SplashScreen()
    splash.show()
    app.processEvents()
    try:
        window = MainWindow(monitor=not smoke)
    except Exception:
        logger.exception("Falha ao iniciar o aplicativo")
        raise
    window.show()
    splash.close()
    if smoke:
        # Exercita o carregamento do pacote e o loop do Qt sem iniciar consultas externas.
        valid = (
            window.stacked_widget.count() == len(PAGES)
            and not window.windowIcon().pixmap(24, 24).isNull()
            and bool(app.styleSheet())
        )
        if valid and getattr(sys, "frozen", False):
            from ui.notices import load_notices
            from utils import release_trust

            notices = load_notices(ASSETS_DIR / "avisos.json")
            valid = "Bibliotecas nativas" in notices and all(
                any(title.startswith(package + " ") for title in notices)
                for package in ("PySide6-Essentials", "shiboken6", "cryptography", "Python")
            )
            valid = valid and window.about_view.fingerprint == release_trust.fingerprint()
            if sys.platform == "win32":
                from PySide6.QtNetwork import QSslSocket

                valid = valid and QSslSocket.supportsSsl() and QSslSocket.activeBackend() == "schannel"
        if "--sha256-chave" in sys.argv:
            index = sys.argv.index("--sha256-chave") + 1
            valid = valid and index < len(sys.argv) and sys.argv[index] == window.about_view.fingerprint
        if valid and loopback:
            # Teste do pacote com inventário temporário e tráfego só de loopback.
            import secrets
            from pathlib import Path
            from tempfile import TemporaryDirectory

            from PySide6.QtNetwork import QHostAddress, QTcpServer

            from reports.noc import collect, export_report
            from workers.device_history import Inventory
            from workers.noc import configure, snapshot
            from workers.profile_backup import create_backup
            from workers.profile_restore import backup_path, restore_profile
            from workers.services import Service

            # Confere os componentes nativos da criptografia dentro do executável.
            with TemporaryDirectory() as sandbox:
                source = Path(sandbox) / "original"
                destination = Path(sandbox) / "destino"
                archive = backup_path(source)
                secret = secrets.token_urlsafe(24)
                (source / "settings.json").write_text('{"delay_ms":187}', encoding="utf-8")
                result = create_backup(source, archive, secret)
                restore_profile(destination, archive, secret, result.digest)
                if '"delay_ms": 187' not in (destination / "settings.json").read_text(encoding="utf-8"):
                    return 2

            temporary = TemporaryDirectory()
            inventory = Inventory(Path(temporary.name) / "test.sqlite")
            inventory.devices()
            local = inventory.register("Loopback", "127.0.0.1")
            report = collect(inventory, 1, local.key, 99.9, compare=True).masked()
            for ext, prefix in (("pdf", b"%PDF"), ("txt", b"Disponibilidade"), ("csv", b"\xef\xbb\xbf")):
                sample = Path(temporary.name) / f"relatorio.{ext}"
                export_report(sample, report)
                if not sample.read_bytes().startswith(prefix):
                    return 2
            listener = QTcpServer(window)
            if not listener.listen(QHostAddress("127.0.0.1"), 0):
                temporary.cleanup()
                return 2
            configure(inventory, local, Service("TCP", listener.serverPort()))
            monitor = DevicesWindow(inventory)
            monitor.populate([local])
            monitor.toggle()
            ping = window.ping_view
            trace = window.tracert_view
            ping.input_host.setText("127.0.0.1")
            trace.input_host.setText("127.0.0.1")
            ping.start_ping()
            trace.start_tracert()
            timer = QTimer(window)
            timer.setInterval(100)

            def verify():
                if ping.table.rowCount() and ping.worker.isRunning():
                    ping.stop_ping()
                responded = monitor.table.item(0, 2).text() == "Respondeu"
                if responded:
                    monitor.worker.stop()
                if (
                    not ping.worker.isRunning()
                    and not trace.worker.isRunning()
                    and not monitor.worker.isRunning()
                ):
                    matched = (
                        responded
                        and inventory.records([local])[0].stats.replies > 0
                        and snapshot(inventory, 1).lines[0].successes > 0
                        and ping.table.rowCount() > 0
                        and trace.table.rowCount() > 0
                        and ping.table.item(0, 2).text() == "127.0.0.1"
                        and trace.table.item(0, 2).text() == "127.0.0.1"
                    )
                    listener.close()
                    temporary.cleanup()
                    app.exit(0 if matched else 2)

            timer.timeout.connect(verify)
            timer.start()
            QTimer.singleShot(15000, monitor.worker.stop)
            QTimer.singleShot(15000, ping.stop_ping)
            QTimer.singleShot(15000, trace.stop_tracert)
        else:
            QTimer.singleShot(100, lambda: app.exit(0 if valid else 1))
    code = app.exec()
    app.restore_request = window.restore_request
    return code


if __name__ == "__main__":
    sys.exit(main())
