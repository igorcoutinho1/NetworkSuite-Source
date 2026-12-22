"""Painel NOC. A leitura do histórico não inicia verificações de rede."""

from datetime import datetime

from PySide6.QtCore import QLocale, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from config import ConfigManager
from reports.devices import latency
from reports.stability import duration, percent
from ui.dashboard import panel
from ui.devices_window import StorageTask
from ui.incidents import AlertDialog, IncidentDialog
from ui.noc_report import ReportDialog
from utils.theme import AMBER, BLUE, MINT, RED, SUB, label, prepare_table, tone
from workers import noc
from workers.device_history import Stats
from workers.services import PROTOCOLS, Service


def clock(epoch, hours):
    return datetime.fromtimestamp(epoch).strftime("%d/%m %Hh" if hours == 168 else "%H:%M")


class Chart(QWidget):
    def __init__(self, available):
        super().__init__()
        self.available = available
        self.setAccessibleName("Disponibilidade ICMP" if available else "Latência média ICMP")
        self.setMinimumHeight(92)
        self.setMouseTracking(True)
        self.values = []
        self.cursor = None
        self.data = None

    def display(self, snapshot):
        self.cursor = None
        self.data = snapshot
        self.values = [s.availability if self.available else s.average for s in snapshot.points]
        self.hours = snapshot.step * len(snapshot.points) // 3600
        self.update()

    def mouseMoveEvent(self, event):
        if self.data is None:
            return
        x = event.position().x()
        index = round((x - 55) * (len(self.values) - 1) / max(1, self.width() - 64))
        if 0 <= index < len(self.values):
            self.cursor = index
            point = self.data.points[index]
            start = self.data.start + index * self.data.step
            stamp = datetime.fromtimestamp(start).strftime("%d/%m  %H:%M")
            value = percent(point.availability) if self.available else latency(point.average)
            QToolTip.showText(
                event.globalPosition().toPoint(),
                f"{stamp}    ·    {value}\n{point.replies} respostas    ·    {duration(point.observed)} observados",
                self,
            )
            self.update()

    def leaveEvent(self, event):
        self.cursor = None
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            w, h = self.width(), self.height()
            font = p.font()
            font.setPixelSize(11)
            p.setFont(font)
            peak = max((v for v in self.values if v is not None), default=0)
            maximum = 100 if self.available else max(5, int(peak * 1.12 / 5 + 1) * 5)
            for part in (0, 0.5, 1):
                y = 10 + (h - 37) * part
                p.setPen(QColor("#333C46"))
                p.drawLine(QPointF(55, y), QPointF(w - 8, y))
                p.setPen(QColor(SUB))
                p.drawText(
                    QRectF(0, y - 9, 47, 18),
                    Qt.AlignRight | Qt.AlignVCenter,
                    f"{maximum * (1 - part):g}" + ("%" if self.available else ""),
                )
            if not self.values:
                return
            for pos in (0, 0.5, 1):
                stamp = clock(
                    min(self.data.now, self.data.start + (len(self.values) - 1) * self.data.step * pos),
                    self.hours,
                )
                p.drawText(
                    QRectF(42 + (w - 137) * pos, h - 20, 94, 18),
                    Qt.AlignVCenter
                    | (Qt.AlignLeft if not pos else Qt.AlignRight if pos == 1 else Qt.AlignHCenter),
                    stamp,
                )
            if all(v is None for v in self.values):
                p.setPen(QColor(SUB))
                p.drawText(QRectF(55, 8, w - 63, h - 35), Qt.AlignCenter, "Sem amostras no período")
                return
            p.setRenderHint(QPainter.Antialiasing)
            previous = None
            accent = QColor(MINT if self.available else BLUE)
            for i, value in enumerate(self.values):
                x = 55 + (w - 64) * i / (len(self.values) - 1)
                if i == self.cursor:
                    p.setPen(QPen(QColor(SUB), 1, Qt.DashLine))
                    p.drawLine(QPointF(x, 8), QPointF(x, h - 24))
                if value is None:
                    previous = None
                    continue
                pos = QPointF(x, 10 + (h - 37) * (1 - value / maximum))
                p.setPen(QPen(accent, 2))
                if previous is not None:
                    p.drawLine(previous, pos)
                if (
                    previous is None
                    or i == self.cursor
                    or i == len(self.values) - 1
                    or self.values[i + 1] is None
                ):
                    p.setBrush(accent)
                    p.drawEllipse(pos, 2.3, 2.3)
                previous = pos
        finally:
            p.end()


