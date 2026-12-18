from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from config import ConfigManager
from utils.theme import label, tone


class SettingsWindow(QWidget):
    saved = Signal()

    def __init__(self):
        super().__init__()
        self.config = ConfigManager()
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(16)
        root.addWidget(label("Configurações", "title"))
        box = QFrame()
        box.setObjectName("panel")
        body = QVBoxLayout(box)
        body.setContentsMargins(20, 20, 20, 20)
        body.setSpacing(12)
        body.addWidget(label("Pasta dos relatórios", "section"))
        row = QHBoxLayout()
        self.input_export_path = QLineEdit()
        self.input_export_path.setAccessibleName("Pasta dos relatórios")
        row.addWidget(self.input_export_path)
        self.btn_browse = QPushButton("Escolher pasta")
        self.btn_browse.clicked.connect(self._browse_folder)
        row.addWidget(self.btn_browse)
        body.addLayout(row)
        body.addSpacing(8)
        body.addWidget(label("Endereço público", "section"))
        self.lookup_public = QCheckBox("Consultar o IP público no serviço ipify")
        body.addWidget(self.lookup_public)
        row = QHBoxLayout()
        row.addWidget(label("Intervalo de consulta"))
        self.spin_interval = QSpinBox()
        self.spin_interval.setRange(10, 300)
        self.spin_interval.setSuffix(" segundos")
        self.spin_interval.setAccessibleName("Intervalo de consulta do IP público")
        row.addWidget(self.spin_interval)
        row.addStretch()
        body.addLayout(row)
        self.show_public = QCheckBox("Mostrar o IP público ao abrir o aplicativo")
        body.addWidget(self.show_public)
        self.lookup_public.toggled.connect(self.spin_interval.setEnabled)
        self.lookup_public.toggled.connect(self.show_public.setEnabled)
        root.addWidget(box)
        row = QHBoxLayout()
        self.status = label("")
        self.status.setWordWrap(True)
        row.addWidget(self.status, 1)
        self.btn_save = QPushButton("Salvar configurações")
        self.btn_save.clicked.connect(self._save_settings)
        row.addWidget(self.btn_save)
        root.addLayout(row)
        root.addStretch()
        self._load_current_settings()

    def _load_current_settings(self):
        self.input_export_path.setText(self.config.get("export_path"))
        self.spin_interval.setValue(self.config.get("refresh_interval"))
        self.lookup_public.setChecked(self.config.get("lookup_public_ip"))
        self.spin_interval.setEnabled(self.lookup_public.isChecked())
        self.show_public.setEnabled(self.lookup_public.isChecked())
        self.show_public.setChecked(self.config.get("show_public_ip"))

    def _browse_folder(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Pasta dos relatórios", self.input_export_path.text()
        )
        if folder:
            self.input_export_path.setText(folder)

    def _save_settings(self):
        try:
            directory = Path(self.input_export_path.text().strip()).expanduser()
            if not directory.is_absolute() or (directory.exists() and not directory.is_dir()):
                raise ValueError("Escolha uma pasta válida com o caminho completo.")
            self.config.update(
                export_path=str(directory),
                refresh_interval=self.spin_interval.value(),
                show_public_ip=self.show_public.isChecked(),
                lookup_public_ip=self.lookup_public.isChecked(),
            )
            self.saved.emit()
            self.status.setText("Configurações salvas")
            tone(self.status, "good")
        except (OSError, ValueError, RuntimeError) as exc:
            tone(self.status, "error")
            self.status.setText(f"Não foi possível salvar. {exc}")
