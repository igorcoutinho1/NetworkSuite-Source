"""Criação, conferência e restauração voluntária do perfil."""

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from constants import DATA_DIR
from utils.theme import label, tone
from workers.profile_backup import EXT, BackupError, create_backup, read_backup
from workers.profile_restore import backup_path, restore_profile


@dataclass
class RestoreRequest:
    path: Path
    password: str = field(repr=False)
    digest: bytes = field(repr=False)


class BackupTask(QThread):
    def __init__(self, action, *args):
        super().__init__()
        self.action = action
        self.args = args
        self.result = None
        self.error = ""

    def run(self):
        try:
            self.result = self.action(*self.args)
        except BackupError as exc:
            self.error = str(exc)
        except OSError:
            self.error = "Confira se a pasta está acessível e se há espaço livre em disco."
        except (sqlite3.Error, ValueError, TypeError, OverflowError, RecursionError):
            self.error = "Dados incompatíveis ou banco em uso. Confira a cópia e o perfil local."
        except Exception:
            self.error = (
                "Não foi possível concluir a operação. O backup precisa de um ambiente compatível."
            )
        finally:
            self.args = ()


def paragraph(text, role="secondary"):
    view = label(text, role)
    view.setWordWrap(True)
    return view


def describe(preview):
    counts = preview.counts
    date = preview.created.astimezone().strftime("%d/%m/%Y às %H:%M")
    return (
        f"{date}   ·   Versão {preview.version}\n"
        f"Verificações   {counts['checks']}      Medições de velocidade   {counts['speedtest_history']}\n"
        f"Equipamentos   {counts['devices']}      Serviços   {counts['services']}      "
        f"Sessões de estabilidade   {counts['sessions']}\n"
        f"Incidentes do painel NOC   {counts['incidents'] + counts['noc_events']}"
    )


class SafeDialog(QDialog):
    task = None

    def reject(self):
        if not self.task or not self.task.isRunning():
            super().reject()

    def closeEvent(self, event):
        if self.task and self.task.isRunning():
            event.ignore()
        else:
            super().closeEvent(event)


