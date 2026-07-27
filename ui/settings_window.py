# ui/settings_window.py
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, 
                               QPushButton, QLineEdit, QFileDialog, QGroupBox, 
                               QFormLayout, QSpinBox, QMessageBox)
from PySide6.QtCore import Qt
from config import ConfigManager

class SettingsWindow(QWidget):
    """Tela para gerenciar preferências e configurações globais do sistema."""
    def __init__(self) -> None:
        super().__init__()
        self.config = ConfigManager()
        self._setup_ui()
        self._load_current_settings()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(20)

        # --- CABEÇALHO ---
        title = QLabel("⚙ Configurações do Sistema")
        title.setStyleSheet("font-size: 18pt; font-weight: bold; color: #FFFFFF;")
        layout.addWidget(title)

        # --- GRUPO 1: EXPORTAÇÃO E RELATÓRIOS ---
        group_export = QGroupBox("Relatórios e Exportação")
        group_export.setStyleSheet("""
            QGroupBox {
                font-size: 12pt; font-weight: bold; color: #0078D4; 
                border: 1px solid #333333; border-radius: 8px; margin-top: 10px;
            }
            QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; }
        """)
        export_layout = QFormLayout(group_export)
        export_layout.setContentsMargins(15, 25, 15, 15)
        export_layout.setSpacing(15)

        self.input_export_path = QLineEdit()
        self.input_export_path.setStyleSheet("padding: 5px; border-radius: 4px; background-color: #2D2D2D; color: #FFF; border: 1px solid #444;")
        
        self.btn_browse = QPushButton("Procurar...")
        self.btn_browse.setStyleSheet("padding: 5px 15px; background-color: #333; border-radius: 4px; color: #FFF;")
        self.btn_browse.clicked.connect(self._browse_folder)

        # Envolvemos em um QWidget para evitar o aviso "QLayout::addChildLayout"
        path_widget = QWidget()
        path_layout = QHBoxLayout(path_widget)
        path_layout.setContentsMargins(0, 0, 0, 0)
        path_layout.addWidget(self.input_export_path)
        path_layout.addWidget(self.btn_browse)

        lbl_path = QLabel("Pasta de Salvamento Padrão:")
        lbl_path.setStyleSheet("color: #CCCCCC; font-size: 11pt;")
        export_layout.addRow(lbl_path, path_widget)
        layout.addWidget(group_export)

        # --- GRUPO 2: MONITORAMENTO ---
        group_monitor = QGroupBox("Monitoramento em Tempo Real")
        group_monitor.setStyleSheet(group_export.styleSheet())
        monitor_layout = QFormLayout(group_monitor)
        monitor_layout.setContentsMargins(15, 25, 15, 15)
        monitor_layout.setSpacing(15)

        self.spin_interval = QSpinBox()
        self.spin_interval.setRange(10, 300)
        self.spin_interval.setSuffix(" segundos")
        self.spin_interval.setStyleSheet("padding: 5px; border-radius: 4px; background-color: #2D2D2D; color: #FFF; border: 1px solid #444;")

        lbl_interval = QLabel("Atualização do Rodapé (IP):")
        lbl_interval.setStyleSheet("color: #CCCCCC; font-size: 11pt;")
        monitor_layout.addRow(lbl_interval, self.spin_interval)
        layout.addWidget(group_monitor)

        layout.addStretch()

        # --- BOTÃO SALVAR ---
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self.btn_save = QPushButton("💾 Salvar Configurações")
        self.btn_save.setFixedSize(220, 40)
        self.btn_save.setStyleSheet("""
            QPushButton { background-color: #28A745; color: white; font-weight: bold; border-radius: 6px; font-size: 11pt; }
            QPushButton:hover { background-color: #218838; }
        """)
        self.btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save.clicked.connect(self._save_settings)
        btn_layout.addWidget(self.btn_save)

        layout.addLayout(btn_layout)

    def _browse_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Selecione a Pasta de Exportação")
        if folder:
            self.input_export_path.setText(folder)

    def _load_current_settings(self) -> None:
        """Carrega configurações respeitando a assinatura restrita de 1 argumento do config.py."""
        # Carregando o Caminho de Exportação
        try:
            default_path = self.config.get("export_path")
            if not default_path:
                default_path = "./exports"
        except Exception:
            default_path = "./exports"
            
        self.input_export_path.setText(str(default_path))

        # Carregando o Intervalo
        try:
            interval = self.config.get("refresh_interval")
            if not interval:
                interval = 30
        except Exception:
            interval = 30
            
        self.spin_interval.setValue(int(interval))

    def _save_settings(self) -> None:
        """Salva as configurações preenchidas na tela."""
        try:
            # Envia as alterações para o gerenciador
            self.config.set("export_path", self.input_export_path.text())
            self.config.set("refresh_interval", self.spin_interval.value())
            
            # Se o seu config.py tiver uma função de salvar em disco (ex: num arquivo .json)
            if hasattr(self.config, 'save'):
                self.config.save()
                
            QMessageBox.information(self, "Sucesso", "Configurações atualizadas!\nO aplicativo irá usar esses dados a partir de agora.")
        except Exception as e:
            QMessageBox.warning(self, "Aviso", f"Não foi possível gravar as configurações permanentemente: {str(e)}")