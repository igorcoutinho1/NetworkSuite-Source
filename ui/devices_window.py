"""Monitor ICMP para uma lista explícita de equipamentos."""

import sqlite3
from collections import deque
from datetime import datetime

from PySide6.QtCore import QRectF, Qt, QThread, Signal
from PySide6.QtGui import QColor, QIcon, QPainter
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QMessageBox,
    QPushButton,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from config import ConfigManager
from constants import ASSETS_DIR
from reports.devices import export_devices, latency
from reports.stability import percent
from ui.dashboard import panel
from ui.device_dialog import DeviceHistory, Registration
from utils.theme import AMBER, MINT, RED, SUB, label, prepare_table, tone
from workers.device_history import MAX_DEVICES, PERIOD, THRESHOLD, Inventory
from workers.device_worker import DeviceWorker
from workers.incidents import Rules

WINDOW = 30
STATES = {
    "ok": ("Respondeu", MINT),
    "down": ("Sem resposta", RED),
    "unknown": ("Inconclusivo", SUB),
    "waiting": ("Aguardando", SUB),
    "pending": ("Perda", AMBER),
}


class Recent(QWidget):
    def __init__(self):
        super().__init__()
        self.samples = deque(maxlen=WINDOW)
        self.setToolTip(
            "Da esquerda para a direita. Verde indica resposta, amarelo indica perda isolada, vermelho indica interrupção e cinza indica medição inconclusiva."
        )

    def append(self, state, threshold=THRESHOLD):
        self.samples.append(state)
        if state == "down":
            for i in range(2, min(len(self.samples), threshold) + 1):
                if self.samples[-i] == "pending":
                    self.samples[-i] = "down"
        self.setAccessibleName(
            f"{self.samples.count('ok')} respostas nas últimas {len(self.samples)} coletas"
        )
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        step = (self.width() - 16) / WINDOW
        for i in range(WINDOW):
            idx = i + len(self.samples) - WINDOW
            color = STATES[self.samples[idx]][1] if idx >= 0 else "#353E48"
            height = 18 if idx >= 0 else 6
            painter.fillRect(
                QRectF(8 + i * step, (self.height() - height) / 2, max(1, step - 1.6), height),
                QColor(color),
            )
        painter.end()


class StorageTask(QThread):
    def run(self):
        self.error = ""
        self.value = None
        try:
            self.value = self.operation()
        except ValueError as exc:
            self.error = str(exc)
        except (OSError, sqlite3.Error, RuntimeError, TypeError, OverflowError):
            self.error = "Não foi possível acessar os dados. Confira a pasta e as permissões."


