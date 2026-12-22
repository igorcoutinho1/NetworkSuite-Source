from datetime import datetime
from pathlib import Path
from time import monotonic

import pyqtgraph as pg
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from config import ConfigManager
from reports import lan
from ui.devices_window import StorageTask
from ui.speed_charts import CYAN, PURPLE
from utils.theme import label, tone
from workers.lan_worker import (
    BINARY,
    CAPS,
    DURATIONS,
    FLOWS,
    MISSING,
    LanError,
    LanWorker,
    Plan,
)
from workers.native_tools import WINDOWS


def combo(values, format_item):
    control = QComboBox()
    for value in values:
        control.addItem(format_item(value), value)
    return control


class Setup(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Configurar iPerf3")
        self.setMinimumWidth(490)
        box = QVBoxLayout(self)
        box.setContentsMargins(22, 18, 22, 18)
        box.setSpacing(12)
        box.addWidget(label("Neste computador", "section"))
        self.selected = parent.binary
        default = (
            "Busca automática em Program Files\\iperf3"
            if WINDOWS
            else "Busca automática em /usr/bin e /usr/local/bin"
        )

        def note(text):
            content = label(text)
            content.setWordWrap(True)
            box.addWidget(content)
            return content

        note(
            "Use uma instalação local de confiança. No Windows, a compatibilidade varia conforme a distribuição do iPerf3."
            if WINDOWS
            else "Use o pacote iperf3 da sua distribuição ou selecione uma instalação local de confiança."
        )
        self.path = note(self.selected or default)
        self.path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        row = QHBoxLayout()
        choose = QPushButton("Selecionar " + BINARY)
        choose.clicked.connect(self.choose)
        auto = QPushButton("Usar padrão")

        def reset():
            self.selected = ""
            self.path.setText(default)

        auto.clicked.connect(reset)
        row.addWidget(choose)
        row.addWidget(auto)
        row.addStretch()
        box.addLayout(row)
        box.addWidget(label("No outro computador", "section"))
        note(
            "Em uma rede autorizada, use um servidor iPerf3 ativo. Para preparar um, execute o comando abaixo no terminal do outro computador e encerre com Ctrl+C após o teste."
        )
        self.command = f"iperf3 -s -p {parent.port.value()}"
        row = QHBoxLayout()
        code = label(self.command, "reading")
        code.setTextInteractionFlags(Qt.TextSelectableByMouse)
        row.addWidget(code, 1)
        copy = QPushButton("Copiar comando")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self.command))
        row.addWidget(copy)
        box.addLayout(row)
        note(
            "Informe o IPv4 privado desse computador na tela Rede local. A suíte não inicia o servidor nem modifica o firewall. A escolha do executável vale até fechar o aplicativo."
        )
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton("Cancelar")
        cancel.clicked.connect(self.reject)
        apply = QPushButton("Concluir")
        apply.setProperty("primary", True)
        apply.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(apply)
        box.addLayout(buttons)

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Selecionar iPerf3", "", f"iPerf3 ({BINARY})")
        if path:
            self.selected = path
            self.path.setText(path)


