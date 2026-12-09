"""Diálogos de decisão e preferências da interface."""
from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QLabel,
                               QHBoxLayout, QLineEdit, QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout)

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
            prompt, description = content
            native = prompt.operation == "browser.native_network"
            layout.addWidget(label("O aceite temporário vale até fechar o navegador interno."
                                   if native else "Confira os argumentos efetivos. A autorização vale para esta solicitação."))
            self.setWindowTitle("Autorizar rede nativa" if native else "Autorizar ferramenta")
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
            result, edit_first, *re_record = content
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
            if not re_record or re_record[0]:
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


def voice_settings(parent, config, paths, inputs, error):
    from voice.models import inspect
    from voice.settings import MODELS
    from .voice_models import ModelManager

    form = Settings(parent, "Voz")
    form.form.addRow(label("A gravação começa por ação explícita. Confira a transcrição antes de enviar."))
    if error or not inputs:
        form.form.addRow(label(error or "Nenhuma entrada de áudio detectada."))
    devices = [("Entrada padrão", "default"), *[(f"{i.name} · {i.backend}", i.id) for i in inputs]]
    if config.device not in [value for _, value in devices]:
        devices.append((f"Configurado · {config.device}", config.device))
    device = form.combo("Entrada", devices, config.device)
    model = form.combo("Modelo", [], config.model)
    touched = False

    def refresh_models(selected):
        model.clear()
        for name in MODELS:
            entry = inspect(paths, name)
            model.addItem(f'{name} · {entry["estado"]}', name)
            model.model().item(model.count() - 1).setEnabled(entry["disponivel_localmente"] or name == config.model)
        index = model.findData(selected)
        model.setCurrentIndex(index if model.model().item(index).isEnabled() else model.findData(config.model))

    def manage_models():
        nonlocal touched
        manager = ModelManager(form, paths, config, model.currentData())
        manager.exec()
        touched |= manager.touched
        refresh_models(model.currentData())
        manager.deleteLater()

    refresh_models(config.model)
    manage = QPushButton("Gerenciar modelos Whisper…")
    manage.setAutoDefault(False)
    manage.clicked.connect(manage_models)
    form.form.addRow(manage)
    language = form.combo("Idioma", [("Português", "pt"), ("Inglês", "en"), ("Automático", "auto"),
                                     ("Multilíngue", "multilingual")], config.language)
    threads = form.number("Threads de CPU", config.threads, 1, 64)
    execution = form.combo("Execução", [("CPU", "cpu"), ("GPU CUDA", "cuda")], config.execution)
    compute = form.combo("Compute type", [(key, key) for key in ("int8", "int8_float16", "float16", "float32")], config.compute_type)
    bounds = {"start_timeout_s": ("Espera inicial (s)", 1, 30), "max_duration_s": ("Duração máxima (s)", 1, 60),
              "end_silence_ms": ("Silêncio final (ms)", 300, 3000), "pre_roll_ms": ("Pré-rolagem (ms)", 60, 1000),
              "threshold_dbfs": ("Limiar (dBFS)", -75, -10)}
    numbers = {key: form.number(title, getattr(config, key), low, high) for key, (title, low, high) in bounds.items()}
    persist = QCheckBox("Salvar para próximas execuções")
    form.form.addRow(persist)
    review = QCheckBox("Abrir a transcrição em modo de edição")
    review.setChecked(config.review_transcription)
    form.form.addRow(review)
    form.finish()
    if form.exec():
        return {"device": device.currentData(), "model": model.currentData(), "language": language.currentData(),
                "threads": threads.value(), "review_transcription": review.isChecked(), "execution": execution.currentData(),
                "compute_type": compute.currentData(), "persist": persist.isChecked(),
                **{key: field.value() for key, field in numbers.items()}}, touched
    return None, touched


def wake_settings(parent, config, persistent, report):
    form = Settings(parent, "Ativação por voz")
    form.form.addRow(label(f'Matuto {report["versao_oficial"]} · palavra oficial · processamento local em CPU'))
    form.form.addRow(label("Detector carregável em CPU." if report["disponivel"] else
                           "Confira os componentes na central de ativação e use Preparar ou reparar extratores."))
    model = QLineEdit(config.model)
    browse = QPushButton("Escolher…")

    def choose():
        path = QFileDialog.getExistingDirectory(form, "Selecionar diretório dos modelos ONNX")
        if path:
            model.setText(path)

    browse.clicked.connect(choose)
    row = QHBoxLayout()
    row.addWidget(model, 1)
    row.addWidget(browse)
    form.form.addRow("Detector (matuto ou pasta personalizada)", row)
    threshold = QDoubleSpinBox()
    threshold.setDecimals(3)
    threshold.setRange(0.001, 1.0)
    threshold.setSingleStep(0.005)
    threshold.setValue(config.threshold)
    form.form.addRow("Limiar (menor aumenta a sensibilidade)", threshold)
    bounds = {"consecutive": ("Confirmação em blocos de 80 ms", 1, 10),
              "start_timeout_s": ("Espera por fala (s)", 1, 30), "max_duration_s": ("Duração máxima (s)", 1, 60),
              "end_silence_ms": ("Silêncio final (ms)", 300, 3000)}
    numbers = {key: form.number(title, getattr(config, key), low, high) for key, (title, low, high) in bounds.items()}
    boxes = {}
    for key, title in (("enabled", "Habilitar Matuto no desktop"), ("activation_sound", "Sinal de ativação (após fechar o microfone)"),
                       ("capture_sound", "Sinal de fim da captura"), ("auto_submit", "Enviar automaticamente comandos válidos")):
        boxes[key] = QCheckBox(title)
        boxes[key].setChecked(getattr(config, key))
        form.form.addRow(boxes[key])
    persist = QCheckBox("Salvar para próximas execuções")
    persist.setChecked(persistent)
    form.form.addRow(persist)
    form.finish()
    if form.exec():
        return {"wake": {"model": model.text().strip(), "threshold": threshold.value(),
                         **{key: field.value() for key, field in numbers.items()},
                         **{key: field.isChecked() for key, field in boxes.items()}}, "persist": persist.isChecked()}
    return None


def appearance(parent, preferences):
    form = Settings(parent, "Aparência")
    theme = form.combo("Tema", [("Escuro", "dark"), ("Sistema", "system")], preferences.theme)
    size = form.number("Fonte (pt)", preferences.font_size, 8, 32)
    width = form.number("Largura da janela", preferences.width, 480, 16384)
    height = form.number("Altura da janela", preferences.height, 400, 16384)
    sidebar = form.number("Largura da barra lateral", preferences.sidebar, 120, 4096)
    form.finish()
    if form.exec():
        return replace(preferences, theme=theme.currentData(), font_size=size.value(), width=width.value(),
                       height=height.value(), sidebar=sidebar.value())
    return None
