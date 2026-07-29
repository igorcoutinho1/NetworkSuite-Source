# main.py
import sys
import logging
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                               QHBoxLayout, QLabel, QPushButton, QStackedWidget, QFrame)
from PySide6.QtCore import Qt
from constants import APP_NAME, APP_VERSION, LOG_FILE
from config import ConfigManager
from utils.theme import apply_theme
from utils.logger import setup_logger
from ui.splash import SplashScreen
from ui.dashboard import DashboardWindow
from workers.ip_worker import NetworkStatusWorker
from ui.ping_window import PingWindow
from ui.tracert_window import TracertWindow
from ui.nslookup_window import NSLookupWindow
from ui.mtr_window import MTRWindow
from ui.speedtest_window import SpeedtestWindow
from ui.wifi_window import WifiWindow
from ui.port_scanner_window import PortScannerWindow  
from ui.settings_window import SettingsWindow
from ui.about_window import AboutWindow
from ui.tcp_path_window import TCPPathWindow
from PySide6.QtGui import QIcon
import os
# main.py
import sys

# --- FIX DEFINITIVO PARA O SPEEDTEST COM --noconsole ---
# Cria um terminal invisível com a propriedade fileno() para enganar a biblioteca
class DummyStream:
    def __init__(self, fd):
        self.fd = fd
    def write(self, data):
        pass
    def read(self, size=-1):
        return ""
    def flush(self):
        pass
    def fileno(self):
        return self.fd

if sys.stdout is None:
    sys.stdout = DummyStream(1)
if sys.stderr is None:
    sys.stderr = DummyStream(2)
if sys.stdin is None:
    sys.stdin = DummyStream(0)
# -------------------------------------------------------

import logging
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                               QHBoxLayout, QLabel, QPushButton, QStackedWidget, QFrame)
from PySide6.QtCore import Qt
from constants import APP_NAME, APP_VERSION, LOG_FILE
# ... (todo o resto do seu código main.py continua normal a partir daqui) ...