class LanWindow(QWidget):
    recorded = Signal()
    busy_changed = Signal(bool)

    def __init__(self):
        super().__init__()
        self.binary = ""
        self.result = None
        self.running = False
        self.internet_busy = lambda: False
        self.worker = LanWorker(self)
        self.worker.stage.connect(self.show_stage)
        self.worker.measured.connect(self.show_reading)
        self.worker.finished.connect(self.completed)
        self.storage = StorageTask(self)
        self.storage.finished.connect(self.saved)
        self.clock = QTimer(self)
        self.clock.setInterval(250)
        self.clock.timeout.connect(self.tick)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 16)
        root.setSpacing(10)
        heading = QHBoxLayout()
        heading.addWidget(label("Rede local", "title"), 1)
        self.setup_btn = QPushButton("Configurar iPerf3")
        self.setup_btn.clicked.connect(self.setup)
        heading.addWidget(self.setup_btn)
        self.export_btn = QPushButton("Exportar")
        self.export_btn.setEnabled(False)
        menu = QMenu(self)
        for ext in ("pdf", "csv", "txt"):
            menu.addAction(ext.upper(), lambda checked=False, fmt=ext: self.choose(fmt))
        self.export_btn.setMenu(menu)
        heading.addWidget(self.export_btn)
        root.addLayout(heading)
        inputs = QGridLayout()
        inputs.setHorizontalSpacing(10)
        inputs.setVerticalSpacing(5)
        self.host = QLineEdit()
        self.host.setPlaceholderText("Ex. 192.168.1.20")
        self.host.setMaxLength(253)
        self.host.setMinimumWidth(156)
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(5201)
        self.port.setMinimumWidth(92)
        self.duration = combo(DURATIONS, lambda v: f"{v} s")
        self.flows = combo(FLOWS, str)
        self.cap = combo(CAPS, lambda v: f"{v} Mbps" if v else "Sem limite")
        self.cap.setToolTip("Alvo total por sentido, dividido entre os fluxos TCP. Pode haver variação.")
        self.inputs = (self.host, self.port, self.duration, self.flows, self.cap)
        for i, (name, control) in enumerate(
            zip(
                ("IPv4 do servidor", "Porta TCP", "Por sentido", "Fluxos", "Taxa alvo"),
                self.inputs,
                strict=True,
            )
        ):
            control.setAccessibleName(name)
            inputs.addWidget(label(name), 0, i)
            inputs.addWidget(control, 1, i)
            inputs.setColumnStretch(i, (4, 2, 2, 2, 3)[i])
        self.btn_start = QPushButton("Iniciar teste")
        self.btn_start.setProperty("primary", True)
        self.btn_start.clicked.connect(self.toggle)
        inputs.addWidget(self.btn_start, 1, len(self.inputs))
        root.addLayout(inputs)
        self.estimate = label("")
        self.estimate.setWordWrap(True)
        self.host.textChanged.connect(self.review_inputs)
        self.port.valueChanged.connect(self.review_inputs)
        for picker in (self.duration, self.flows, self.cap):
            picker.currentIndexChanged.connect(self.review_inputs)
        self.duration.currentIndexChanged.connect(self.update_estimate)
        self.cap.currentIndexChanged.connect(self.update_estimate)
        self.update_estimate()
        root.addWidget(self.estimate)
        block = QFrame()
        block.setObjectName("panel")
        panel = QVBoxLayout(block)
        panel.setContentsMargins(18, 14, 18, 12)
        panel.setSpacing(10)
        row = QHBoxLayout()
        self.rates = []
        self.stats = []
        for name, role in (
            ("Envio   ·   Este PC → Servidor", "speed-up"),
            ("Recebimento   ·   Servidor → Este PC", "speed-down"),
        ):
            col = QVBoxLayout()
            title = label(name)
            tone(title, role)
            val = label("— Mbps", "metric")
            line = label("Aguardando medição")
            line.setWordWrap(True)
            col.addWidget(title)
            col.addWidget(val)
            col.addWidget(line)
            self.rates.append(val)
            self.stats.append(line)
            row.addLayout(col, 1)
        panel.addLayout(row)
        sep = QFrame()
        sep.setObjectName("divider")
        sep.setFixedHeight(1)
        panel.addWidget(sep)
        section = QHBoxLayout()
        section.addWidget(label("Vazão por segundo", "section"), 1)
        section.addWidget(label("Intervalos de cada etapa   ·   Mbps"))
        panel.addLayout(section)
        self.plot = pg.PlotWidget()
        self.plot.setAccessibleName("Vazão local de envio e recebimento")
        self.plot.setMouseEnabled(x=False, y=False)
        self.plot.setMenuEnabled(False)
        self.plot.hideButtons()
        self.plot.showGrid(x=False, y=True, alpha=0.16)
        self.plot.setMinimumHeight(98)
        self.plot.getAxis("bottom").setLabel("Tempo", units="s")
        self.plot.getAxis("bottom").enableAutoSIPrefix(False)
        self.curves = [
            self.plot.plot(
                pen=pg.mkPen(c, width=2), symbol="o", symbolSize=5, symbolPen=None, symbolBrush=c
            )
            for c in (PURPLE, CYAN)
        ]
        self.clear_chart()
        panel.addWidget(self.plot, 1)
        self.context = label(
            "O gráfico é atualizado ao concluir cada sentido. A média usa os dados do receptor."
        )
        self.context.setWordWrap(True)
        panel.addWidget(self.context)
        root.addWidget(block, 1)
        bottom = QHBoxLayout()
        self.status = label(
            "Use um servidor iPerf3 autorizado. Se precisar de ajuda, abra Configurar iPerf3."
        )
        self.status.setWordWrap(True)
        bottom.addWidget(self.status, 1)
        self.hidden = QCheckBox("Ocultar identificadores")
        self.hidden.setChecked(True)
        self.hidden.setToolTip(
            "Omitir IPs, porta e interface dos arquivos. O diário sempre omite esses dados."
        )
        bottom.addWidget(self.hidden)
        root.addLayout(bottom)

    def setup(self):
        dialog = Setup(self)
        if dialog.exec():
            self.binary = dialog.selected
            self.message(
                "Executável selecionado para esta sessão."
                if self.binary
                else "O teste usará o local padrão do iPerf3."
            )
        dialog.deleteLater()

    def update_estimate(self):
        cap = self.cap.currentData()
        seconds = 2 * self.duration.currentData()
        size = (cap or 1000) * seconds / 8
        volume = f"{size / 1000:.2f} GB" if size >= 1000 else f"{size:g} MB"
        self.estimate.setText(
            f"Duas etapas   ·   {seconds} s de tráfego   ·   Cerca de {volume.replace('.', ',')} a {cap or 1000} Mbps"
            + ("   ·   Sem limite de volume" if not cap else "   ·   Estimativa sem cabeçalhos")
        )

    def clear_chart(self):
        self.peak = 0
        for curve in self.curves:
            curve.clear()
        self.plot.setXRange(0, self.duration.currentData(), padding=0)
        self.plot.setYRange(0, 100, padding=0)

    def message(self, text, level="secondary"):
        self.status.setText(text)
        tone(self.status, level)

    def parameters(self):
        return (
            self.host.text().strip(),
            self.port.value(),
            self.duration.currentData(),
            self.flows.currentData(),
            self.cap.currentData(),
        )

    def matches_result(self):
        if self.result is None:
            return False
        p = self.result.plan
        return self.parameters() == (p.host, p.port, p.seconds, p.streams, p.cap)

    def review_inputs(self):
        if self.result is None:
            return
        matches = self.matches_result()
        self.export_btn.setEnabled(matches and not self.storage.isRunning())
        if matches:
            self.message("Teste concluído. Cada média corresponde à vazão medida no receptor.", "good")
        else:
            self.message(
                "Resultado anterior. Inicie outro teste ou restaure os parâmetros para exportar.",
                "warning",
            )

    def controls(self, enabled):
        for widget in (*self.inputs, self.setup_btn, self.hidden):
            widget.setEnabled(enabled)
        self.export_btn.setEnabled(enabled and self.matches_result())

    def toggle(self):
        if self.running:
            self.worker.stop()
            self.btn_start.setEnabled(False)
            self.message("Cancelando o teste…")
            return
        if self.internet_busy():
            self.message("Aguarde o fim do teste de velocidade da internet.", "warning")
            return
        try:
            plan = Plan(*self.parameters())
        except LanError as exc:
            self.message(str(exc), "error")
            self.host.setFocus()
            return
        self.running = True
        self.busy_changed.emit(True)
        self.result = None
        self.controls(False)
        self.btn_start.setText("Cancelar")
        self.clear_chart()
        for val, info in zip(self.rates, self.stats, strict=True):
            val.setText("— Mbps")
            info.setText("Aguardando medição")
        self.context.setText(f"Servidor   {plan.host}   ·   TCP {plan.port}")
        self.message("Verificando o iPerf3 e a interface local…")
        self.worker.begin(plan, self.binary)

    def show_stage(self, reverse, name):
        self.reverse = reverse
        self.stage_time = monotonic()
        self.context.setText(
            f"{name}   ·   {self.worker.plan.host}   ·   TCP {self.worker.plan.port}   ·   {self.worker.plan.streams} {'fluxo' if self.worker.plan.streams == 1 else 'fluxos'}"
        )
        self.clock.start()
        self.tick()

    def tick(self):
        if self.worker.cancel.is_set():
            return
        step = "2 de 2   ·   Recebendo" if self.reverse else "1 de 2   ·   Enviando"
        self.message(
            f"{step}   ·   {int(monotonic() - self.stage_time)} s desde o início da etapa", "info"
        )

    def show_reading(self, reverse, reading):
        self.clock.stop()
        i = int(reverse)
        self.rates[i].setText(lan.rate(reading))
        self.stats[i].setText(
            f"{lan.number(reading.size / 1e6)} MB em {lan.number(reading.seconds)} s   ·   Retransmissões   {lan.retries(reading)}"
        )
        if reading.samples:
            x, y = zip(*reading.samples, strict=True)
            self.peak = max(self.peak, *y)
            self.curves[i].setData(x, y)
            self.plot.setXRange(0, self.worker.plan.seconds + 0.15, padding=0)
            self.plot.setYRange(0, max(1, self.peak * 1.12), padding=0)

    def completed(self):
        self.clock.stop()
        self.running = False
        self.busy_changed.emit(False)
        self.btn_start.setText("Iniciar teste")
        self.btn_start.setEnabled(True)
        if self.worker.cancel.is_set() or not self.worker.result:
            prefix = "Etapa parcial sem registro. " if self.rates[0].text() != "— Mbps" else ""
            if self.worker.cancel.is_set():
                self.message(prefix + "Teste cancelado.")
            else:
                self.message(prefix + (self.worker.error or "Teste não concluído."), "error")
                if self.worker.error == MISSING:
                    self.setup_btn.setFocus()
        else:
            self.result = self.worker.result
            p = self.result.plan
            cap = f"{p.cap} Mbps" if p.cap else "sem limite"
            self.context.setText(
                f"{self.result.link.name}   ·   {p.host}   ·   TCP {p.port}   ·   {p.streams} {'fluxo' if p.streams == 1 else 'fluxos'}   ·   {p.seconds} s   ·   {cap}"
            )
            self.review_inputs()
            self.recorded.emit()
        self.controls(True)

    def choose(self, ext):
        if not self.matches_result():
            return
        folder = Path(ConfigManager().get("export_path"))
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Salvar teste de rede local",
            str(folder / datetime.now().strftime(f"Rede-local-%Y%m%d-%H%M%S.{ext}")),
            f"{ext.upper()} (*.{ext})",
        )
        if not path:
            return
        if Path(path).suffix.lower() != "." + ext:
            self.message("Confira a extensão escolhida no menu Exportar.", "error")
            return
        result = self.result
        hidden = self.hidden.isChecked()
        self.controls(False)
        self.btn_start.setEnabled(False)
        self.storage.operation = lambda: lan.export(path, result, hidden)
        self.storage.start()

    def saved(self):
        self.storage.operation = None
        self.controls(True)
        self.btn_start.setEnabled(True)
        self.message(self.storage.error or "Relatório salvo.", "error" if self.storage.error else "good")
