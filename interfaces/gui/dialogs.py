"""Diálogos de decisão e preferências da interface."""
from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
                               QPlainTextEdit, QSpinBox, QVBoxLayout)

from core.interaction import Decision

from .widgets import details


def label(text):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(True)
    return widget


class Prompt(QDialog):
    def __init__(self, parent, kind, content, submit):
        super().__init__(parent)
        self.submit = submit
        self.answer = Decision.REFUSE if kind == "permission" else ""
        layout = QVBoxLayout(self)
        buttons = QDialogButtonBox()
        if kind == "permission":
            layout.addWidget(label("Confira os argumentos efetivos. A autorização vale para esta solicitação."))
            self.setWindowTitle("Autorizar ferramenta")
            prompt, description = content
            layout.addWidget(label(description))
            editor = QPlainTextEdit(details({"ferramenta": prompt.tool_id, "operação": prompt.operation,
                                            "risco": prompt.risk, "sessão": prompt.session_id or "temporária",
                                            "argumentos": prompt.arguments}))
            editor.setReadOnly(True)
            self.add(buttons, "Autorizar", lambda: Decision.APPROVE)
            self.add(buttons, "Recusar", lambda: Decision.REFUSE)
            self.add(buttons, "Cancelar turno", lambda: Decision.CANCEL)
        else:
            self.setWindowTitle("Revisar transcrição")
            result, edit_first = content
            layout.addWidget(label("Confira a transcrição antes de enviá-la."))
            for warning in result.warnings:
                layout.addWidget(label(warning))
            editor = QPlainTextEdit(result.text)
            send = self.add(buttons, "Enviar", editor.toPlainText)
            if not edit_first and result.state != "suspect":
                editor.setReadOnly(True)
                edit = buttons.addButton("Editar", QDialogButtonBox.ButtonRole.ActionRole)
                edit.setAutoDefault(False)

                def enable_edit():
                    editor.setReadOnly(False)
                    editor.setFocus()
                    edit.hide()

                edit.clicked.connect(enable_edit)
                send.setFocus()
            else:
                editor.setFocus()
            self.add(buttons, "Regravar", lambda: None)
            self.add(buttons, "Descartar", lambda: "")
        layout.addWidget(editor)
        layout.addWidget(buttons)
        self.resize(600, 360)
        self.finished.connect(lambda _: self.submit(self.answer))

    def add(self, buttons, title, value):
        button = buttons.addButton(title, QDialogButtonBox.ButtonRole.ActionRole)
        button.setAutoDefault(False)
        button.clicked.connect(lambda: self.commit(value()))
        return button

    def commit(self, answer):
        self.answer = answer
        self.accept()


class Settings(QDialog):
    def __init__(self, parent, title):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.form = QFormLayout(self)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

    def combo(self, title, choices, current):
        field = QComboBox()
        for name, value in choices:
            field.addItem(name, value)
        field.setCurrentIndex(max(0, field.findData(current)))
        self.form.addRow(title, field)
        return field

    def number(self, title, value, low, high):
        field = QSpinBox()
        field.setRange(low, high)
        field.setValue(value)
        self.form.addRow(title, field)
        return field

    def finish(self):
        self.form.addRow(self.buttons)


def voice_settings(parent, config, installed, inputs, error):
    form = Settings(parent, "Voz")
    form.form.addRow(label("As alterações de voz valem nesta execução. A confirmação de envio é sempre explícita."))
    if error or not inputs:
        form.form.addRow(label(error or "Nenhuma entrada de áudio detectada."))
    devices = [("Entrada padrão", "default"), *[(f"{i.name} · {i.backend}", i.id) for i in inputs]]
    if config.device not in [value for _, value in devices]:
        devices.append((f"Configurado · {config.device}", config.device))
    device = form.combo("Entrada", devices, config.device)
    model = form.combo("Modelo", [(name if ready else f"{name} · ausente", name)
                                for name, ready in installed.items()], config.model)
    for index in range(model.count()):
        if not installed[model.itemData(index)] and model.itemData(index) != config.model:
            model.model().item(index).setEnabled(False)
    language = form.combo("Idioma", [("Português", "pt"), ("Inglês", "en"), ("Automático", "auto"),
                                     ("Multilíngue", "multilingual")], config.language)
    threads = form.number("Threads de CPU", config.threads, 1, 64)
    review = QCheckBox("Abrir a transcrição em modo de edição")
    review.setChecked(config.review_transcription)
    form.form.addRow(review)
    form.finish()
    if form.exec():
        return {"device": device.currentData(), "model": model.currentData(), "language": language.currentData(),
                "threads": threads.value(), "review_transcription": review.isChecked()}
    return None


def appearance(parent, preferences):
    form = Settings(parent, "Aparência")
    theme = form.combo("Tema", [("Escuro", "dark"), ("Sistema", "system")], preferences.theme)
    size = form.number("Fonte (pt)", preferences.font_size, 8, 32)
    form.finish()
    if form.exec():
        return replace(preferences, theme=theme.currentData(), font_size=size.value())
    return None
