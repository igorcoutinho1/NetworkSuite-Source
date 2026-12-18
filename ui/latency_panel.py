from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QProgressBar, QWidget

from utils.theme import label, mono, tone
from workers.speedtest_engine.latency import LOAD_ALERT_MS, MIN_SAMPLES
from workers.speedtest_worker import metric


class LatencyPanel(QWidget):
    """Os três comprimentos compartilham a mesma escala dentro de cada teste."""

    def __init__(self):
        super().__init__()
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        grid.setColumnStretch(1, 1)
        title = label("Latência ICMP", "section")
        title.setToolTip(
            f"Mediana de pelo menos {MIN_SAMPLES} respostas em cada etapa. A variação é relativa ao repouso."
        )
        grid.addWidget(title, 0, 0, 1, 2)
        for col, header in enumerate(("Mediana", "Variação", "Respostas"), 2):
            grid.addWidget(label(header, "meta"), 0, col, Qt.AlignRight)
        self.rows = []
        for row, (text, key) in enumerate(
            (("Em repouso", "idle"), ("Download", "download"), ("Upload", "upload")), 1
        ):
            bar = QProgressBar()
            bar.setObjectName(key)
            bar.setAccessibleName("Latência em " + text.lower())
            bar.setRange(0, 1000)
            bar.setTextVisible(False)
            bar.setMinimumWidth(50)
            bar.setFixedHeight(8)
            bar.setValue(0)
            grid.addWidget(label(text), row, 0)
            grid.addWidget(bar, row, 1)
            fields = [mono(label("—", "value")) for _ in range(3)]
            for col, field in enumerate(fields, 2):
                grid.addWidget(field, row, col, Qt.AlignRight)
            self.rows.append((bar, *fields))

    def show_report(self, report=None):
        phases = (report.idle, report.download, report.upload) if report else (None,) * 3
        maximum = max([1] + [p.ms for p in phases if p and p.ms is not None])
        for i, (phase, (bar, ms, delta, n)) in enumerate(zip(phases, self.rows, strict=True)):
            value = phase.ms if phase else None
            ms.setText(metric(value))
            n.setText(str(phase.count) if phase else "—")
            bar.setValue(round(1000 * (value or 0) / maximum))
            bar.setAccessibleDescription(ms.text())
            change = phase.change(report.idle) if i and phase else None
            delta.setText("—" if change is None else f"{change:+.1f} ms".replace(".", ","))
            tone(delta, "warning" if change is not None and change >= LOAD_ALERT_MS else "secondary")