class DevicesWindow(QWidget):
    monitoring = Signal(bool)

    def __init__(self, inventory=None):
        super().__init__()
        self.inventory = inventory or Inventory()
        self.devices = []
        self.active = frozenset()
        self.running = False
        self.loaded = False
        self.history_after_load = False
        self.busy = False
        self.history = None
        self.worker = DeviceWorker(self.inventory, self)
        self.worker.updated.connect(self.update_rows)
        self.worker.failed.connect(self.failed)
        self.worker.finished.connect(self.stopped)
        self.storage = StorageTask(self)
        self.storage.finished.connect(self.completed)
        self.tray = QSystemTrayIcon(QIcon(str(ASSETS_DIR / "icons" / "app_icon.png")), self)
        self.tray.setToolTip("Network Suite · Equipamentos")
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)
        header = QHBoxLayout()
        header.addWidget(label("Equipamentos", "title"), 1)
        self.add_btn = QPushButton("Cadastrar")
        self.add_btn.clicked.connect(self.register)
        header.addWidget(self.add_btn)
        self.btn_start = QPushButton("Iniciar monitor")
        self.btn_start.clicked.connect(self.toggle)
        header.addWidget(self.btn_start)
        root.addLayout(header)
        sub = QHBoxLayout()
        self.when = label("")
        self.apply_rules()
        sub.addWidget(self.when, 1)
        self.notifications = QCheckBox("Alertas do sistema")
        supported = QSystemTrayIcon.isSystemTrayAvailable() and QSystemTrayIcon.supportsMessages()
        self.notifications.setEnabled(supported)
        self.notifications.setToolTip(
            "Mostra o nome do equipamento na abertura e na recuperação dos incidentes do painel NOC."
            if supported
            else "A bandeja do sistema está indisponível. Os avisos continuam nesta tela."
        )
        self.notifications.toggled.connect(self.configure_tray)
        sub.addWidget(self.notifications)
        root.addLayout(sub)
        frame, body = panel()
        counts = QHBoxLayout()
        self.numbers = []
        for text, kind in [
            ("Cadastrados", "info"),
            ("Com resposta", "good"),
            ("Pendente ou inconclusivo", "warning"),
            ("Sem resposta", "error"),
        ]:
            stack = QVBoxLayout()
            stack.setSpacing(4)
            stack.addWidget(label(text))
            metric = label("—", "metric")
            tone(metric, kind)
            stack.addWidget(metric)
            counts.addLayout(stack, 1)
            self.numbers.append(metric)
        body.addLayout(counts)
        root.addWidget(frame)
        row = QHBoxLayout()
        self.session = label("Monitor parado", "section")
        row.addWidget(self.session, 1)
        self.updated_at = label("")
        row.addWidget(self.updated_at)
        root.addLayout(row)
        self.table = QTableWidget(0, 6)
        self.table.setAccessibleName("Disponibilidade ICMP por equipamento")
        self.table.setHorizontalHeaderLabels(
            ["Equipamento", "Destino", "Estado", "Latência", "Disponibilidade", "Últimas 30"]
        )
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        prepare_table(self.table)
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(QHeaderView.Stretch)
        for i in (0, 1):
            self.table.horizontalHeaderItem(i).setTextAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        for col, width in [(2, 128), (3, 91), (4, 132), (5, 156)]:
            head.setSectionResizeMode(col, QHeaderView.Fixed)
            self.table.setColumnWidth(col, width)
        self.table.itemSelectionChanged.connect(self.controls)
        root.addWidget(self.table, 1)
        self.empty = label("Cadastre um equipamento autorizado para começar.", "section")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setWordWrap(True)
        root.addWidget(self.empty, 1)
        footer = QHBoxLayout()
        self.status = label("Os endereços e o histórico ficam neste computador.")
        self.status.setWordWrap(True)
        footer.addWidget(self.status, 1)
        self.remove_btn = QPushButton("Remover")
        self.remove_btn.clicked.connect(self.remove)
        footer.addWidget(self.remove_btn)
        self.history_btn = QPushButton("Histórico e relatórios")
        self.history_btn.clicked.connect(self.open_history)
        footer.addWidget(self.history_btn)
        root.addLayout(footer)
        self.table.hide()
        self.counts([0, "—", "—", "—"])
        self.controls()

    def showEvent(self, event):
        super().showEvent(event)
        if not self.loaded and not self.busy:
            self.request(self.inventory.devices, self.populate)

    def request(self, operation, callback):
        if self.busy:
            return
        self.busy = True
        self.storage.operation = operation
        self.callback = callback
        self.controls()
        self.storage.start()

    def completed(self):
        self.busy = False
        self.storage.operation = None
        result, self.storage.value = self.storage.value, None
        callback, self.callback = self.callback, None
        if self.storage.error:
            self.message(self.storage.error, "error")
            if self.history:
                self.history.status.setText(self.storage.error)
                self.history.setEnabled(True)
        elif not getattr(self.window(), "_closing", False):
            callback(result)
        self.controls()
        if self.history_after_load:
            self.history_after_load = False
            if self.devices and not self.history and not getattr(self.window(), "_closing", False):
                self.open_history()

    def message(self, text, kind="secondary"):
        self.status.setText(text)
        self.status.setToolTip(text)
        tone(self.status, kind)

    def controls(self):
        unlocked = not self.running and not self.busy and self.loaded
        self.add_btn.setEnabled(unlocked and len(self.devices) < MAX_DEVICES)
        self.btn_start.setEnabled(
            self.running and not self.worker.stop_event.is_set() or unlocked and bool(self.devices)
        )
        self.remove_btn.setEnabled(unlocked and bool(self.table.selectedItems()))
        self.history_btn.setEnabled(not self.busy and bool(self.devices))

    def populate(self, devices):
        self.loaded = True
        self.devices = devices
        self.status.setToolTip("")
        self.message("Os endereços e o histórico ficam neste computador.")
        self.table.setRowCount(0)
        self.table.setRowCount(len(devices))
        self.table.verticalHeader().setDefaultSectionSize(45)
        self.table.setVisible(bool(devices))
        self.empty.setVisible(not devices)
        for row, d in enumerate(devices):
            for col, text in enumerate([d.name, d.host, "Aguardando", "—", "—"]):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                if col >= 2:
                    item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row, col, item)
            recent = Recent()
            recent.setAttribute(Qt.WA_TransparentForMouseEvents)
            info = QTableWidgetItem("")
            info.setToolTip(recent.toolTip())
            self.table.setItem(row, 5, info)
            self.table.setCellWidget(row, 5, recent)
        self.counts([len(devices), "—", "—", "—"])
        self.updated_at.clear()
        self.controls()

    def counts(self, values):
        for label_value, value in zip(self.numbers, values, strict=True):
            label_value.setText(str(value))

    def register(self):
        dialog = Registration(self.devices, self)
        if dialog.exec():
            name = dialog.alias.text()
            host = dialog.host.text()
            self.request(lambda: self.inventory.register(name, host), self.registered)
        dialog.deleteLater()

    def registered(self, device):
        self.populate([*self.devices, device])
        self.message("Equipamento cadastrado. Inicie o monitor para medir a disponibilidade.")

    def remove(self):
        row = self.table.currentRow()
        if row < 0 or self.running:
            return
        device = self.devices[row]
        if (
            QMessageBox.question(
                self,
                "Remover equipamento",
                f"Remover {device.name} ({device.host}) e apagar todo o histórico desse equipamento?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            == QMessageBox.Yes
        ):
            self.request(
                lambda: self.inventory.remove(device),
                lambda _: self.populate([d for d in self.devices if d != device]),
            )

    def apply_rules(self):
        if not self.running:
            self.worker.rules = Rules.load(ConfigManager())
            self.when.setText(
                f"ICMP a cada {PERIOD} s    ·    Interrupção após {self.worker.rules.losses} perdas seguidas"
            )

    def configure_tray(self):
        self.tray.setVisible(self.running and self.notifications.isChecked())

    def toggle(self):
        if self.running:
            self.worker.stop()
            self.btn_start.setEnabled(False)
            self.session.setText("Encerrando coleta…")
            return
        self.apply_rules()
        if not self.worker.begin(self.devices):
            return
        self.running = True
        self.populate(self.devices)
        self.configure_tray()
        self.btn_start.setText("Parar monitor")
        self.monitoring.emit(True)
        self.session.setText("Sessão em andamento")
        self.message(
            "Filtros podem bloquear ICMP. O monitor também verifica os serviços configurados no painel NOC."
        )
        self.controls()

    def failed(self, text):
        self.message(text, "error")

    def stopped(self):
        self.running = False
        self.active = frozenset()
        self.tray.hide()
        self.btn_start.setText("Iniciar monitor")
        self.session.setText("Monitor parado")
        self.monitoring.emit(False)
        self.controls()

    def update_rows(self, readings, active):
        if not self.running or self.worker.stop_event.is_set():
            return
        self.active = active
        counts = [len(self.devices), 0, 0, 0]
        alerts = []
        threshold = self.worker.rules.losses
        warning = False
        for r in readings:
            row = self.devices.index(r.device)
            state = r.sample.state
            if state == "miss":
                state = "down" if r.misses >= threshold else "pending"
            title, color = STATES[state]
            counts[{"ok": 1, "unknown": 2, "pending": 2, "down": 3}[state]] += 1
            if state == "pending":
                title += f" {r.misses}/{threshold}"
            for col, text in enumerate([title, latency(r.sample.rtt), percent(r.stats.availability)], 2):
                cell = self.table.item(row, col)
                cell.setText(text)
                cell.setToolTip(
                    text if state != "unknown" else "Confira o nome, as permissões e o utilitário ping."
                )
            self.table.item(row, 2).setForeground(QColor(color))
            self.table.cellWidget(row, 5).append(state, threshold)
            for recovered, notice in r.alerts:
                alerts.append(f"{r.device.name} · {notice}")
                warning |= not recovered
            if r.signal:
                msg = "voltou a responder" if r.signal == "up" else "sem resposta ICMP"
                alerts.append(f"{r.device.name} · {msg}")
        self.counts(counts)
        clock = datetime.fromtimestamp(max(r.sample.wall for r in readings)).strftime("%H:%M:%S")
        self.updated_at.setText(f"Última coleta   {clock}")
        if alerts:
            details = "\n".join(alerts)
            extra = f"   (+{len(alerts) - 1})" if len(alerts) > 1 else ""
            self.message(
                f"{clock}   {alerts[0]}{extra}",
                "error" if warning or any(r.signal == "down" for r in readings) else "good",
            )
            self.status.setToolTip(details)
            if self.tray.isVisible():
                self.tray.showMessage(
                    "Network Suite · Equipamentos", details, QSystemTrayIcon.Information, 8000
                )

    def open_history(self):
        devices, active = tuple(self.devices), self.active
        self.request(lambda: self.inventory.records(devices, active), self.show_history)

    def show_history(self, records):
        self.history = DeviceHistory(records, self)
        self.history.finished.connect(self.dismiss)
        self.history.open()

    def dismiss(self):
        self.history.deleteLater()
        self.history = None

    def save_report(self, path, records):
        self.history.setEnabled(False)
        self.history.status.setText("Gerando relatório…")
        self.request(lambda: export_devices(path, records), self.saved)

    def saved(self, _):
        self.message("Relatório salvo.", "good")
        if self.history:
            self.history.status.setText("Relatório salvo.")
            self.history.setEnabled(True)
