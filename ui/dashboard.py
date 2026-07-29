# ui/dashboard.py
import socket
import psutil
import pyqtgraph as pg
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame, QGridLayout
from PySide6.QtCore import QTimer, Qt
from collections import deque

class DashboardCard(QFrame):
    """Componente de Card padronizado para a Dashboard."""
    def __init__(self, title: str, value: str = "-") -> None:
        super().__init__()
        self.setObjectName("DashboardCard")
        self.setStyleSheet("""
            QFrame#DashboardCard {
                background-color: #1E1E1E;
                border-radius: 10px;
                border: 1px solid #333333;
            }
        """)
        layout = QVBoxLayout(self)
        
        self.lbl_title = QLabel(title)
        self.lbl_title.setStyleSheet("color: #888888; font-size: 11pt; font-weight: bold;")
        self.lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        self.lbl_value = QLabel(value)
        self.lbl_value.setStyleSheet("color: #0078D4; font-size: 16pt; font-weight: bold;")
        self.lbl_value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        layout.addWidget(self.lbl_title)
        layout.addWidget(self.lbl_value)
        self.setMinimumHeight(100)

    def set_value(self, value: str) -> None:
        self.lbl_value.setText(value)

class DashboardWindow(QWidget):
    """Tela da Dashboard com status atual e gráficos de recursos do sistema."""
    def __init__(self) -> None:
        super().__init__()
        self.cpu_data = deque([0]*60, maxlen=60)
        self.ram_data = deque([0]*60, maxlen=60)
        self._setup_ui()
        self._start_monitoring()

    def _setup_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(20, 20, 20, 20)
        main_layout.setSpacing(20)

        # Header
        title = QLabel("Visão Geral do Sistema e Rede")
        title.setStyleSheet("font-size: 18pt; font-weight: bold; color: #FFFFFF;")
        main_layout.addWidget(title)

        # Cards Layout
        cards_layout = QGridLayout()
        self.card_cpu = DashboardCard("Uso de CPU", "0%")
        self.card_ram = DashboardCard("Uso de Memória", "0%")
        
        self.card_adapter = DashboardCard("Adaptador de Rede", "Buscando...")
        
        # --- NOVO: CARD DE USO DE DISCO ---
        self.card_disk = DashboardCard("💾 Uso de Disco", "0%")
        # ----------------------------------
        
        cards_layout.addWidget(self.card_cpu, 0, 0)
        cards_layout.addWidget(self.card_ram, 0, 1)
        cards_layout.addWidget(self.card_adapter, 0, 2)
        cards_layout.addWidget(self.card_disk, 0, 3)
        main_layout.addLayout(cards_layout)

        # Gráficos de Monitoramento (PyQtGraph)
        graphs_layout = QHBoxLayout()
        pg.setConfigOption('background', '#121212')
        pg.setConfigOption('foreground', '#E0E0E0')
        
        # Gráfico CPU
        self.graph_cpu = pg.PlotWidget(title="Histórico de CPU (%)")
        self.graph_cpu.setYRange(0, 100)
        self.graph_cpu.showGrid(x=True, y=True, alpha=0.2)
        self.plot_cpu = self.graph_cpu.plot(pen=pg.mkPen(color='#0078D4', width=2))
        graphs_layout.addWidget(self.graph_cpu)

        # Gráfico RAM
        self.graph_ram = pg.PlotWidget(title="Histórico de Memória (%)")
        self.graph_ram.setYRange(0, 100)
        self.graph_ram.showGrid(x=True, y=True, alpha=0.2)
        self.plot_ram = self.graph_ram.plot(pen=pg.mkPen(color='#28A745', width=2))
        graphs_layout.addWidget(self.graph_ram)

        main_layout.addLayout(graphs_layout)
        
    def _get_active_adapter(self) -> str:
        """Descobre o nome do adaptador de rede ativo com acesso à internet."""
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("8.8.8.8", 80))
                local_ip = s.getsockname()[0]

            for interface_name, addrs in psutil.net_if_addrs().items():
                for addr in addrs:
                    if addr.address == local_ip:
                        return interface_name
        except Exception:
            pass
        return "Desconectado"
        
    def _start_monitoring(self) -> None:
        """Inicia um QTimer rápido para atualizar recursos visuais (gráficos locais)."""
        adapter_name = self._get_active_adapter()
        self.card_adapter.set_value(adapter_name)
        
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._update_system_stats)
        self.timer.start(1000) 

    def _update_system_stats(self) -> None:
        cpu = psutil.cpu_percent()
        ram = psutil.virtual_memory().percent
        
        # --- LÓGICA DO DISCO ---
        # Lê a porcentagem de uso do diretório raiz ('/' mapeia para o C: no Windows)
        try:
            disk = psutil.disk_usage('/').percent
        except Exception:
            disk = 0.0
        
        # Atualiza Cards
        self.card_cpu.set_value(f"{cpu}%")
        self.card_ram.set_value(f"{ram}%")
        self.card_disk.set_value(f"{disk}%")
        
        # Atualiza Gráficos
        self.cpu_data.append(cpu)
        self.ram_data.append(ram)
        self.plot_cpu.setData(list(self.cpu_data))
        self.plot_ram.setData(list(self.ram_data))