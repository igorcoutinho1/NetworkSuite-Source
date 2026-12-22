from datetime import datetime
from pathlib import Path

import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from config import ConfigManager
from reports import wifi
from ui.devices_window import StorageTask
from ui.speed_charts import CYAN, PURPLE, Gauge, shown
from utils.theme import label, tone
from workers.wifi_quality import REFERENCE, WifiQualityWorker, advice
from workers.wifi_worker import WifiWorker, rssi


class WifiWindow(QWidget):
    recorded = Signal()

    def __init__(self):
        super().__init__()
        self.fields = []
        self.result = None
        self.measuring = False
        self.worker = WifiWorker(self)
        self.worker.result_ready.connect(self.populate_data)
        self.worker.error.connect(self.show_error)
        self.worker.finished.connect(self._ready)
        self.monitor_worker = WifiQualityWorker(self)
        self.monitor_worker.progress.connect(self.show_sample)
        self.monitor_worker.error.connect(self.show_error)
        self.monitor_worker.finished.connect(self.completed)
        self.storage = StorageTask(self)
        self.storage.finished.connect(self.saved)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 14)
        root.setSpacing(9)
        top = QHBoxLayout()
        top.addWidget(label("Wi-Fi", "title"), 1)
        self.btn_refresh = QPushButton("Atualizar rádio")
        self.btn_refresh.setProperty("primary", False)
        self.btn_refresh.clicked.connect(self.run_diagnostic)
        self.export_btn = QPushButton("Exportar")
        self.export_btn.setEnabled(False)
        menu = QMenu(self)
        for ext in ("pdf", "csv", "txt"):
            menu.addAction(ext.upper(), lambda checked=False, fmt=ext: self.choose(fmt))
        self.export_btn.setMenu(menu)
        self.mode = QComboBox()
        self.mode.setAccessibleName("Duração do teste")
        self.mode.addItems(["60 segundos", "Contínuo"])
        self.start = QPushButton("Testar qualidade")
        self.start.setProperty("primary", True)
        self.start.clicked.connect(self.toggle)
        for w in (self.btn_refresh, self.export_btn, self.mode, self.start):
            top.addWidget(w)
        root.addLayout(top)
        self.status = label("O teste compara o roteador com a internet pela rota IPv4 do Wi-Fi.")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("preferences")
        root.addWidget(self.tabs, 1)
        quality = QWidget()
        self.tabs.addTab(quality, "Qualidade")
        body = QVBoxLayout(quality)
        body.setContentsMargins(0, 8, 0, 0)
        gauges = QFrame()
        gauges.setObjectName("panel")
        row = QHBoxLayout(gauges)
        row.setContentsMargins(8, 7, 8, 7)
        self.dials = []
        for key, title, unit in (
            ("wifi", "Sinal", "%"),
            ("gateway", "Roteador · média", "ms"),
            ("wifi_jitter", "Jitter local", "ms"),
            ("wifi_loss", "Perda local", "%"),
        ):
            gauge = Gauge(key, title, unit)
            self.dials.append(gauge)
            row.addWidget(gauge)
        self.dials[0].precision = 0
        body.addWidget(gauges, 5)
        graph = QFrame()
        graph.setObjectName("panel")
        layout = QVBoxLayout(graph)
        layout.setContentsMargins(14, 9, 14, 8)
        header = QHBoxLayout()
        header.addWidget(label("Tempo de resposta", "section"), 1)
        self.legend = []
        self.plot = pg.PlotWidget()
        self.plot.setMinimumHeight(85)
        self.plot.setMouseEnabled(x=False, y=False)
        self.plot.setMenuEnabled(False)
        self.plot.hideButtons()
        self.plot.showGrid(x=False, y=True, alpha=0.18)
        self.plot.getAxis("left").setLabel(units="ms")
        self.plot.getAxis("left").enableAutoSIPrefix(False)
        self.plot.getAxis("bottom").setLabel(units="s")
        self.curves = []
        self.misses = []
        for title, color in (("Roteador", CYAN), ("Internet", PURPLE)):
            item = label(title)
            item.setStyleSheet(f"color:{color};padding-left:10px;")
            self.legend.append(item)
            header.addWidget(item)
            self.curves.append(
                self.plot.plot(
                    pen=pg.mkPen(color, width=2),
                    connect="finite",
                    symbol="o",
                    symbolSize=4,
                    symbolBrush=color,
                    symbolPen=None,
                )
            )
            self.misses.append(
                self.plot.plot(pen=None, symbol="x", symbolSize=10, symbolPen=pg.mkPen(color, width=2))
            )
        layout.addLayout(header)
        layout.addWidget(self.plot, 1)
        self.detail = label("")
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)
        body.addWidget(graph, 4)
        adapter = QWidget()
        self.tabs.addTab(adapter, "Adaptador")
        box = QVBoxLayout(adapter)
        self.lbl_signal_text = label("—", "reading")
        box.addWidget(self.lbl_signal_text)
        self.radio = label("")
        box.addWidget(self.radio)
        self.grid_layout = QGridLayout()
        self.grid_layout.setAlignment(Qt.AlignTop)
        self.grid_layout.setSpacing(12)
        pane = QWidget()
        pane.setLayout(self.grid_layout)
        self.scroll(box, pane)
        events = QWidget()
        self.tabs.addTab(events, "Eventos")
        box = QVBoxLayout(events)
        box.addWidget(label("Mudanças de resposta · últimos 30 registros", "section"))
        self.timeline = label("")
        self.timeline.setWordWrap(True)
        self.timeline.setAlignment(Qt.AlignTop)
        self.scroll(box, self.timeline)
        bottom = QHBoxLayout()
        message = label(
            f"ICMP até o roteador e {REFERENCE}   ·   DNS do sistema   ·   TCP 443 se o ping externo falhar"
        )
        message.setWordWrap(True)
        message.setToolTip("O DNS consulta example.com. O teste não mede a velocidade do plano.")
        bottom.addWidget(message, 1)
        self.hide_ids = QCheckBox("Ocultar identificadores")
        self.hide_ids.setChecked(True)
        self.hide_ids.setToolTip(
            "Omitir SSID, interface, MAC e IP do relatório. O histórico sempre omite esses dados."
        )
        bottom.addWidget(self.hide_ids)
        root.addLayout(bottom)
        self.reset()

    @staticmethod
    def scroll(layout, widget):
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setWidget(widget)
        layout.addWidget(area, 1)

    def clear_fields(self):
        for pair in self.fields:
            for widget in pair:
                widget.clear()
                widget.hide()

    def reset(self):
        self.result = None
        self.export_btn.setEnabled(False)
        self.lbl_signal_text.setText("—")
        self.radio.setText("Use Atualizar rádio para consultar o adaptador.")
        self.timeline.setText("Aguardando medição.")
        self.detail.setText(
            "O gráfico mostra cada rodada. Um × indica ping sem resposta. Lacunas indicam falta de leitura."
        )
        self.clear_fields()
        for dial in self.dials:
            dial.set_value(None)
        for curve in self.curves + self.misses:
            curve.clear()
        for widget, title in zip(self.legend, ("Roteador", "Internet"), strict=True):
            widget.setText(title)
        self.plot.setXRange(0, 60, padding=0)
        self.plot.setYRange(0, 20, padding=0)
        tone(self.status, "secondary")

    def controls(self, enabled):
        self.btn_refresh.setEnabled(enabled)
        self.mode.setEnabled(enabled)
        self.start.setEnabled(enabled)
        self.export_btn.setEnabled(enabled and self.result is not None)

    def run_diagnostic(self):
        if self.worker.isRunning() or self.monitor_worker.isRunning():
            return
        self.reset()
        self.controls(False)
        self.tabs.setCurrentIndex(1)
        self.status.setText("Consultando o adaptador…")
        self.worker.start()

    def _ready(self):
        if self.lbl_signal_text.text() != "—":
            self.recorded.emit()
        self.controls(True)

    def toggle(self):
        if self.measuring:
            self.start.setEnabled(False)
            if self.monitor_worker.isRunning():
                self.monitor_worker.stop()
            return
        self.reset()
        self.controls(False)
        self.start.setEnabled(True)
        self.tabs.setCurrentIndex(0)
        self.measuring = True
        self.start.setText("Parar teste")
        self.status.setText("Confirmando a rota do Wi-Fi…")
        self.monitor_worker.begin(self.mode.currentIndex() == 1)

    def completed(self):
        self.measuring = False
        self.controls(True)
        self.start.setText("Testar qualidade")
        if self.result:
            state = "Interrompido" if self.monitor_worker.cancel.is_set() else "Concluído"
            level, summary = self.result.assessment()
            self.status.setText(f"{state}   ·   {self.result.rounds} rodadas   ·   " + summary)
            tone(self.status, level)
            self.recorded.emit()
        elif self.monitor_worker.cancel.is_set():
            self.status.setText("Teste interrompido antes da primeira leitura.")

    def show_error(self, msg):
        self.status.setText(msg)
        self.radio.setText(msg)
        tone(self.status, "error")

    def show_sample(self, result):
        self.result = result
        points = result.samples
        point = points[-1]
        if point.note:
            self.lbl_signal_text.setText("—")
            self.radio.setText(point.note)
            self.clear_fields()
        else:
            self.populate_data(result.radio)
        a, b = result.local, result.external
        self.dials[0].set_value(point.signal)
        for dial, value in zip(self.dials[1:], (a.mean, a.jitter, a.loss), strict=True):
            dial.set_value(value)
        clock = (
            f"{point.elapsed:.0f} s" if self.monitor_worker.continuous else f"{point.elapsed:.0f} / 60 s"
        )
        message = advice(point)
        if result.dns_failures and not point.note:
            message += f"   ·   Falhas de DNS na sessão · {result.dns_failures}"
        self.status.setText(f"{clock}    ·    " + message)
        tone(
            self.status,
            "good"
            if not (result.dns_failures or result.dns_unknown)
            and point.local[0] == point.external[0] == "ok"
            and point.local[1] <= 30
            and point.external[1] <= 100
            else "warning",
        )
        x = [p.elapsed for p in points]
        peak = 20
        for i, (key, name) in enumerate((("local", "Roteador"), ("external", "Internet"))):
            values = [getattr(p, key) for p in points]
            y = [v if v is not None else float("nan") for _, v in values]
            peak = max(peak, *y)
            self.curves[i].setData(x, y, connect="finite")
            misses = [t for t, (s, _) in zip(x, values, strict=True) if s == "miss"]
            self.misses[i].setData(misses, [0.0] * len(misses))
            self.legend[i].setText(
                f"{name}   {wifi.reading(values[-1])}" + (" ms" if values[-1][0] == "ok" else "")
            )
        self.plot.setXRange(max(0, x[0] - 1), max(60, x[-1] + 1), padding=0)
        self.plot.setYRange(-peak * 0.06, peak * 1.09, padding=0)
        self.detail.setText(
            f"Internet    {shown(b.mean)} ms em média    ·    Jitter {shown(b.jitter)} ms    ·    Perda {shown(b.loss)} %      /      Último DNS    {result.dns}"
        )
        self.detail.setToolTip(
            "Roteador   "
            + wifi.metrics(a)
            + "\nInternet   "
            + wifi.metrics(b)
            + "\n×   Ping sem resposta"
        )
        self.timeline.setText(
            f"{result.gaps} pausas de coleta   ·   {result.rounds} rodadas\n\n"
            + "\n\n".join(f"+{t:.0f} s     {note}" for t, note in reversed(result.events))
        )

    def choose(self, ext):
        folder = Path(ConfigManager().get("export_path"))
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Salvar teste do Wi-Fi",
            str(folder / datetime.now().strftime(f"Wi-Fi-%Y%m%d-%H%M%S.{ext}")),
            f"{ext.upper()} (*.{ext})",
        )
        if not path:
            return
        if Path(path).suffix.lower() != "." + ext:
            QMessageBox.warning(self, "Relatório", "Use a extensão escolhida no menu.")
            return
        result = self.result
        hidden = self.hide_ids.isChecked()
        self.controls(False)
        self.hide_ids.setEnabled(False)
        self.storage.operation = lambda: wifi.export(path, result, hidden)
        self.storage.start()

    def saved(self):
        self.storage.operation = None
        self.controls(True)
        self.hide_ids.setEnabled(True)
        self.status.setText(self.storage.error or "Relatório do Wi-Fi salvo.")
        tone(self.status, "error" if self.storage.error else "good")

    def populate_data(self, data):
        signal = data["signal_percent"]
        self.lbl_signal_text.setText(f"{signal}%")
        self.radio.setText(
            "RSSI    "
            + rssi(data)
            + "     ·     As taxas de recepção e transmissão são do enlace Wi-Fi."
        )
        if self.result is None:
            self.status.setText("Leitura do adaptador concluída.")
            self.dials[0].set_value(signal)
        self.clear_fields()
        target_keys = [
            "Nome",
            "Descrição",
            "Endereço físico",
            "Estado",
            "SSID",
            "Banda",
            "Frequência",
            "Largura do canal",
            "Canal",
            "Tipo de rádio",
            "Autenticação",
            "Taxa de recepção (Mbps)",
            "Taxa de transmissão (Mbps)",
            "IP Local da Máquina",
        ]

        aliases = {
            "name": "Nome",
            "description": "Descrição",
            "physical address": "Endereço físico",
            "state": "Estado",
            "channel": "Canal",
            "band": "Banda",
            "channel width": "Largura do canal",
            "frequency": "Frequência",
            "radio type": "Tipo de rádio",
            "authentication": "Autenticação",
            "receive rate (mbps)": "Taxa de recepção (Mbps)",
            "transmit rate (mbps)": "Taxa de transmissão (Mbps)",
        }
        index = 0
        for key, value in data.items():
            key = aliases.get(key.casefold(), key)
            if (
                any(k.lower() in key.lower() for k in target_keys)
                or "Rate" in key
                or "Authentication" in key
            ):
                if index == len(self.fields):
                    column, row = divmod(index, 16)
                    name = label("")
                    reading = label("", "value")
                    reading.setWordWrap(True)
                    self.grid_layout.addWidget(name, row, 2 * column)
                    self.grid_layout.addWidget(reading, row, 2 * column + 1)
                    self.fields.append((name, reading))
                name, reading = self.fields[index]
                name.setText(str(key))
                reading.setText(str(value))
                name.show()
                reading.show()
                index += 1
