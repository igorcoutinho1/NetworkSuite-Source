from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QCompleter,
    QHBoxLayout,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ui.dashboard import Metric, panel
from utils.theme import label, tone
from workers.speedtest_worker import SpeedtestWorker


class SpeedtestWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.worker = None
        self.cancelling = False
        self.previous = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(16)
        layout.addWidget(label("Teste de velocidade", "title"))
        row = QHBoxLayout()
        self.server = QComboBox()
        self.server.setAccessibleName("Servidor de teste")
        self.server.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.server.setMinimumContentsLength(16)
        self.server.addItem("Automático · menor latência entre servidores próximos", None)
        self.btn_servers = QPushButton("Buscar servidores")
        self.btn_servers.clicked.connect(lambda: self.start_test(True))
        row.addWidget(self.server, 1)
        row.addWidget(self.btn_servers)
        layout.addLayout(row)
        self.lbl_info = label("A localização estimada pelo IP pode diferir da sua cidade.")
        self.lbl_info.setWordWrap(True)
        layout.addWidget(self.lbl_info)
        group, body = panel()
        body.setSpacing(20)
        self.cards = {}
        for fields in (
            (("download", "Download"), ("upload", "Upload")),
            (("ping", "Ping ICMP"), ("jitter", "Jitter"), ("loss", "Perda ICMP")),
        ):
            strip = QHBoxLayout()
            for key, title in fields:
                card = Metric(title)
                if key in ("download", "upload"):
                    tone(card.lbl_title, "info" if key == "download" else "upload")
                else:
                    card.lbl_value.setObjectName("reading")
                self.cards[key] = card
                strip.addWidget(card, 1)
            body.addLayout(strip)
        layout.addWidget(group)
        self.details = label("", "meta")
        self.details.setWordWrap(True)
        self.details.hide()
        layout.addWidget(self.details)
        self.lbl_status = label("Pronto para medir")
        self.lbl_status.setWordWrap(True)
        layout.addWidget(self.lbl_status)
        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(6)
        self.progress_bar.setValue(0)
        layout.addWidget(self.progress_bar)
        controls = QHBoxLayout()
        self.btn_start = QPushButton("Iniciar teste")
        self.btn_stop = QPushButton("Cancelar")
        self.btn_stop.setEnabled(False)
        self.btn_start.clicked.connect(lambda: self.start_test(False))
        self.btn_stop.clicked.connect(self.stop_test)
        controls.addWidget(self.btn_start)
        controls.addWidget(self.btn_stop)
        controls.addStretch()
        layout.addLayout(controls)
        note = label(
            "O teste consome dados. Para comparar com o Speedtest.net, use a mesma conexão e o mesmo servidor, em momentos seguidos.",
            "meta",
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch()

    def start_test(self, discovery=False):
        if self.worker and self.worker.isRunning():
            return
        if not discovery and self.server.isEditable():
            index = self.server.findText(self.server.currentText())
            if index < 0:
                self.show_error("Selecione um servidor da lista ou escolha Automático.")
                return
            self.server.setCurrentIndex(index)
        self.cancelling = False
        for control in (self.btn_start, self.server, self.btn_servers):
            control.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.progress_bar.setValue(0)
        tone(self.lbl_status, "secondary")
        self.details.hide()
        for card in self.cards.values():
            card.set_value("—")
        self.lbl_info.setText("Consulta de servidores" if discovery else self.server.currentText())
        worker = SpeedtestWorker(None if discovery else self.server.currentData(), discovery)
        self.worker = worker
        worker.progress_msg.connect(self.update_status_msg)
        worker.progress_val.connect(self.progress_bar.setValue)
        worker.result.connect(self.populate_results)
        worker.servers_found.connect(self.load_servers)
        worker.error.connect(self.show_error)
        worker.finished.connect(self.on_test_finished)
        worker.start()

    def load_servers(self, servers):
        if self.cancelling:
            return
        self.server.setEditable(True)
        self.server.setInsertPolicy(QComboBox.NoInsert)
        self.server.clear()
        self.server.addItem("Automático · menor latência entre servidores próximos", None)
        for item in servers:
            self.server.addItem(
                f"{item.name} · {item.sponsor} · {item.distance:.0f} km · ID {item.server_id}", item
            )
        self.server.completer().setFilterMode(Qt.MatchContains)
        self.server.completer().setCompletionMode(QCompleter.PopupCompletion)
        self.server.setCurrentIndex(0)
        self.lbl_info.setText("Digite a cidade, o nome do servidor ou o ID e escolha uma opção.")
        self.lbl_status.setText(f"{len(servers)} servidores encontrados")
        self.progress_bar.setValue(0)

    def stop_test(self):
        if self.worker and self.worker.isRunning():
            self.cancelling = True
            self.btn_stop.setEnabled(False)
            self.lbl_status.setText("Cancelando…")
            self.worker.stop()

    def update_status_msg(self, text):
        if not self.cancelling:
            self.lbl_status.setText(text)

    def populate_results(self, data):
        if self.cancelling:
            return
        self.previous = data
        self.details.setText(data.get("details", ""))
        self.details.setVisible(bool(self.details.text()))
        for key, card in self.cards.items():
            card.set_value(data.get(key, "—"))
        self.lbl_info.setText(
            f"Provedor   {data['isp']}\nServidor   {data['server']} · {data['location']} · {data['distance']} · ID {data.get('server_id', '—')}"
        )
        saved = data.get("saved", True)
        tone(self.lbl_status, "good" if saved else "warning")
        self.lbl_status.setText(
            "Teste concluído" if saved else "Teste concluído. Histórico local indisponível."
        )

    def _restore_previous(self):
        if not self.previous:
            return
        self.populate_results(self.previous)
        self.lbl_info.setText("Último teste válido   ·   " + self.lbl_info.text())

    def show_error(self, msg):
        if not self.cancelling:
            self._restore_previous()
            self.lbl_status.setText(msg)
            self.progress_bar.setValue(0)
            tone(self.lbl_status, "error")

    def on_test_finished(self):
        if self.cancelling:
            self.cancelling = False
            self._restore_previous()
            tone(self.lbl_status, "secondary")
            self.lbl_status.setText("Teste cancelado")
            self.progress_bar.setValue(0)
        for control in (self.btn_start, self.server, self.btn_servers):
            control.setEnabled(True)
        self.btn_stop.setEnabled(False)
