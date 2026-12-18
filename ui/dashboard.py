import time
from collections import deque

import psutil
import pyqtgraph as pg
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from utils.theme import BLUE, MINT, label, mono, tone


def number(value, digits=1):
    return f"{value:.{digits}f}".replace(".", ",")


def panel():
    frame = QFrame()
    frame.setObjectName("panel")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(20, 16, 20, 16)
    layout.setSpacing(8)
    return frame, layout


class Metric(QWidget):
    def __init__(self, title):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.lbl_title = label(title)
        layout.addWidget(self.lbl_title)
        self.lbl_value = mono(label("—", "metric"))
        self.lbl_value.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addWidget(self.lbl_value)

    def set_value(self, text):
        self.lbl_value.setText(text)
        self.lbl_value.setToolTip(text)


class Timeline(pg.PlotWidget):
    def __init__(self, traffic=False):
        super().__init__(background="#1B1F24")
        self.setMinimumSize(100, 72)
        self.setMouseEnabled(x=False, y=False)
        self.hideButtons()
        self.setMenuEnabled(False)
        self.setXRange(-60, 0, padding=0)
        self.setYRange(0, 1 if traffic else 100, padding=0)
        for side in ("bottom", "left"):
            axis = self.getAxis(side)
            axis.setPen(pg.mkPen("#343B43"))
            axis.setTextPen(pg.mkPen("#A8B1BB"))
            axis.setStyle(tickLength=0)
            axis.enableAutoSIPrefix(False)
        self.getAxis("bottom").setTicks(
            [[(i, "agora" if i == 0 else f"{i} s") for i in range(-60, 1, 15)]]
        )
        self.getAxis("left").setWidth(48 if traffic else 32)
        if not traffic:
            self.hideAxis("bottom")
            self.getAxis("left").setTicks([[(0, "0"), (50, "50"), (100, "100")]])
        self.showGrid(x=False, y=True, alpha=0.22)

    def series(self, color):
        fill = pg.mkColor(color)
        fill.setAlpha(22)
        return self.plot(pen=pg.mkPen(color, width=2), brush=fill, fillLevel=0)


class DashboardWindow(QWidget):
    def __init__(self):
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(16)
        head = QHBoxLayout()
        head.addWidget(label("Visão geral", "title"))
        head.addStretch()
        head.addWidget(label("Últimos 60 s   /   atualização a cada segundo", "meta"))
        root.addLayout(head)
        strip, body = panel()
        metrics = QHBoxLayout()
        metrics.setSpacing(16)
        self.card_cpu = Metric("Processador")
        self.card_ram = Metric("Memória")
        self.card_adapter = Metric("Interface ativa")
        self.card_disk = Metric("Disco do sistema")
        for index, metric in enumerate(
            (self.card_adapter, self.card_cpu, self.card_ram, self.card_disk)
        ):
            if index:
                line = QFrame()
                line.setObjectName("divider")
                line.setFixedWidth(1)
                metrics.addWidget(line)
                metrics.addSpacing(4)
            metrics.addWidget(metric, 3 if not index else 2)
        body.addLayout(metrics)
        root.addWidget(strip)
        charts = QHBoxLayout()
        charts.setSpacing(16)
        network, body = panel()
        row = QHBoxLayout()
        row.addWidget(label("Tráfego da interface", "section"))
        row.addStretch()
        row.addWidget(label("Mbps", "meta"))
        body.addLayout(row)
        row = QHBoxLayout()
        self.down = mono(label("—", "reading"))
        self.up = mono(label("—", "reading"))
        for text, widget, style in (("Recebido", self.down, "info"), ("Enviado", self.up, "upload")):
            title = label(text)
            tone(title, style)
            row.addWidget(title)
            row.addWidget(widget)
            row.addSpacing(16)
        row.addStretch()
        body.addLayout(row)
        self.graph = Timeline(True)
        self.rx = self.graph.series(BLUE)
        self.tx = self.graph.series(MINT)
        body.addWidget(self.graph, 1)
        self.note = label("Aguardando as primeiras amostras", "meta")
        body.addWidget(self.note)
        charts.addWidget(network, 2)
        system = QVBoxLayout()
        system.setSpacing(16)
        self.system = []
        for title, color in (("CPU", BLUE), ("Memória", "#B3C3D4")):
            group, body = panel()
            body.addWidget(label(title + " (%)", "section"))
            graph = Timeline()
            self.system.append((graph.series(color), deque(maxlen=64)))
            body.addWidget(graph, 1)
            system.addWidget(group, 1)
        charts.addLayout(system, 1)
        root.addLayout(charts, 1)
        self.rates = deque(maxlen=64)
        self.interface = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._update_system_stats)
        self.timer.start(1000)

    def on_traffic(self, data):
        ident = data["name"], data["ip"]
        if ident != self.interface:
            self.rates.clear()
            self.interface = ident
            self.card_adapter.set_value(ident[0] or "Indisponível")
        now = data["time"]
        if data["down"] is None or data["up"] is None:
            self.rates.clear()
            self.rx.clear()
            self.tx.clear()
            self.down.setText("—")
            self.up.setText("—")
            self.note.setText("Coletando amostras…" if ident[0] else "Sem interface IPv4 disponível")
            return
        self.rates.append((now, data["down"], data["up"]))
        self.down.setText(number(data["down"], 2))
        self.up.setText(number(data["up"], 2))
        points = [(t - now, rx, tx) for t, rx, tx in self.rates if now - t <= 60]
        x, y, z = zip(*points, strict=True)
        self.rx.setData(list(x), list(y))
        self.tx.setData(list(x), list(z))
        self.graph.setYRange(0, max(1, max(y) * 1.15, max(z) * 1.15), padding=0)
        self.note.setText(
            f"Pico recebido   {number(max(y), 2)} Mbps     /     Pico enviado   {number(max(z), 2)} Mbps"
        )

    def _update_system_stats(self):
        now = time.monotonic()
        for card, (curve, history), sample in zip(
            (self.card_cpu, self.card_ram),
            self.system,
            (psutil.cpu_percent(), psutil.virtual_memory().percent),
            strict=True,
        ):
            card.set_value(number(sample) + "%")
            history.append((now, sample))
            curve.setData([t - now for t, _ in history], [y for _, y in history])
        try:
            self.card_disk.set_value(number(psutil.disk_usage("/").percent) + "%")
        except OSError:
            self.card_disk.set_value("—")
