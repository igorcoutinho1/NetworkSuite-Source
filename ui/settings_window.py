from pathlib import Path

from PySide6.QtCore import QStandardPaths, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from config import JOURNAL_DAYS, NOC_DAYS, SPEED_DAYS, ConfigManager
from constants import DATA_DIR, ROUTE_NAME
from ui.backup import BackupPanel
from ui.devices_window import StorageTask
from ui.storage_panel import StoragePanel
from utils.theme import label, tone


class SettingsWindow(QWidget):
    saved = Signal()

    def __init__(self):
        super().__init__()
        self.config = ConfigManager()
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(11)
        root.addWidget(label("Configurações", "title"))
        self.tabs = QTabWidget()
        self.tabs.setObjectName("preferences")
        root.addWidget(self.tabs, 1)
        box = QFrame()
        self.tabs.addTab(box, "Geral")
        body = QVBoxLayout(box)
        body.setContentsMargins(20, 20, 20, 20)
        body.setSpacing(8)
        body.addWidget(label("Pasta dos relatórios", "section"))
        row = QHBoxLayout()
        self.input_export_path = QLineEdit()
        self.input_export_path.setAccessibleName("Pasta dos relatórios")
        row.addWidget(self.input_export_path)
        self.btn_browse = QPushButton("Escolher pasta")
        self.btn_browse.clicked.connect(self._browse_folder)
        desktop = QPushButton("Área de Trabalho")
        desktop.clicked.connect(
            lambda: self.input_export_path.setText(
                QStandardPaths.writableLocation(QStandardPaths.DesktopLocation)
            )
        )
        row.addWidget(desktop)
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
        body.addSpacing(8)
        body.addWidget(label("Inicialização", "section"))
        self.noc = QCheckBox("Abrir no painel NOC")
        body.addWidget(self.noc)
        body.addStretch()
        privacy = QFrame()
        self.tabs.addTab(privacy, "Histórico e privacidade")
        options = QVBoxLayout(privacy)
        options.setContentsMargins(20, 16, 20, 16)
        options.setSpacing(6)
        self.journal_days = self._period(options, "Diário de verificações", JOURNAL_DAYS)
        self.remember = QCheckBox("Salvar verificações e recuperar as últimas rodadas de conectividade")
        self.summary_only = QCheckBox(
            f"Salvar apenas o resumo de Ping, Traceroute, DNS, Rede local, Wi-Fi, {ROUTE_NAME} e Caminho TCP"
        )
        options.addWidget(self.remember)
        options.addWidget(self.summary_only)
        self.remember.toggled.connect(self.summary_only.setEnabled)
        detail = label(
            "O resumo omite o destino e as linhas de cada novo teste. A exportação continua completa."
        )
        detail.setWordWrap(True)
        options.addWidget(detail)
        options.addSpacing(4)
        self.speed_days = self._period(options, "Teste de velocidade", SPEED_DAYS)
        self.save_speed = QCheckBox(
            "Salvar novos testes de velocidade e mostrar a última medição ao abrir"
        )
        options.addWidget(self.save_speed)
        self.noc_days = self._period(options, "Medições do NOC", NOC_DAYS)
        note = label(
            "Para comparar duas semanas, escolha 15 dias. A próxima coleta remove as medições do NOC fora do prazo e preserva os incidentes."
        )
        note.setWordWrap(True)
        options.addWidget(note)
        options.addStretch()
        location = label("Dados locais   ·   " + str(DATA_DIR))
        location.setWordWrap(True)
        location.setToolTip(str(DATA_DIR))
        options.addWidget(location)
        row = QHBoxLayout()
        self.status = label("")
        self.status.setWordWrap(True)
        row.addWidget(self.status, 1)
        self.btn_save = QPushButton("Salvar configurações")
        self.btn_save.clicked.connect(self._save_settings)
        row.addWidget(self.btn_save)
        root.addLayout(row)
        self.backup = BackupPanel()
        self.tabs.addTab(self.backup, "Backup local")
        self.storage = StorageTask(self)
        self.usage = StoragePanel(
            self.storage, DATA_DIR / "database", (self.journal_days, self.speed_days, self.noc_days)
        )
        self.tabs.addTab(self.usage, "Armazenamento")
        self.tabs.currentChanged.connect(self._change_tab)
        self._load_current_settings()

    @property
    def worker(self):
        return self.backup.worker

    def _change_tab(self, index):
        editing = self.tabs.widget(index) not in (self.backup, self.usage)
        if self.tabs.widget(index) is self.usage:
            self.usage.load()
        self.btn_save.setVisible(editing)
        self.status.setVisible(editing)

    @staticmethod
    def _period(layout, title, choices):
        line = QHBoxLayout()
        line.addWidget(label(title, "section"), 1)
        line.addWidget(label("Manter por"))
        combo = QComboBox()
        combo.setAccessibleName("Prazo de retenção de " + title)
        combo.setMinimumWidth(156)
        for days in choices:
            combo.addItem("Sem limite" if not days else "1 dia" if days == 1 else f"{days} dias", days)
        line.addWidget(combo)
        layout.addLayout(line)
        return combo

    def _load_current_settings(self):
        for combo, key in (
            (self.journal_days, "journal_days"),
            (self.speed_days, "speed_days"),
            (self.noc_days, "noc_days"),
        ):
            combo.setCurrentIndex(combo.findData(self.config.get(key)))
        self.save_speed.setChecked(self.config.get("save_speed"))
        self.summary_only.setChecked(self.config.get("summary_only"))
        self.summary_only.setEnabled(self.config.get("remember_checks"))
        self.input_export_path.setText(self.config.get("export_path"))
        self.remember.setChecked(self.config.get("remember_checks"))
        self.noc.setChecked(self.config.get("start_noc"))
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
            shortened = []
            for name, combo, key in (
                ("Diário", self.journal_days, "journal_days"),
                ("Velocidade", self.speed_days, "speed_days"),
                ("Medições do NOC na próxima coleta", self.noc_days, "noc_days"),
            ):
                days = combo.currentData()
                if days and days < (self.config.get(key) or float("inf")):
                    shortened.append(f"{name}   ·   {combo.currentText()}")
            if (
                shortened
                and QMessageBox.question(
                    self,
                    "Reduzir prazo do histórico",
                    "Os registros anteriores aos novos prazos serão removidos.\n\n"
                    + "\n".join(shortened)
                    + "\n\nAplicar e salvar?",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                != QMessageBox.Yes
            ):
                self.status.setText("Alterações ainda não salvas.")
                tone(self.status, "secondary")
                return
            self.config.update(
                export_path=str(directory),
                journal_days=self.journal_days.currentData(),
                speed_days=self.speed_days.currentData(),
                noc_days=self.noc_days.currentData(),
                save_speed=self.save_speed.isChecked(),
                summary_only=self.summary_only.isChecked(),
                remember_checks=self.remember.isChecked(),
                start_noc=self.noc.isChecked(),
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