class MainWindow(QMainWindow):
    """Janela Principal com Sidebar Compacta, Conteúdo Dinâmico e Rodapé em Tempo Real."""
    def __init__(self) -> None:
        super().__init__()
        self.config = ConfigManager()
        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        # --- CÓDIGO DO ÍCONE ---
       # --- CÓDIGO DO ÍCONE (COM BÚSSOLA PARA PYINSTALLER) ---
        if hasattr(sys, '_MEIPASS'):
            # Se estiver rodando como .exe, busca na pasta temporária
            base_path = sys._MEIPASS
        else:
            # Se estiver no VSCode, busca na pasta normal
            base_path = os.path.dirname(__file__)
            
        icon_path = os.path.join(base_path, "assets", "icons", "app_icon.png")
        self.setWindowIcon(QIcon(icon_path))
        # -----------------------
        # -----------------------
        self.resize(1280, 720)
        self.setMinimumSize(1024, 600)
        
        self._setup_ui()
        self._start_background_workers()

    def _setup_ui(self) -> None:
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        # Layout Principal Horizontal (Sidebar + Lado Direito)
        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # 1. Barra Lateral (Sidebar corrigida para não ficar espaçada)
        self.sidebar = QFrame()
        self.sidebar.setFixedWidth(220)
        self.sidebar.setStyleSheet("background-color: #1A1A1A; border-right: 1px solid #333333;")
        sidebar_layout = QVBoxLayout(self.sidebar)
        sidebar_layout.setContentsMargins(8, 12, 8, 12)
        sidebar_layout.setSpacing(4)  # Espaçamento reduzido e uniforme entre os botões

        # Criação dos Botões do Menu Lateral
        self.btn_dashboard = self._create_nav_button("📊 Dashboard")
        self.btn_ping = self._create_nav_button("📡 Ping")
        self.btn_tracert = self._create_nav_button("🛣 Tracert")
        self.btn_nslookup = self._create_nav_button("🌐 NSLookup")
        self.btn_mtr = self._create_nav_button("📈 MTR")
        self.btn_speedtest = self._create_nav_button("🚀 Speed Test")
        self.btn_wifi = self._create_nav_button("📶 Wi-Fi")
        self.btn_ports = self._create_nav_button("🚪 Portas")
        self.btn_tcp_path = self._create_nav_button("🛣️ Telnet / TCP Path")
        self.btn_about = self._create_nav_button("ℹ️ Sobre")
        self.btn_settings = self._create_nav_button("⚙ Configurações")
        
        sidebar_layout.addWidget(self.btn_dashboard)
        sidebar_layout.addWidget(self.btn_ping)
        sidebar_layout.addWidget(self.btn_tracert)
        sidebar_layout.addWidget(self.btn_nslookup)
        sidebar_layout.addWidget(self.btn_mtr)
        sidebar_layout.addWidget(self.btn_speedtest)
        sidebar_layout.addWidget(self.btn_wifi)
        sidebar_layout.addWidget(self.btn_ports)
        sidebar_layout.addWidget(self.btn_tcp_path)
        sidebar_layout.addStretch()  # Empurra as configurações para o rodapé da sidebar de forma limpa
        sidebar_layout.addWidget(self.btn_about)    
        sidebar_layout.addWidget(self.btn_settings)

        # 2. Lado Direito (Telas + Rodapé)
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        # Stacked Widget (Alternar entre as telas sem duplicações)
        self.stacked_widget = QStackedWidget()
        
        self.dashboard_view = DashboardWindow()
        self.ping_view = PingWindow()
        self.tracert_view = TracertWindow()
        self.nslookup_view = NSLookupWindow()
        self.mtr_view = MTRWindow()
        self.speedtest_view = SpeedtestWindow()
        self.wifi_view = WifiWindow()
        self.port_scanner_view = PortScannerWindow()
        self.tcp_path_view = TCPPathWindow()
        self.about_view = AboutWindow()
        self.settings_view = SettingsWindow()
        
        # Adicionando ordenadamente ao StackedWidget
        self.stacked_widget.addWidget(self.dashboard_view)   # Index 0
        self.stacked_widget.addWidget(self.ping_view)        # Index 1
        self.stacked_widget.addWidget(self.tracert_view)     # Index 2
        self.stacked_widget.addWidget(self.nslookup_view)    # Index 3
        self.stacked_widget.addWidget(self.mtr_view)         # Index 4
        self.stacked_widget.addWidget(self.speedtest_view)   # Index 5
        self.stacked_widget.addWidget(self.wifi_view)        # Index 6
        self.stacked_widget.addWidget(self.port_scanner_view)# Index 7
        self.stacked_widget.addWidget(self.settings_view) # Index 8
        self.stacked_widget.addWidget(self.tcp_path_view)  # Index 9
        self.stacked_widget.addWidget(self.about_view )# Index 10

        # Conexões limpas dos botões com as telas correspondentes
        self.btn_dashboard.clicked.connect(lambda: self.stacked_widget.setCurrentIndex(0))
        self.btn_ping.clicked.connect(lambda: self.stacked_widget.setCurrentIndex(1))
        self.btn_tracert.clicked.connect(lambda: self.stacked_widget.setCurrentIndex(2))
        self.btn_nslookup.clicked.connect(lambda: self.stacked_widget.setCurrentIndex(3))
        self.btn_mtr.clicked.connect(lambda: self.stacked_widget.setCurrentIndex(4))
        self.btn_speedtest.clicked.connect(lambda: self.stacked_widget.setCurrentIndex(5))
        self.btn_wifi.clicked.connect(lambda: self.stacked_widget.setCurrentIndex(6))
        self.btn_ports.clicked.connect(lambda: self.stacked_widget.setCurrentIndex(7))
        self.btn_settings.clicked.connect(lambda: self.stacked_widget.setCurrentIndex(8))
        self.btn_tcp_path.clicked.connect(lambda: self.stacked_widget.setCurrentIndex(9))
        self.btn_about.clicked.connect(lambda: self.stacked_widget.setCurrentIndex(10))
        
        # 3. Rodapé (Status Bar)
        self.footer = QFrame()
        self.footer.setFixedHeight(35)
        self.footer.setStyleSheet("background-color: #0078D4; color: white;")
        footer_layout = QHBoxLayout(self.footer)
        footer_layout.setContentsMargins(10, 0, 10, 0)
        
        self.lbl_status = QLabel("Status: Iniciando...")
        self.lbl_ip_local = QLabel("IP Local: Buscando...")
        self.lbl_ip_publico = QLabel("IP Público: Buscando...")
        
        footer_layout.addWidget(self.lbl_status)
        footer_layout.addStretch()
        footer_layout.addWidget(self.lbl_ip_local)
        footer_layout.addStretch()
        footer_layout.addWidget(self.lbl_ip_publico)

        right_layout.addWidget(self.stacked_widget)
        right_layout.addWidget(self.footer)

        main_layout.addWidget(self.sidebar)
        main_layout.addWidget(right_panel)

    def _create_nav_button(self, text: str) -> QPushButton:
        """Cria e estiliza botões compactos para a barra lateral."""
        btn = QPushButton(text)
        btn.setFixedHeight(36)
        btn.setStyleSheet("""
            QPushButton {
                text-align: left; padding-left: 12px; border: none; font-size: 10pt; background: transparent; color: #CCCCCC;
            }
            QPushButton:hover { background-color: #333333; border-radius: 5px; color: #FFFFFF; }
            QPushButton:checked { background-color: #0078D4; border-radius: 5px; color: #FFFFFF; font-weight: bold; }
        """)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setCheckable(True)
        btn.setAutoExclusive(True)
        return btn

    def _start_background_workers(self) -> None:
        self.net_worker = NetworkStatusWorker(interval=30)
        self.net_worker.data_updated.connect(self._update_footer)
        self.net_worker.start()

    def _update_footer(self, data: dict) -> None:
        self.lbl_status.setText(f"Status: {data.get('status')}")
        self.lbl_ip_local.setText(f"IP Local: {data.get('local_ip')}")
        self.lbl_ip_publico.setText(f"IP Público: {data.get('public_ip')}")

    def closeEvent(self, event) -> None:
        if hasattr(self, 'net_worker'):
            self.net_worker.stop()
        event.accept()

def main() -> None:
    logger = setup_logger("NetworkSuite", "main.log", level=logging.INFO)
    logger.info("Inicializando a aplicação Network Diagnostic Suite...")

    try:
        app = QApplication(sys.argv)
        apply_theme(app)
        
        main_window = MainWindow()
        main_window.btn_dashboard.setChecked(True)
        
        splash = SplashScreen()
        splash.finished.connect(main_window.show)
        splash.start_loading()
        
        sys.exit(app.exec())
    except Exception as e:
        logger.critical(f"Erro fatal ao iniciar a aplicação: {e}", exc_info=True)

if __name__ == "__main__":
    main()