class ServiceDialog(QDialog):
    def __init__(self, lines, selected, parent):
        super().__init__(parent)
        self.setWindowTitle("Monitorar serviço")
        self.setMinimumWidth(455)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(12)
        self.equipment = QComboBox()
        self.equipment.setMinimumContentsLength(18)
        self.equipment.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.equipment.setAccessibleName("Equipamento autorizado")
        for line in lines:
            self.equipment.addItem(f"{line.device.name}   ·   {line.device.host}", line)
            if line.device.key == selected:
                self.equipment.setCurrentIndex(self.equipment.count() - 1)
        root.addWidget(label("Equipamento autorizado"))
        root.addWidget(self.equipment)
        row = QHBoxLayout()
        self.protocol = QComboBox()
        self.protocol.addItems(["Só ICMP", *PROTOCOLS])
        self.protocol.setAccessibleName("Protocolo")
        row.addWidget(self.protocol, 1)
        row.addWidget(label("Porta"))
        self.port = QSpinBox()
        self.port.setAccessibleName("Porta")
        self.port.setRange(1, 65535)
        row.addWidget(self.port)
        root.addLayout(row)
        self.info = label("")
        self.info.setWordWrap(True)
        root.addWidget(self.info)
        note = label(
            "A mudança vale ao iniciar o monitor. Trocar ou remover o serviço apaga a série anterior desse serviço e preserva o histórico ICMP."
        )
        note.setWordWrap(True)
        root.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Salvar")
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.protocol.currentTextChanged.connect(self.describe)
        self.equipment.currentIndexChanged.connect(self.load)
        self.load()

    def load(self):
        configured = self.equipment.currentData().service
        self.protocol.setCurrentText(configured.protocol if configured else "Só ICMP")
        self.describe()
        if configured:
            self.port.setValue(configured.port)

    def describe(self):
        kind = self.protocol.currentText()
        self.port.setEnabled(kind in PROTOCOLS)
        self.port.setValue(PROTOCOLS.get(kind, 443))
        self.info.setText(
            {
                "Só ICMP": "Nenhum serviço adicional será consultado.",
                "TCP": "Abre a conexão e fecha sem enviar dados.",
                "HTTP": "Envia HEAD / sem credenciais. Aceita respostas de 200 a 399.",
                "HTTPS": "Verifica o certificado e envia HEAD / sem credenciais. Aceita respostas de 200 a 399.",
            }[kind]
        )

    def selection(self):
        protocol = self.protocol.currentText()
        return (
            self.equipment.currentData().device,
            Service(protocol, self.port.value()) if protocol in PROTOCOLS else None,
        )