class BackupDialog(SafeDialog):
    def __init__(self, panel, path, saving):
        super().__init__(panel)
        self.panel = panel
        self.path = path
        self.saving = saving
        self.request = None
        self.preview = None
        self.setMinimumWidth(510)
        title = "Criar backup" if saving else "Verificar backup"
        self.setWindowTitle(title)
        body = QVBoxLayout(self)
        body.setContentsMargins(22, 18, 22, 18)
        body.setSpacing(10)
        body.addWidget(label(title, "section"))
        self.file = paragraph(path.name)
        self.file.setToolTip(str(path))
        body.addWidget(self.file)
        self.fields = QWidget()
        fields = QVBoxLayout(self.fields)
        fields.setContentsMargins(0, 0, 0, 0)
        self.password = QLineEdit()
        self.repeat = QLineEdit()
        for edit, title in ((self.password, "Senha do backup"), (self.repeat, "Confirme a senha")):
            edit.setEchoMode(QLineEdit.Password)
            edit.setAccessibleName(title)
            edit.setPlaceholderText(title)
            edit.setMaxLength(256)
            fields.addWidget(edit)
        self.repeat.setVisible(saving)
        fields.addWidget(
            paragraph(
                "Use ao menos 12 caracteres. Guarde a senha separadamente. A suíte não consegue recuperá-la."
                if saving
                else "A verificação abre a cópia para conferência e mantém o perfil atual."
            )
        )
        body.addWidget(self.fields)
        self.status = paragraph("")
        body.addWidget(self.status)
        self.summary = paragraph("")
        self.summary.hide()
        body.addWidget(self.summary)
        self.notice = paragraph("")
        self.notice.hide()
        body.addWidget(self.notice)
        actions = QHBoxLayout()
        self.cancel = QPushButton("Cancelar")
        self.cancel.clicked.connect(self.reject)
        self.submit = QPushButton("Criar e verificar" if saving else "Verificar")
        self.submit.setProperty("primary", True)
        self.submit.clicked.connect(self.run_action)
        self.submit.setDefault(True)
        actions.addStretch()
        actions.addWidget(self.cancel)
        actions.addWidget(self.submit)
        body.addLayout(actions)

    def run_action(self):
        if self.preview:
            if self.saving:
                self.accept()
                return
            answer = QMessageBox.question(
                self,
                "Substituir o perfil?",
                "A suíte vai encerrar as tarefas e substituir as configurações e os históricos deste usuário. "
                "Os dados não serão mesclados.\n\nAntes da troca, uma cópia do perfil atual será salva "
                "em backups com a senha do arquivo selecionado. Restaurar e fechar a suíte?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer == QMessageBox.Yes:
                self.request = RestoreRequest(self.path, self.password.text(), self.preview.digest)
                self.password.clear()
                self.accept()
            return
        password = self.password.text()
        if len(password) < 12 or not password.strip():
            self.status.setText("Digite uma senha de pelo menos 12 caracteres.")
            tone(self.status, "warning")
            return
        if self.saving and password != self.repeat.text():
            self.status.setText("As senhas não coincidem.")
            tone(self.status, "warning")
            return
        self.fields.setEnabled(False)
        self.submit.setEnabled(False)
        self.cancel.setEnabled(False)
        self.status.setText("Criando e conferindo a cópia…" if self.saving else "Verificando os dados…")
        tone(self.status, "secondary")
        self.task = (
            BackupTask(create_backup, DATA_DIR, self.path, password)
            if self.saving
            else BackupTask(read_backup, self.path, password)
        )
        self.panel.worker = self.task
        self.task.finished.connect(self.completed)
        self.task.start()

    def completed(self):
        self.panel.worker = None
        self.submit.setEnabled(True)
        self.cancel.setEnabled(True)
        if self.task.error:
            self.fields.setEnabled(True)
            self.status.setText(self.task.error)
            tone(self.status, "warning")
            self.password.selectAll()
            self.password.setFocus()
            return
        self.preview = self.task.result
        self.fields.hide()
        self.repeat.clear()
        self.status.setText("Backup verificado")
        self.summary.setText(describe(self.preview))
        self.summary.show()
        tone(self.status, "good")
        self.notice.show()
        if self.saving:
            self.password.clear()
            self.cancel.hide()
            self.submit.setText("Concluir")
            self.notice.setText(str(self.path))
            self.notice.setTextInteractionFlags(Qt.TextSelectableByMouse)
        else:
            ip = (
                ("visível" if self.preview.show_ip else "oculto")
                if self.preview.lookup_ip
                else "consulta desativada"
            )
            self.notice.setText(
                f"IP público ao reabrir · {ip}\n"
                "A restauração substitui os dados locais. A pasta de relatórios deste computador será mantida."
            )
            self.submit.setText("Restaurar e fechar…")
            self.submit.setDefault(False)
            self.cancel.setText("Fechar")
            self.cancel.setDefault(True)
            self.cancel.setFocus()
        self.adjustSize()


class BackupPanel(QWidget):
    restore_requested = Signal(object)

    def __init__(self):
        super().__init__()
        self.worker = None
        body = QVBoxLayout(self)
        body.setContentsMargins(20, 18, 20, 18)
        body.setSpacing(10)
        body.addWidget(label("Cópia do perfil", "section"))
        body.addWidget(
            paragraph(
                "Inclui configurações salvas, verificações, testes de velocidade, sessões de estabilidade, "
                "equipamentos e dados do painel NOC. Relatórios e logs ficam de fora."
            )
        )
        row = QHBoxLayout()
        create = QPushButton("Criar backup")
        create.setProperty("primary", True)
        create.clicked.connect(lambda: self.choose(True))
        restore = QPushButton("Verificar ou restaurar")
        restore.clicked.connect(lambda: self.choose(False))
        row.addWidget(create)
        row.addWidget(restore)
        row.addStretch()
        body.addLayout(row)
        body.addSpacing(10)
        body.addWidget(label("Armazenamento local", "section"))
        body.addWidget(
            paragraph(
                "A senha protege o arquivo de backup. O perfil em uso continua no formato original. "
                "As cópias ficam fora da limpeza do histórico."
            )
        )
        folder = paragraph(str(DATA_DIR / "backups"))
        folder.setTextInteractionFlags(Qt.TextSelectableByMouse)
        body.addWidget(folder)
        open_folder = QPushButton("Abrir pasta de backups")
        open_folder.clicked.connect(self.open_folder)
        body.addWidget(open_folder, 0, Qt.AlignLeft)
        self.status = paragraph("")
        body.addWidget(self.status)
        body.addStretch()

    def open_folder(self):
        try:
            folder = backup_path(DATA_DIR).parent
            if QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
                return
        except (OSError, BackupError):
            pass
        self.status.setText("Não foi possível abrir a pasta de backups.")

    def choose(self, saving):
        try:
            suggested = backup_path(DATA_DIR)
        except (OSError, BackupError):
            self.status.setText("A pasta de backups está indisponível.")
            return
        fmt = "Backup da suíte (*.ndsbak)"
        if saving:
            name, _ = QFileDialog.getSaveFileName(
                self,
                "Salvar uma nova cópia",
                str(suggested),
                fmt,
                options=QFileDialog.DontConfirmOverwrite,
            )
            if name and not name.lower().endswith(EXT):
                name += EXT
        else:
            name, _ = QFileDialog.getOpenFileName(self, "Abrir backup", str(suggested.parent), fmt)
        if not name:
            return
        dialog = BackupDialog(self, Path(name), saving)
        dialog.exec()
        request = dialog.request
        if saving and dialog.preview:
            self.status.setText("Cópia verificada   ·   " + dialog.path.name)
            tone(self.status, "good")
        dialog.password.clear()
        dialog.repeat.clear()
        dialog.deleteLater()
        if request:
            self.restore_requested.emit(request)


def finish_restore(request):
    dialog = SafeDialog()
    dialog.setWindowTitle("Restaurar perfil")
    body = QVBoxLayout(dialog)
    body.setContentsMargins(22, 20, 22, 20)
    body.addWidget(label("Restaurando o perfil", "section"))
    body.addWidget(paragraph("Conferindo a cópia e protegendo o perfil anterior…"))
    dialog.setMinimumWidth(420)
    task = BackupTask(restore_profile, DATA_DIR, request.path, request.password, request.digest)
    request.password = ""
    dialog.task = task
    task.finished.connect(dialog.accept)
    task.start()
    dialog.exec()
    task.wait()
    if task.error:
        QMessageBox.warning(
            None, "Restauração interrompida", task.error + "\nReabra a suíte para conferir o perfil."
        )
        return 1
    box = QMessageBox()
    box.setWindowTitle("Perfil restaurado")
    box.setTextFormat(Qt.PlainText)
    box.setText("Abra a suíte novamente para usar o perfil restaurado.")
    box.setInformativeText("Cópia do perfil anterior, protegida pela mesma senha\n" + str(task.result))
    box.exec()
    return 0
