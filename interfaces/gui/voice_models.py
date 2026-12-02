"""Operações manuais de modelos de voz fora da thread gráfica."""
from threading import Event

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QMessageBox, QProgressBar, QPushButton, QVBoxLayout)

from voice.models import ModelCancelled, inspect, manage
from voice.settings import MODELS

from .dialogs import label


class ModelJob(QThread):
    progress = Signal(str, object, object)
    result = Signal(str)

    def __init__(self, parent, paths, config, operation, name):
        super().__init__(parent)
        self.paths, self.config, self.operation, self.name = paths, config, operation, name
        self.cancelled = Event()

    def checkpoint(self):
        if self.cancelled.is_set():
            raise ModelCancelled("Operação cancelada.")

    def run(self):
        try:
            manage(self.paths, self.config, self.operation, self.name, self.checkpoint, self.progress.emit)
        except ModelCancelled:
            self.result.emit("Operação cancelada.")
        except Exception as exc:
            self.result.emit("Operação cancelada." if self.cancelled.is_set() else f"Falha · {exc}")
        else:
            self.result.emit({"remove": "Modelo removido.", "verify": "Arquivos íntegros e modelo carregável."}
                             .get(self.operation, "Modelo instalado e verificado."))


class ModelManager(QDialog):
    def __init__(self, parent, paths, config, name):
        super().__init__(parent)
        self.paths, self.config = paths, config
        self.job = None
        self.touched = False
        self.setWindowTitle("Gerenciar modelos Whisper")
        self.resize(620, 260)
        layout = QVBoxLayout(self)
        self.models = QComboBox()
        self.models.setAccessibleName("Modelo Whisper")
        self.models.addItems(MODELS)
        self.models.setCurrentText(name)
        layout.addWidget(self.models)
        self.info, self.status = label(""), label("")
        layout.addWidget(self.info)
        layout.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.hide()
        layout.addWidget(self.progress)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.buttons = {}
        for operation, title in (("download", "Baixar"), ("verify", "Verificar"), ("repair", "Reparar"), ("remove", "Remover")):
            button = QPushButton(title)
            button.clicked.connect(lambda checked=False, op=operation: self.start(op))
            row.addWidget(button)
            self.buttons[operation] = button
        self.cancel = QPushButton("Cancelar operação")
        self.cancel.clicked.connect(self.stop)
        row.addWidget(self.cancel)
        self.close_button = QPushButton("Fechar")
        self.close_button.clicked.connect(self.reject)
        row.addWidget(self.close_button)
        self.models.currentTextChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        entry = inspect(self.paths, self.models.currentText())
        size = entry["tamanho_estimado_bytes"] / 1_000_000
        detail = f'{entry["estado"].capitalize()} · {size:,.0f} MB · MIT\n{entry["caminho"]}'
        if entry["destino"] != entry["caminho"]:
            detail += f'\nDestino persistente · {entry["destino"]}'
        if entry["cache_hub"]:
            detail += f'\nCache Hugging Face disponível · {entry["cache_hub"]}'
        self.info.setText(detail)
        idle = self.job is None
        for key, enabled in (("download", not entry["destino_ocupado"]), ("verify", entry["disponivel_localmente"]),
                             ("repair", entry["estado"] != "ausente"), ("remove", entry["removivel"])):
            self.buttons[key].setEnabled(idle and enabled)
        self.models.setEnabled(idle)
        self.close_button.setEnabled(idle)
        self.cancel.setEnabled(not idle)

    def start(self, operation):
        if self.job:
            return
        name = self.models.currentText()
        entry = inspect(self.paths, name)
        confirm = {"download": "Baixar", "repair": "Baixar novamente e substituir", "remove": "Remover"}.get(operation)
        if confirm:
            message = f'{confirm} {name}?\n{entry["destino"]}'
            if operation != "remove":
                message += f'\n{entry["origem"]} · MIT'
            if QMessageBox.question(self, "Modelo Whisper", message, defaultButton=QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
        self.job = ModelJob(self, self.paths, self.config, operation, name)
        self.job.progress.connect(self.update_progress)
        self.job.result.connect(self.status.setText)
        self.job.finished.connect(self.finished_job)
        self.touched = True
        self.refresh()
        self.update_progress("preparando operação", 0, 0)
        self.job.start()

    def update_progress(self, state, received, total):
        if self.job.cancelled.is_set():
            return
        self.progress.setVisible(True)
        self.progress.setRange(0, 100 if total else 0)
        if total:
            self.progress.setValue(received * 100 // total)
        self.status.setText(f"{state.capitalize()} · {received:,}/{total:,} bytes" if total else state.capitalize())

    def stop(self):
        if self.job:
            self.job.cancelled.set()
            self.status.setText("Cancelando · aguardando a etapa atual.")
            self.cancel.setEnabled(False)

    def reject(self):
        if self.job:
            self.stop()
        else:
            super().reject()

    def finished_job(self):
        self.job.deleteLater()
        self.job = None
        self.progress.hide()
        self.refresh()
