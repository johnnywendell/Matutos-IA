"""Janela Qt Widgets do Harness."""
from dataclasses import asdict, replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QInputDialog, QLabel, QListWidget,
                               QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton, QSplitter, QStackedWidget,
                               QVBoxLayout, QWidget)

from core.privacy import scrub

from .administration import PAGES, tool_title
from .management import Management
from .dialogs import Prompt, appearance, voice_settings, wake_settings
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


WAKE_STATES = {"disabled": "Matuto desabilitado", "pausing": "Liberando microfone", "paused": "Matuto em pausa", "arming": "Preparando escuta",
               "loading": "Carregando Matuto", "waiting": "Aguardando Matuto", "busy": "Escuta de ativação suspensa",
               "failed": "Matuto indisponível"}


class MainWindow(QMainWindow):
    def __init__(self, controller, theme):
        super().__init__()
        self.controller, self.set_theme = controller, theme
        self.snapshot, self.preferences, self.prompt = {}, None, None
        self.pending_tool = None
        self.ready_to_close = False
        self.navigation_index = 0
        self.after_apply = None
        self.setWindowTitle("Assistente IA")
        self.setMinimumSize(480, 400)
        self.resize(1080, 730)
        self.splitter = QSplitter()
        self.setCentralWidget(self.splitter)
        sidebar, content = QWidget(), QWidget()
        self.splitter.addWidget(sidebar)
        self.pages = QStackedWidget()
        self.splitter.addWidget(self.pages)
        self.pages.addWidget(content)
        self.management = Management(self.submit, self.appearance)
        self.pages.addWidget(self.management)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setStretchFactor(1, 1)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 16, 10, 16)
        side.setSpacing(9)
        self.new = self.button("Nova conversa", self.new_session)
        side.addWidget(self.new)
        self.navigation = QComboBox()
        self.navigation.addItem("Conversas", None)
        for page, title in PAGES.items():
            self.navigation.addItem(title, page)
        self.navigation.activated.connect(self.navigate)
        self.navigation.setAccessibleName("Abrir página administrativa")
        side.addWidget(self.navigation)
        self.admin_navigation = QListWidget()
        self.admin_navigation.setAccessibleName("Páginas administrativas")
        for index in range(self.navigation.count()):
            self.admin_navigation.addItem(self.navigation.itemText(index))
        self.admin_navigation.currentRowChanged.connect(self.navigate)
        self.admin_navigation.hide()
        side.addWidget(self.admin_navigation, 1)
        self.sessions = QListWidget()
        self.sessions.itemActivated.connect(self.resume)
        self.sessions.itemClicked.connect(self.resume)
        self.sessions.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.sessions.customContextMenuRequested.connect(self.session_menu)
        side.addWidget(self.sessions, 1)
        actions = QHBoxLayout()
        self.search = self.button("Pesquisar", self.find)
        self.rename = self.button("Renomear", self.rename_session)
        actions.addWidget(self.search)
        actions.addWidget(self.rename)
        side.addLayout(actions)
        self.settings = QPushButton("Configurações")
        self.settings_menu = QMenu(self.settings)
        self.mode_action = self.settings_menu.addAction("Conversa temporária", self.change_mode)
        self.settings.setMenu(self.settings_menu)
        side.addWidget(self.settings)
        self.admin_cancel = self.button("Cancelar operação", self.cancel)
        side.addWidget(self.admin_cancel)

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
        self.refresh = self.button("Consultar modelos", self.refresh_models)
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
        self.composer.setFixedHeight(46)
        self.composer.textChanged.connect(lambda: self.composer.setFixedHeight(
            min(112, 46 + self.composer.fontMetrics().lineSpacing() * (self.composer.blockCount() - 1))))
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
        self.wake_toggle = self.button("Pausar Matuto", controller.toggle_wake)
        self.wake_toggle.hide()
        self.wake_indicator = QLabel()
        self.wake_indicator.setTextFormat(Qt.TextFormat.PlainText)
        self.wake_indicator.hide()
        self.statusBar().addPermanentWidget(self.wake_indicator)
        self.statusBar().addPermanentWidget(self.wake_toggle)
        self.provider = QLabel()
        self.provider.setTextFormat(Qt.TextFormat.PlainText)
        self.statusBar().addPermanentWidget(self.provider)
        controller.updated.connect(self.progress)
        controller.done.connect(self.finished)
        controller.stopped.connect(self.stopped)
        self.submit("init")

    def may_leave(self, destination):
        if self.pages.currentIndex() != 1 or self.management.page not in self.management.pending:
            return True
        if self.controller.active:
            return False
        box = QMessageBox(QMessageBox.Icon.Question, "Alterações pendentes", "O que deseja fazer antes de sair?",
                          QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard |
                          QMessageBox.StandardButton.Cancel, self)
        for option, title in ((QMessageBox.StandardButton.Save, "Salvar"),
                              (QMessageBox.StandardButton.Discard, "Descartar"),
                              (QMessageBox.StandardButton.Cancel, "Permanecer")):
            box.button(option).setText(title)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        choice = box.exec()
        if choice == QMessageBox.StandardButton.Save and self.management.apply_pending(confirm=False):
            self.after_apply = destination
        if choice == QMessageBox.StandardButton.Discard:
            self.management.discard_pending()
            return True
        return False

    def navigate(self, index):
        if index < 0:
            return
        if index != self.navigation_index and not self.may_leave(index):
            self.select_navigation(self.navigation_index)
            return
        self.navigation_index = index
        self.select_navigation(index)
        page = self.navigation.itemData(index)
        self.pages.setCurrentIndex(0 if page is None else 1)
        self.navigation.setVisible(page is None)
        self.admin_navigation.setVisible(page is not None)
        for widget in (self.sessions, self.new, self.search, self.rename, self.settings):
            widget.setVisible(page is None)
        self.admin_cancel.setVisible(bool(self.controller.active) and page is not None)
        if page:
            self.management.navigate(page)

    def select_navigation(self, index):
        self.navigation.setCurrentIndex(index)
        self.admin_navigation.blockSignals(True)
        self.admin_navigation.setCurrentRow(index)
        self.admin_navigation.blockSignals(False)

    def new_session(self):
        if self.submit("new"):
            self.navigation.setCurrentIndex(0)
            self.navigate(0)

    def session_menu(self, position):
        item = self.sessions.itemAt(position)
        if item is None or self.controller.active:
            return
        identity = item.data(Qt.ItemDataRole.UserRole)
        row = next(row for row in self.snapshot["sessions"] if row["id"] == identity)
        menu = QMenu(self)
        if row["state"] == "active":
            menu.addAction("Arquivar", lambda: self.submit("archive_session", identity))
        else:
            menu.addAction("Desarquivar", lambda: self.submit("unarchive_session", identity))
        menu.addAction("Excluir…", lambda: self.submit("delete_session", identity))
        menu.exec(self.sessions.mapToGlobal(position))

    def button(self, text, action):
        button = QPushButton(text)
        button.clicked.connect(action)
        return button

    def status(self, text):
        self.statusBar().showMessage(text)

    def enable_controls(self, busy):
        ready = bool(self.snapshot) and not busy
        self.navigation.setEnabled(bool(self.snapshot))
        self.admin_navigation.setEnabled(bool(self.snapshot))
        self.management.set_busy(busy)
        for widget in (self.new, self.model, self.agent, self.sessions, self.settings, self.microphone,
                       self.send_button, self.refresh):
            widget.setEnabled(ready)
        can_send = ready and self.snapshot.get("can_send", True)
        self.send_button.setEnabled(can_send)
        self.microphone.setEnabled(can_send)
        self.new.setEnabled(can_send)
        persistent = ready and not self.snapshot["temporary"]
        self.rename.setEnabled(persistent and bool(self.snapshot["active"]))
        self.search.setEnabled(persistent)
        cancellable = busy and self.controller.active[1] in ("send", "voice", "wake", "voice_test", "wake_prepare",
                                                             "memory_action", "delete_session", "admin_view")
        self.wake_toggle.setEnabled(not busy and self.controller.wake["state"] != "pausing")
        self.cancel_button.setVisible(busy)
        self.cancel_button.setEnabled(cancellable)
        self.admin_cancel.setVisible(busy and self.pages.currentIndex() == 1)
        self.admin_cancel.setEnabled(cancellable)

    def submit(self, operation, value=None):
        if not self.controller.submit(operation, value):
            return False
        self.enable_controls(True)
        self.status("Preparando solicitação")
        return True

    def send(self):
        text = self.composer.toPlainText().strip()
        if text and self.snapshot.get("can_send", False) and self.submit("send", text):
            self.chat.append_entry("Você", scrub(text))
            self.composer.clear()

    def cancel(self):
        self.controller.cancel()
        self.dismiss_prompt()
        self.cancel_button.setEnabled(False)
        self.admin_cancel.setEnabled(False)
        self.status("Cancelando · aguardando liberação dos recursos")

    def dismiss_prompt(self):
        if self.prompt is not None:
            self.prompt.reject()

    def resume(self, item):
        identifier = item.data(Qt.ItemDataRole.UserRole)
        if any(row["id"] == identifier and row["state"] == "archived" for row in self.snapshot["sessions"]):
            self.status("Use o menu da conversa para desarquivar.")
            return
        self.navigation.setCurrentIndex(0)
        self.navigate(0)
        if identifier != (self.snapshot.get("active") or {}).get("id"):
            self.submit("resume", identifier)

    def refresh_models(self):
        if QMessageBox.question(self, "Consultar provedores", "Consultar o catálogo dos provedores configurados, inclusive os remotos habilitados?",
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self.submit("refresh")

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
        apply_geometry = self.preferences is None or (preferences.width, preferences.height, preferences.sidebar) != (
            self.preferences.width, self.preferences.height, self.preferences.sidebar)
        self.preferences = preferences
        self.set_theme(preferences)
        if apply_geometry:
            self.resize(preferences.width, preferences.height)
            self.splitter.setSizes([preferences.sidebar, max(300, preferences.width - preferences.sidebar)])

    def render(self, data, *, redraw=True):
        if "history" not in data:
            data["history"] = self.snapshot.get("history", [])
        elif redraw:
            document = self.chat.document()
            document.setLayoutEnabled(False)
            try:
                self.chat.reset()
                for role, content in data["history"]:
                    if role == "tool":
                        self.show_tool(content)
                    else:
                        self.chat.append_entry("Você" if role == "user" else "Assistente", content, markdown=role == "assistant")
            finally:
                document.setLayoutEnabled(True)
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
            date = row["updated"][:16].replace("T", " ")
            state = " · arquivada" if row["state"] == "archived" else ""
            item = QListWidgetItem(f"{scrub(row['title'])}\n{date}{state}")
            item.setToolTip(scrub(row["title"]))
            item.setData(Qt.ItemDataRole.UserRole, row["id"])
            self.sessions.addItem(item)
            if active and row["id"] == active["id"]:
                self.sessions.setCurrentItem(item)
        title = ("Selecione um modelo para conversar" if data["model"] is None else
                 "Conversa temporária · histórico em memória" if data["temporary"] else "Selecione uma sessão")
        self.title.setText(scrub(active["title"]) if active else title)
        self.title.setToolTip(active["id"] if active else "")
        self.mode_action.setText("Voltar às conversas salvas" if data["temporary"] else "Conversa temporária")
        self.provider.setText(f"Harness · {data['provider']}" if data["provider"] else "Harness · sem modelo")

    def progress(self, kind, payload):
        if kind in ("wake_status", "wake_config"):
            state = payload["state"]
            message = WAKE_STATES[state]
            self.wake_toggle.setVisible(payload["enabled"])
            self.wake_toggle.setEnabled(not self.controller.active and state != "pausing")
            self.wake_indicator.setVisible(payload["enabled"])
            self.wake_indicator.setText(message)
            self.wake_indicator.setToolTip(payload["error"] or message)
            self.wake_toggle.setText({"paused": "Retomar Matuto", "failed": "Tentar Matuto novamente"}.get(state, "Pausar Matuto"))
            self.management.wake_status = payload["error"] or message
            if self.management.page == "wake" and "wake" not in self.management.pending:
                self.management.status.setText(self.management.wake_status)
        elif kind == "wake_claimed":
            self.enable_controls(True)
            self.status("Matuto reconhecido · escutando")
        elif kind == "wake_stage":
            self.status(STATES.get(payload, payload))
        elif kind == "event":
            event = payload
            if event.state in STATES and not self.controller.active[3].is_set():
                self.status(STATES[event.state])
            if self.pages.currentIndex() == 1 and self.management.page == "voice" and event.state in STATES:
                self.management.status.setText(STATES[event.state])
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
        elif kind == "wake_prepare":
            self.management.status.setText(payload)
            self.status(payload)
        elif kind == "session_metadata":
            self.render(payload)
        elif kind == "catalog_invalidated" and payload not in self.management.pending:
            self.management.cache.pop(payload, None)

    def clear_prompt(self, dialog):
        if self.prompt is dialog:
            self.prompt = None
        dialog.deleteLater()

    def show_tool(self, event):
        identity = event["tool_id"]
        started = self.pending_tool if self.pending_tool and self.pending_tool["tool_id"] == identity else {}
        self.pending_tool = None
        result = event["result"]
        state = result["estado_execucao"]
        state = {"solicitada": "solicitação encaminhada", "iniciada": "iniciada", "concluida": "concluída",
                 "autorizacao_pendente": "aguardando autorização", "indisponivel": "indisponível",
                 "recusada": "autorização recusada", "proibida": "operação proibida",
                 "efeito_desconhecido": "efeito desconhecido"}.get(state, state)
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
        elif kind == "admin_view":
            self.management.receive(*value)
            self.status("Pronto")
            if self.after_apply is not None:
                self.continue_navigation()
            elif self.pages.currentIndex() == 1 and self.management.page not in self.management.cache:
                self.management.refresh()
        elif kind == "admin_applied":
            page, notice = value
            self.management.pending.pop(page, None)
            for name in (("skills", "tools", "permissions") if page in ("skills", "tools", "permissions") else (page,)):
                if name not in self.management.pending:
                    self.management.cache.pop(name, None)
            self.management.status.setText(notice)
            self.management.controls()
            self.status(notice)
            if self.management.page == page and page not in ("agents", "models", "general", "web"):
                self.management.refresh()
            elif self.after_apply is not None:
                self.continue_navigation()
        elif kind == "voice_test":
            self.management.voice_result(asdict(value) if value else "Nenhuma fala reconhecida.")
        elif kind == "snapshot":
            previous = self.snapshot
            self.render(value)
            if previous and previous.get("agent") != value["agent"]:
                self.management.cache.clear()
                self.management.pending.clear()
            self.enable_controls(False)
            self.status("Pronto")
            if self.pages.currentIndex() == 1 and self.management.page not in self.management.cache:
                self.management.refresh()
        elif kind == "wake_settings":
            changes = wake_settings(self, *value)
            if changes:
                self.management.pending["wake"] = changes
                self.management.status.setText("Alterações pendentes. Use Aplicar para ativá-las.")
                self.management.controls()
        elif kind == "voice_settings":
            changes, touched = voice_settings(self, *value)
            if changes:
                self.submit("save_voice", changes)
            elif touched:
                self.submit("voice_models_updated")
        elif kind == "preferences":
            self.apply_preferences(value)
            self.status("Preferências salvas")
        elif kind == "search":
            self.search_results(value)
        elif kind == "error":
            self.after_apply = None
            self.status(value)
            if self.snapshot:
                self.render(self.snapshot, redraw=False)
            if self.pages.currentIndex() == 1:
                self.management.status.setText(value)
            else:
                self.chat.append_entry("Falha", value)
        elif kind == "notice":
            self.status(value)
        elif kind == "cancelled":
            self.status("Cancelado")

    def continue_navigation(self):
        index, self.after_apply = self.after_apply, None
        if index == -1:
            self.close()
        else:
            self.navigate(index)

    def stopped(self):
        self.controller.thread.wait()
        self.ready_to_close = True
        self.close()

    def closeEvent(self, event):
        if self.ready_to_close:
            event.accept()
            return
        event.ignore()
        if self.controller.closing or not self.may_leave(-1):
            return
        if self.controller.active and self.prompt is None:
            answer = QMessageBox.question(self, "Encerrar", "Cancelar a operação e fechar após a liberação dos recursos?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        self.controller.shutdown(self.geometry_preferences() if self.preferences else None)
        self.dismiss_prompt()
        self.setEnabled(False)
        self.status("Encerrando · aguardando liberação dos recursos")
