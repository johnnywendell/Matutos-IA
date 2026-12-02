"""Janela Qt Widgets do Harness."""
from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QInputDialog, QLabel, QListWidget,
                               QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton, QSplitter,
                               QVBoxLayout, QWidget)

from core.privacy import scrub

from .dialogs import Prompt, appearance, voice_settings
from .widgets import Composer, Transcript

STATES = {"preparing": "Preparando solicitação", "processing": "Processando resposta",
          "executing_tool": "Executando ferramenta", "awaiting_permission": "Aguardando autorização",
          "loading_model": "Carregando modelo de voz", "model_ready": "Modelo de voz pronto",
          "opening_input": "Preparando microfone", "listening": "Escutando",
          "speech_detected": "Fala detectada", "ending_capture": "Encerrando captura",
          "input_released": "Microfone liberado", "capture_ended": "Captura encerrada",
          "transcribing": "Transcrevendo", "transcription_available": "Transcrição disponível",
          "awaiting_review": "Aguardando revisão", "completed": "Concluído", "idle": "Pronto",
          "failed": "Falha", "cancelled": "Cancelado"}

TOOLS = {"obter_informacoes_sistema": "Informações do sistema", "pesquisar_web": "Pesquisa na internet",
         "abrir_pasta": "Abertura de pasta", "ler_pdf": "Leitura de PDF", "ler_pagina": "Leitura de página"}


def tool_title(identity):
    return TOOLS.get(identity, identity.replace("_", " ").capitalize())