class NocWindow(QWidget):
    fullscreen = Signal()
    inventory_requested = Signal()

    def __init__(self):
        super().__init__()
        self.config = ConfigManager()
        self.storage = StorageTask(self)
        self.storage.finished.connect(self.ready)
        self.busy = False
        self.pending = False
        self.snapshot = None
        self.monitor = None
        self.event_dialog = None
        self.report_worker = StorageTask(self)
        self.report_dialog = None
        self.timer = QTimer(self)
        self.timer.setInterval(60000)
        self.timer.timeout.connect(self.refresh)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 14)
        root.setSpacing(10)
        top = QHBoxLayout()
        top.addWidget(label("Painel NOC", "title"), 1)
        self.manage = QPushButton("Equipamentos")
        self.manage.clicked.connect(self.inventory_requested.emit)
        self.start = QPushButton("Iniciar monitor")
        self.start.setProperty("primary", True)
        self.start.clicked.connect(self.toggle)
        self.expand = QPushButton("Tela cheia")
        self.expand.setToolTip("F11 para alternar. Esc para sair.")
        self.expand.clicked.connect(self.fullscreen.emit)
        self.rules = QPushButton("Alertas")
        self.rules.clicked.connect(self.open_rules)
        self.report_btn = QPushButton("Relatório")
        self.report_btn.setToolTip("Comparar equipamentos e exportar os incidentes deste período.")
        self.report_btn.clicked.connect(self.open_report)
        for btn in (self.manage, self.rules, self.report_btn, self.start, self.expand):
            top.addWidget(btn)
        root.addLayout(top)
        filters = QHBoxLayout()
        self.focus = QComboBox()
        self.focus.setAccessibleName("Equipamento dos gráficos")
        self.focus.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.focus.setMinimumContentsLength(13)
        self.focus.addItem("Todos os equipamentos", None)
        filters.addWidget(self.focus, 1)
        self.period = QComboBox()
        self.period.setAccessibleName("Período observado")
        for name, hours in [("Última hora", 1), ("Últimas 24 h", 24), ("Últimos 7 dias", 168)]:
            self.period.addItem(name, hours)
        self.period.setCurrentIndex(self.period.findData(self.config.get("noc_hours")))
        filters.addWidget(self.period)
        filters.addSpacing(8)
        filters.addWidget(label("Meta de SLA"))
        self.goal = QDoubleSpinBox()
        self.goal.setLocale(QLocale("pt_BR"))
        self.goal.setAccessibleName("Meta de disponibilidade ICMP")
        self.goal.setRange(0.01, 100)
        self.goal.setDecimals(2)
        self.goal.setSingleStep(0.1)
        self.goal.setSuffix(" %")
        self.goal.setValue(self.config.get("sla") / 100)
        filters.addWidget(self.goal)
        self.edit = QPushButton("Configurar serviço")
        self.edit.clicked.connect(self.configure)
        filters.addWidget(self.edit)
        root.addLayout(filters)
        self.goal.valueChanged.connect(self.score)
        self.goal.editingFinished.connect(self.preferences)
        self.period.currentIndexChanged.connect(self.preferences)
        self.period.currentIndexChanged.connect(self.refresh)
        self.focus.currentIndexChanged.connect(self.refresh)
        graph = QHBoxLayout()
        self.charts = []
        self.metrics = []
        for i, title in enumerate(("Disponibilidade ICMP", "Latência média (ms)")):
            box, layout = panel()
            layout.setContentsMargins(14, 9, 14, 7)
            layout.setSpacing(3)
            line = QHBoxLayout()
            line.addWidget(label(title, "brand"))
            line.addStretch()
            value = label("—", "reading")
            tone(value, "good" if not i else "info")
            line.addWidget(value)
            self.metrics.append(value)
            layout.addLayout(line)
            chart = Chart(i == 0)
            layout.addWidget(chart, 1)
            self.charts.append(chart)
            graph.addWidget(box, 1)
        root.addLayout(graph, 4)
        line = QHBoxLayout()
        self.result = label("Sem medições")
        self.result.setWordWrap(True)
        line.addWidget(self.result, 1)
        self.stamp = label("Monitor parado   ·   Sem coleta")
        self.stamp.setMinimumWidth(254)
        line.addWidget(self.stamp)
        root.addLayout(line)
        summary = QHBoxLayout()
        self.heading = label("Interrupções ICMP por equipamento", "section")
        summary.addWidget(self.heading, 1)
        self.services = label("Serviços   —")
        self.services.setAccessibleName("Sucesso das verificações de serviço")
        summary.addWidget(self.services)
        summary.addSpacing(10)
        self.incidents = QPushButton("Incidentes")
        self.incidents.clicked.connect(self.open_incidents)
        summary.addWidget(self.incidents)
        root.addLayout(summary)
        self.table = QTableWidget(0, 6)
        self.table.setAccessibleName("Interrupções e serviços no período")
        self.table.setHorizontalHeaderLabels(
            [
                "Equipamento",
                "Interrupções",
                "Tempo sem resposta",
                "Disponibilidade",
                "Serviço",
                "Último resultado",
            ]
        )
        prepare_table(self.table)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(QHeaderView.Stretch)
        for col, width in ((1, 104), (2, 152), (3, 128), (4, 110), (5, 165)):
            head.setSectionResizeMode(col, QHeaderView.Fixed)
            self.table.setColumnWidth(col, width)
        self.table.horizontalHeaderItem(0).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.cellClicked.connect(self.choose)
        self.table.cellActivated.connect(self.choose)
        root.addWidget(self.table, 5)
        self.empty = label(
            "Cadastre equipamentos autorizados e inicie o monitor para acompanhar a rede.", "section"
        )
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setWordWrap(True)
        root.addWidget(self.empty, 5)
        self.table.hide()
        self.status = label("As medições anteriores ficam disponíveis mesmo com o monitor parado.")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.controls()

    def bind(self, monitor):
        self.monitor = monitor
        monitor.monitoring.connect(self.refresh)
        monitor.worker.updated.connect(self.refresh)
        monitor.storage.finished.connect(self.refresh)
        monitor.worker.failed.connect(self.failed)

    def open_report(self):
        if self.report_dialog or not self.monitor or self.report_worker.isRunning():
            return
        self.report_dialog = ReportDialog(self)
        self.report_dialog.finished.connect(self.dismiss_report)
        self.report_dialog.open()
        self.report_dialog.load()

    def dismiss_report(self):
        self.report_dialog.deleteLater()
        self.report_dialog = None

    def open_rules(self):
        dialog = AlertDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def open_incidents(self):
        if self.event_dialog or not self.snapshot:
            return
        self.event_dialog = IncidentDialog(self)
        self.event_dialog.update_data(self.snapshot)
        self.event_dialog.finished.connect(self.dismiss_events)
        self.event_dialog.open()

    def dismiss_events(self):
        self.event_dialog.deleteLater()
        self.event_dialog = None

    def failed(self, message):
        self.status.setText(message)
        tone(self.status, "error")

    def toggle(self):
        if self.monitor:
            self.monitor.toggle()
            self.controls()

    def controls(self):
        running = bool(self.monitor and self.monitor.running)
        self.rules.setEnabled(self.monitor is not None)
        self.report_btn.setEnabled(bool(self.snapshot and self.snapshot.lines and self.monitor))
        self.incidents.setEnabled(bool(self.snapshot))
        self.start.setText("Parar monitor" if running else "Iniciar monitor")
        self.start.setEnabled(
            bool(self.monitor and self.monitor.btn_start.isEnabled()) and (running or not self.busy)
        )
        self.edit.setEnabled(
            bool(self.snapshot and self.snapshot.lines) and not running and not self.busy
        )
        self.edit.setToolTip("Pare o monitor para editar o serviço." if running else "")

    def preferences(self):
        hours = self.period.currentData()
        try:
            self.config.update(sla=round(self.goal.value() * 100), noc_hours=hours)
        except OSError:
            self.failed("Não foi possível salvar as preferências do painel.")

    def showEvent(self, event):
        super().showEvent(event)
        self.timer.start()
        if self.monitor and not self.monitor.loaded and not self.monitor.busy:
            self.monitor.request(self.monitor.inventory.devices, self.monitor.populate)
        self.refresh()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def refresh(self, *_):
        if not self.isVisible() or not self.monitor or getattr(self.window(), "_closing", False):
            return
        if self.busy:
            self.pending = True
            return
        if not self.monitor.loaded:
            if not self.monitor.busy:
                self.failed("Não foi possível ler o cadastro local.")
            return
        self.pending = False
        hours = self.period.currentData()
        key = self.focus.currentData()
        store = self.monitor.inventory
        active = self.monitor.active
        self.run(lambda: noc.snapshot(store, hours, key, active=active))

    def run(self, operation):
        self.busy = True
        self.controls()
        self.storage.operation = operation
        self.storage.start()

    def ready(self):
        self.busy = False
        self.storage.operation = None
        result, self.storage.value = self.storage.value, None
        if self.storage.error:
            self.failed("Falha ao consultar ou gravar o histórico local.")
        elif result is None:
            self.pending = True
        else:
            self.display(result)
        self.controls()
        if self.pending:
            self.refresh()

    def configure(self):
        if self.monitor.running or self.busy or not self.snapshot:
            return
        dialog = ServiceDialog(self.snapshot.lines, self.focus.currentData(), self)
        if dialog.exec():
            device, service = dialog.selection()
            store = self.monitor.inventory
            self.run(lambda: noc.configure(store, device, service))
        dialog.deleteLater()

    def choose(self, row, column):
        index = self.focus.findData(self.snapshot.lines[row].device.key)
        self.focus.setCurrentIndex(index)

    def score(self):
        if not self.snapshot:
            return
        points = self.snapshot.points
        stats = Stats(*(sum(values) for values in zip(*(p.values() for p in points), strict=True)))
        self.metrics[0].setText(percent(stats.availability))
        tone(
            self.metrics[0],
            "secondary"
            if stats.availability is None
            else "good"
            if stats.availability >= self.goal.value()
            else "warning",
        )
        self.metrics[0].setToolTip("Soma do tempo observado em todos os equipamentos do filtro.")
        self.metrics[1].setText(latency(stats.average))
        ok = stats.availability is not None and stats.availability >= self.goal.value()
        result = (
            "Dentro da meta"
            if ok
            else "Abaixo da meta"
            if stats.availability is not None
            else "Sem tempo observado"
        )
        period = (
            "Tempo somado"
            if self.snapshot.selected is None and len(self.snapshot.lines) > 1
            else "Tempo observado"
        )
        events = "interrupção" if stats.outages == 1 else "interrupções"
        self.result.setText(
            f"{result}    ·    {period}   {duration(stats.observed)}    ·    {stats.outages} {events}"
        )
        tone(self.result, "good" if ok else "warning" if stats.availability is not None else "secondary")
        for i, line in enumerate(self.snapshot.lines):
            value = line.stats.availability
            self.table.item(i, 3).setForeground(
                QColor(SUB if value is None else MINT if value >= self.goal.value() else AMBER)
            )

    def display(self, data):
        self.snapshot = data
        successes, checks = data.service_totals
        self.services.setText(
            f"Serviços   {percent(100 * successes / checks)}   ·   {successes}/{checks}"
            if checks
            else "Serviços   —"
        )
        self.services.setToolTip(
            "Proporção de verificações de serviço bem-sucedidas no filtro. Resultados inconclusivos ficam de fora."
        )
        tone(self.services, "secondary" if not checks else "good" if successes == checks else "warning")
        self.incidents.setText(
            f"Incidentes   {data.event_count}"
            + (f"   ·   {data.open_count} em aberto" if data.open_count else "")
        )
        if self.event_dialog:
            self.event_dialog.update_data(data)
        self.focus.blockSignals(True)
        if not self.pending:
            self.focus.clear()
            self.focus.addItem("Todos os equipamentos", None)
            for line in sorted(data.lines, key=lambda item: item.device.name.casefold()):
                self.focus.addItem(f"{line.device.name}   ·   {line.device.host}", line.device.key)
            self.focus.setCurrentIndex(max(0, self.focus.findData(data.selected)))
        self.focus.blockSignals(False)
        for chart in self.charts:
            chart.display(data)
        self.empty.setVisible(not data.lines)
        self.table.setVisible(bool(data.lines))
        self.table.setRowCount(len(data.lines))
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.clearSelection()
        for i, row in enumerate(data.lines):
            s = row.stats
            service = f"{row.service.protocol} {row.service.port}" if row.service else "—"
            detail = row.detail if row.service else "Só ICMP"
            if row.service and row.ms is not None and row.result:
                detail += f"  ·  {row.ms:.0f} ms"
            for j, text in enumerate(
                (
                    row.device.name,
                    str(s.outages),
                    duration(s.downtime),
                    percent(s.availability),
                    service,
                    detail,
                )
            ):
                item = QTableWidgetItem(text)
                if j:
                    item.setTextAlignment(Qt.AlignCenter)
                info = f"{row.device.name}   ·   {row.device.host}"
                if row.last:
                    info += datetime.fromtimestamp(row.last).strftime(
                        "\nÚltima coleta  %d/%m/%Y  %H:%M:%S"
                    )
                if row.service:
                    info += (
                        f"\n{service}   ·   {row.successes} de {row.checks} verificações bem-sucedidas"
                    )
                item.setToolTip(info)
                if j == 1 and s.outages:
                    item.setForeground(QColor(RED))
                if j == 5:
                    item.setForeground(
                        QColor(SUB if row.result is None else MINT if row.result else RED)
                    )
                self.table.setItem(i, j, item)
            if data.selected == row.device.key:
                self.table.selectRow(i)
        self.score()
        last = max(
            (r.last for r in data.lines if r.last and data.selected in (None, r.device.key)),
            default=None,
        )
        when = datetime.fromtimestamp(last).strftime("%d/%m   %H:%M:%S") if last else "Sem coleta"
        self.stamp.setText(
            ("Monitor ativo" if self.monitor.running else "Monitor parado") + "   ·   " + when
        )
        if self.monitor.status.property("tone") == "error" and not self.monitor.running:
            self.failed(self.monitor.status.text())
            return
        current = next((e for e in data.events if e.state == "open"), None)
        if current:
            self.status.setText(
                f"Em aberto   ·   {current.name}    /    {current.reason}    /    {duration(current.seconds)}"
            )
            tone(self.status, "warning" if current.kind == "slow" else "error")
        else:
            self.status.setText(
                "Selecione uma linha para filtrar gráficos, serviços e incidentes. A meta usa o tempo observado em ICMP."
            )
            tone(self.status, "secondary")
