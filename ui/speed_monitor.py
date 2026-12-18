from PySide6.QtWidgets import (
    QCheckBox,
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
from ui.speed_charts import StabilityGraph, shown
from utils.theme import label, tone
from workers.stability_worker import PRIMARY, SECONDARY, StabilityWorker


class MeasurementSettings(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Ajustes de medição")
        self.setMinimumWidth(450)
        config = ConfigManager()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(14)
        layout.addWidget(label("Teste de velocidade", "section"))
        self.transport = QCheckBox("Reutilizar conexões HTTPS quando possível")
        self.transport.setChecked(config.get("persistent_https"))
        layout.addWidget(self.transport)
        layout.addWidget(label("Desative para comparar com o modo compatível do app.", "meta"))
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
            )
        except OSError:
            QMessageBox.warning(self, "Ajustes", "Não foi possível gravar as preferências.")
            return
        self.accept()


class MonitorPanel(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(label("Estabilidade da conexão", "section"))
        self.state = label("Pausado")
        row.addWidget(self.state)
        row.addStretch()
        self.stats = label("", "meta")
        row.addWidget(self.stats)
        self.toggle = QPushButton("Monitorar")
        self.toggle.setToolTip(
            f"Ping para {PRIMARY}. Em caso de perda, confirmação TCP em {SECONDARY} na porta 443."
        )
        row.addWidget(self.toggle)
        layout.addLayout(row)
        self.graph = StabilityGraph()
        layout.addWidget(self.graph, 1)
        self.legend = label("", "meta")
        layout.addWidget(self.legend)
        self.describe()

    def describe(self):
        c = ConfigManager()
        self.legend.setText(
            f"Ping {PRIMARY}   ·   Lentidão a partir de {c.get('delay_ms')} ms ou jitter de {c.get('jitter_ms')} ms   ·   Queda após {c.get('outage_samples')} falhas nos dois destinos"
        )
        self.legend.setToolTip(
            f"Janela de 120 segundos. Amarelo indica lentidão ou perda isolada. Vermelho indica falha também em {SECONDARY}:443."
        )

    def start(self):
        c = ConfigManager()
        self.graph.clear()
        self.stats.clear()
        self.state.setText("Medindo…")
        tone(self.state, "secondary")
        self.toggle.setText("Parar monitor")
        worker = StabilityWorker(c.get("delay_ms"), c.get("jitter_ms"), c.get("outage_samples"))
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