class MainWindow(QMainWindow):
    def __init__(self, controller, theme):
        super().__init__()
        self.controller, self.set_theme = controller, theme
        self.snapshot, self.preferences, self.prompt = {}, None, None
        self.pending_tool = None
        self.ready_to_close = False
        self.setWindowTitle("Assistente IA")
        self.setMinimumSize(480, 400)
        self.resize(1080, 730)
        self.splitter = QSplitter()
        self.setCentralWidget(self.splitter)
        sidebar, content = QWidget(), QWidget()
        self.splitter.addWidget(sidebar)
        self.splitter.addWidget(content)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setStretchFactor(1, 1)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 16, 10, 16)
        side.setSpacing(9)
        self.new = self.button("Nova conversa", lambda: self.submit("new"))
        side.addWidget(self.new)
        side.addWidget(QLabel("Conversas"))
        self.sessions = QListWidget()
        self.sessions.itemActivated.connect(self.resume)
        self.sessions.itemClicked.connect(self.resume)
        side.addWidget(self.sessions, 1)
        actions = QHBoxLayout()
        self.search = self.button("Pesquisar", self.find)
        self.rename = self.button("Renomear", self.rename_session)
        actions.addWidget(self.search)
        actions.addWidget(self.rename)
        side.addLayout(actions)
        self.settings = QPushButton("Configurações")
        self.settings_menu = QMenu(self.settings)
        self.settings_menu.addAction("Aparência", self.appearance)
        self.settings_menu.addAction("Voz", lambda: self.submit("voice_settings"))
        self.mode_action = self.settings_menu.addAction("Conversa temporária", self.change_mode)
        self.settings.setMenu(self.settings_menu)
        side.addWidget(self.settings)

        main = QVBoxLayout(content)
        main.setContentsMargins(10, 16, 16, 16)
        main.setSpacing(10)
        header = QHBoxLayout()
        self.model, self.agent = QComboBox(), QComboBox()
        for combo, title, operation in ((self.model, "Modelo", "model"), (self.agent, "Agente", "agent")):
            combo.setAccessibleName(title)
            combo.setToolTip(title)
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(10)
            combo.activated.connect(lambda index, c=combo, op=operation: self.submit(op, c.itemData(index)))
            header.addWidget(combo, 1)
        self.refresh = self.button("Consultar modelos", lambda: self.submit("refresh"))
        header.addWidget(self.refresh)
        main.addLayout(header)
        self.title = QLabel()
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        main.addWidget(self.title)
        self.chat = Transcript()
        self.chat.setAccessibleName("Histórico da conversa")
        main.addWidget(self.chat, 1)
        self.composer = Composer()
        self.composer.setAccessibleName("Mensagem")
        self.composer.setPlaceholderText("Escreva uma mensagem")
        self.composer.setToolTip("Enter envia. Shift+Enter insere uma linha.")
        self.composer.setMaximumHeight(112)
        self.composer.send.connect(self.send)
        main.addWidget(self.composer)
        controls = QHBoxLayout()
        self.microphone = self.button("Microfone", lambda: self.submit("voice"))
        self.microphone.setToolTip("Capturar e revisar uma mensagem de voz")
        self.cancel_button = self.button("Cancelar", self.cancel)
        self.send_button = self.button("Enviar", self.send)
        self.send_button.setObjectName("primary")
        controls.addWidget(self.microphone)
        controls.addStretch()
        controls.addWidget(self.cancel_button)
        controls.addWidget(self.send_button)
        main.addLayout(controls)
        self.provider = QLabel()
        self.provider.setTextFormat(Qt.TextFormat.PlainText)
        self.statusBar().addPermanentWidget(self.provider)
        controller.updated.connect(self.progress)
        controller.done.connect(self.finished)
        controller.stopped.connect(self.stopped)
        self.submit("init")

    def button(self, text, action):
        button = QPushButton(text)
        button.clicked.connect(action)
        return button

    def status(self, text):
        self.statusBar().showMessage(text)

    def enable_controls(self, busy):
        ready = bool(self.snapshot) and not busy
        for widget in (self.new, self.model, self.agent, self.sessions, self.settings, self.microphone,
                       self.send_button, self.refresh):
            widget.setEnabled(ready)
        persistent = ready and not self.snapshot["temporary"]
        self.rename.setEnabled(persistent)
        self.search.setEnabled(persistent)
        self.cancel_button.setVisible(busy)
        self.cancel_button.setEnabled(busy and self.controller.active[1] in ("send", "voice"))

    def submit(self, operation, value=None):
        if not self.controller.submit(operation, value):
            return False
        self.enable_controls(True)
        self.status("Preparando solicitação")
        return True

    def send(self):
        text = self.composer.toPlainText().strip()
        if text and self.snapshot and self.submit("send", text):
            self.chat.append_entry("Você", scrub(text))
            self.composer.clear()

    def cancel(self):
        self.controller.cancel()
        self.dismiss_prompt()
        self.cancel_button.setEnabled(False)
        self.status("Cancelando · aguardando liberação dos recursos")

    def dismiss_prompt(self):
        if self.prompt is not None:
            self.prompt.reject()

    def resume(self, item):
        identifier = item.data(Qt.ItemDataRole.UserRole)
        if identifier != (self.snapshot.get("active") or {}).get("id"):
            self.submit("resume", identifier)

    def rename_session(self):
        title, ok = QInputDialog.getText(self, "Renomear conversa", "Título")
        if ok:
            self.submit("rename", title.strip())

    def find(self):
        term, ok = QInputDialog.getText(self, "Pesquisar conversas", "Texto da mensagem")
        if ok and term.strip():
            self.submit("search", term.strip())

    def search_results(self, hits):
        available = {s["id"] for s in self.snapshot["sessions"] if s["state"] == "active"}
        entries = {f"{i}. {scrub(hit['title'])} · {scrub(hit['content'])}": hit["session_id"]
                   for i, hit in enumerate(hits, 1) if hit["session_id"] in available}
        if not entries:
            self.status("Nenhuma conversa ativa encontrada.")
            return
        choice, ok = QInputDialog.getItem(self, "Resultados", "Conversa e trecho", list(entries), editable=False)
        if ok:
            self.submit("resume", entries[choice])

    def change_mode(self):
        self.submit("persistent" if self.snapshot["temporary"] else "temporary")

    def geometry_preferences(self):
        return replace(self.preferences, width=self.width(), height=self.height(), sidebar=self.splitter.sizes()[0])

    def appearance(self):
        value = appearance(self, self.geometry_preferences())
        if value:
            self.submit("preferences", value)

    def apply_preferences(self, preferences):
        first = self.preferences is None
        self.preferences = preferences
        self.set_theme(preferences)
        if first:
            self.resize(preferences.width, preferences.height)
            self.splitter.setSizes([preferences.sidebar, max(300, preferences.width - preferences.sidebar)])

    def render(self, data):
        if "history" not in data:
            data["history"] = self.snapshot.get("history", [])
        else:
            self.chat.reset()
            for role, content in data["history"]:
                if role == "tool":
                    self.show_tool(content)
                else:
                    self.chat.append_entry("Você" if role == "user" else "Assistente", content, markdown=role == "assistant")
            self.chat.verticalScrollBar().setValue(self.chat.verticalScrollBar().maximum())
        self.snapshot = data
        self.model.clear()
        for key, identity, installed in data["models"]:
            text = key if key != identity else identity
            availability = " · indisponível" if installed is False else ""
            self.model.addItem(text + availability, key)
            self.model.setItemData(self.model.count() - 1, identity + availability, Qt.ItemDataRole.ToolTipRole)
        self.model.setCurrentIndex(self.model.findData(data["model"]))
        self.agent.clear()
        for identity, name in data["agents"]:
            self.agent.addItem(name, identity)
        self.agent.setCurrentIndex(self.agent.findData(data["agent"]))
        self.sessions.clear()
        active = data["active"]
        for row in data["sessions"]:
            if row["state"] == "active":
                item = QListWidgetItem(scrub(row["title"]))
                item.setData(Qt.ItemDataRole.UserRole, row["id"])
                self.sessions.addItem(item)
                if active and row["id"] == active["id"]:
                    self.sessions.setCurrentItem(item)
        self.title.setText(scrub(active["title"]) if active else "Conversa temporária · histórico em memória")
        self.title.setToolTip(active["id"] if active else "")
        self.mode_action.setText("Voltar às conversas salvas" if data["temporary"] else "Conversa temporária")
        self.provider.setText(f"Harness · {data['provider']}")

    def progress(self, kind, payload):
        if kind == "event":
            event = payload
            if event.state in STATES and not self.controller.active[3].is_set():
                self.status(STATES[event.state])
            if event.kind == "permission_resolved":
                if self.pending_tool is not None:
                    self.pending_tool["decision"] = event.data["decision"]
                self.dismiss_prompt()
            elif event.kind == "tool_requested":
                self.pending_tool = {"tool_id": event.data["tool_id"],
                                     "proposed_arguments": event.data["arguments"]}
                self.status(tool_title(event.data["tool_id"]) + " · solicitação")
            elif event.kind == "tool_started":
                self.pending_tool = {**(self.pending_tool or {}), **event.data, "started": True}
                self.status(tool_title(event.data["tool_id"]) + " · em execução")
            elif event.kind == "tool_finished":
                self.show_tool(event.data)
        elif kind in ("permission", "review"):
            key = self.controller.active[0]
            prompt_id, content = payload
            if kind == "permission" and self.pending_tool is not None:
                self.pending_tool["reviewed_arguments"] = scrub(content[0].arguments)
                self.pending_tool["operation"] = content[0].operation
            dialog = Prompt(self, kind, content, lambda answer: self.controller.resolve(key, prompt_id, answer))
            dialog.finished.connect(lambda _: self.clear_prompt(dialog))
            self.prompt = dialog
            dialog.open()
        elif kind == "user":
            self.chat.append_entry("Você · voz", payload)
        elif kind == "preferences":
            self.apply_preferences(payload)
        elif kind == "notice":
            self.status(payload)

    def clear_prompt(self, dialog):
        if self.prompt is dialog:
            self.prompt = None
        dialog.deleteLater()

    def show_tool(self, event):
        identity = event["tool_id"]
        started = self.pending_tool if self.pending_tool and self.pending_tool["tool_id"] == identity else {}
        self.pending_tool = None
        result = event["result"]
        state = result.get("estado")
        if not isinstance(state, str) or not state:
            state = "falha" if event["ok"] is False else "resultado recebido"
        state = {"denied": "autorização recusada", "interrupted": "chamada não iniciada",
                 "unknown": "efeito desconhecido"}.get(state, state.replace("_", " "))
        self.chat.append_entry(f"{tool_title(identity)} · {state}", card={**started, **event})

    def finished(self, kind, value):
        self.dismiss_prompt()
        self.enable_controls(False)
        if kind == "response":
            if value is None:
                self.status("Nenhuma mensagem de voz enviada.")
                return
            if self.pending_tool:
                state = "resultado sem confirmação" if self.pending_tool.get("started") else "execução não confirmada"
                self.chat.append_entry(f"Ferramenta · {state}", card=self.pending_tool)
                self.pending_tool = None
            if value.text:
                self.chat.append_entry("Assistente", scrub(value.text), markdown=True)
            if value.error:
                self.chat.append_entry("Falha", scrub(value.error["message"]))
            self.status(STATES.get(value.state, value.state))
            if value.cancellation == "external_effect_unknown":
                self.status("Cancelado · efeito externo desconhecido")
        elif kind == "snapshot":
            self.render(value)
            self.enable_controls(False)
            self.status("Pronto")
        elif kind == "voice_settings":
            changes = voice_settings(self, *value)
            if changes:
                self.submit("save_voice", changes)
        elif kind == "preferences":
            self.apply_preferences(value)
            self.status("Preferências salvas")
        elif kind == "search":
            self.search_results(value)
        elif kind == "error":
            self.status(value)
            if self.snapshot:
                self.render(self.snapshot)
            self.chat.append_entry("Falha", value)
        elif kind == "notice":
            self.status(value)
        elif kind == "cancelled":
            self.status("Cancelado")

    def stopped(self):
        self.ready_to_close = True
        self.close()

    def closeEvent(self, event):
        if self.ready_to_close:
            event.accept()
            return
        event.ignore()
        if self.controller.closing:
            return
        if self.controller.active and self.prompt is None:
            answer = QMessageBox.question(self, "Encerrar", "Cancelar a operação e fechar após a liberação dos recursos?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.controller.shutdown(self.geometry_preferences() if self.preferences else None)
        self.dismiss_prompt()
        self.setEnabled(False)
        self.status("Encerrando · aguardando liberação dos recursos")
