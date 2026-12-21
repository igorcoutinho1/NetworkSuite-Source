from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from config import ConfigManager
from reports.stability import percent
from ui.speed_charts import StabilityGraph, shown
from ui.stability_dialog import HistoryDialog
from utils.theme import label, tone
from workers.stability_worker import PRIMARY, SECONDARY, StabilityWorker


def method_selector(config, *, compact=False):
    menu = QComboBox()
    menu.setAccessibleName("Método do próximo teste de velocidade")
    menu.setToolTip(
        "O modo paralelo pode transferir até 2 GB por teste. A escolha vale para o próximo teste."
    )
    menu.addItem("Clássico" if compact else "Clássico · speedtest-cli", 0)
    for streams in (1, 4, 8):
        units = "conexão" if streams == 1 else "conexões"
        title = f"Paralelo · {streams}" if compact else f"HTTPS paralelo · {streams} {units}"
        menu.addItem(title, streams)
    menu.setCurrentIndex(menu.findData(config.get("speed_streams")))
    return menu


class MeasurementSettings(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Ajustes de medição")
        self.setMinimumWidth(520)
        config = ConfigManager()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(9)
        layout.addWidget(label("Método para o modo personalizado", "section"))
        self.method = method_selector(config)
        layout.addWidget(self.method)
        self.transport = QCheckBox("Reutilizar conexões HTTPS no modo clássico")
        self.transport.setChecked(config.get("persistent_https"))
        layout.addWidget(self.transport)
        self.method.currentIndexChanged.connect(lambda i: self.transport.setEnabled(i == 0))
        self.transport.setEnabled(not self.method.currentData())
        cost = label(
            "O modo paralelo pode transferir até 2 GB por teste. Use a mesma conexão e o mesmo servidor nas comparações."
        )
        cost.setWordWrap(True)
        layout.addWidget(cost)
        layout.addWidget(label("Limites do monitor", "section"))
        form = QFormLayout()
        form.setVerticalSpacing(8)
        self.fields = {}
        for name, key, low, high, suffix in (
            ("Tempo de resposta", "delay_ms", 5, 2000, " ms"),
            ("Jitter", "jitter_ms", 1, 500, " ms"),
            ("Falhas consecutivas", "outage_samples", 2, 10, ""),
        ):
            field = QSpinBox()
            field.setButtonSymbols(QSpinBox.PlusMinus)
            field.setRange(low, high)
            field.setSuffix(suffix)
            field.setValue(config.get(key))
            self.fields[key] = field
            form.addRow(name, field)
        layout.addLayout(form)
        self.keep = QCheckBox("Salvar o histórico de estabilidade neste computador")
        self.keep.setChecked(config.get("save_stability"))
        layout.addWidget(self.keep)
        help_text = label(
            f"O monitor envia ping para {PRIMARY}. Se faltar resposta, verifica uma conexão TCP com {SECONDARY} na porta 443. Falhas consecutivas nos dois destinos indicam uma possível queda. O bloqueio por firewall também pode causar esse resultado."
        )
        help_text.setWordWrap(True)
        layout.addWidget(help_text)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Salvar")
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def save(self):
        try:
            ConfigManager().update(
                **{key: field.value() for key, field in self.fields.items()},
                persistent_https=self.transport.isChecked(),
                speed_streams=self.method.currentData(),
                save_stability=self.keep.isChecked(),
            )
        except OSError:
            QMessageBox.warning(self, "Ajustes", "Não foi possível gravar as preferências.")
            return
        self.accept()


class MonitorPanel(QWidget):
    updated = Signal(object)

    def __init__(self):
        super().__init__()
        self.latest = None
        self.local_only = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(label("Estabilidade da conexão", "section"))
        self.state = label("Pausado")
        row.addWidget(self.state)
        self.stats = label("", "meta")
        self.stats.setWordWrap(True)
        self.stats.setAlignment(Qt.AlignVCenter | Qt.AlignRight)
        row.addWidget(self.stats, 1)
        self.history_button = QPushButton("Histórico")
        self.history_button.setToolTip("Consultar sessões e exportar relatórios de estabilidade")
        self.history_button.clicked.connect(self.open_history)
        row.addWidget(self.history_button)
        self.toggle = QPushButton("Monitorar")
        self.toggle.setToolTip(
            f"Ping para {PRIMARY}. Em caso de perda, confirmação TCP em {SECONDARY} na porta 443."
        )
        row.addWidget(self.toggle)
        layout.addLayout(row)
        self.graph = StabilityGraph()
        layout.addWidget(self.graph, 1)
        foot = QHBoxLayout()
        self.legend = label("", "meta")
        self.uptime = label("", "meta")
        self.uptime.setToolTip(
            "Fração do tempo observado sem queda provável. O cálculo exclui pausas e falhas sem confirmação."
        )
        foot.addWidget(self.legend)
        foot.addStretch()
        foot.addWidget(self.uptime)
        layout.addLayout(foot)
        self.describe()

    def open_history(self):
        dialog = HistoryDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def summary(self, session):
        self.latest = session
        self.uptime.setText("Disponibilidade   " + percent(session.availability))
        self.updated.emit(session)

    def failed(self):
        self.legend.setText("Falha ao salvar. Exporte a sessão em Histórico antes de iniciar outra.")
        tone(self.legend, "warning")

    def describe(self):
        c = ConfigManager()
        self.local_only = not c.get("save_stability")
        mode = "Só nesta sessão" if self.local_only else "Histórico local"
        self.legend.setText(
            f"Ping {PRIMARY}   ·   Limites {c.get('delay_ms')} ms e jitter {c.get('jitter_ms')} ms   ·   {c.get('outage_samples')} falhas duplas   ·   {mode}"
        )
        tone(self.legend, "secondary")
        self.legend.setToolTip(
            f"Janela de 120 segundos. Amarelo indica lentidão ou perda isolada. Vermelho indica falha também em {SECONDARY}:443."
        )

    def start(self):
        c = ConfigManager()
        self.graph.clear()
        self.stats.clear()
        self.latest = None
        self.uptime.clear()
        self.describe()
        self.state.setText("Medindo…")
        tone(self.state, "secondary")
        self.toggle.setText("Parar monitor")
        worker = StabilityWorker(
            c.get("delay_ms"), c.get("jitter_ms"), c.get("outage_samples"), save=not self.local_only
        )
        worker.summary.connect(self.summary)
        worker.storage_error.connect(self.failed)
        worker.sample.connect(self.accept_sample)
        return worker

    def accept_sample(self, sample):
        self.graph.push(sample)
        text, role = {
            "normal": ("Estável", "good"),
            "slow": ("Lentidão", "warning"),
            "recovered": ("Reconectado", "good"),
            "loss": ("Perda ICMP", "warning"),
            "checking": (f"Sem resposta ({sample.failures})", "warning"),
            "offline": ("Provável queda", "error"),
            "unavailable": ("Ping indisponível", "error"),
        }[sample.state]
        self.state.setText(text)
        tone(self.state, role)
        self.stats.setText(
            f"Ping {shown(sample.rtt)} ms   ·   Jitter {shown(sample.jitter)} ms   ·   Perda {shown(sample.loss)}%   ·   Quedas {sample.outages}"
        )
        self.stats.setToolTip(
            "O jitter usa as cinco últimas diferenças entre respostas consecutivas. A perda considera os últimos 120 segundos."
        )

    def finish(self):
        self.toggle.setEnabled(True)
        self.toggle.setText("Monitorar")
        if self.state.text() != "Ping indisponível":
            self.state.setText("Pausado")
            tone(self.state, "secondary")
