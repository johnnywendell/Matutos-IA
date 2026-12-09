"""Páginas Qt da central administrativa."""
import json
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QTreeWidget, QTreeWidgetItem,
                               QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSplitter, QStackedWidget, QVBoxLayout, QWidget)

from memory.manager import CATEGORIES
from voice.matuto_resources import CONSENT
from .administration import PAGES, terminal_text
from .dialogs import Settings, label
from .widgets import details


TABLES = {
    "skills": ("Nome", "Identificação", "Habilitada", "Ferramentas", "Disponibilidade técnica", "Descrição", "Limitações"),
    "tools": ("Nome", "Identificação", "Habilitação individual", "Skill habilitada", "Disponível ao agente", "Permissão base", "Bloqueios"),
    "permissions": ("Operação", "Padrão", "Configurada", "Agente", "Restrição mínima", "Efetiva"),
}
POLICIES = {None: "Herdar", "allow": "Permitir", "ask": "Pedir confirmação", "deny": "Proibir"}
CHECK_COLUMN = 2
FORMS = {"models", "agents", "general", "voice", "wake", "diagnostics", "web"}
FIELDS = {"disponivel": "Disponibilidade técnica", "ativa_na_sessao": "Ativa na sessão", "no_perfil": "No perfil",
          "elegivel": "Elegível", "descricao": "Descrição", "operacao": "Operação", "padrao": "Padrão",
          "restricao": "Restrição mínima", "regra_de_autorizacao_base": "Autorização base", "schema": "Esquema de argumentos",
          "name": "Nome", "description": "Descrição", "enabled": "Habilitado", "temperature": "Temperatura",
          "context_size": "Limite de contexto", "max_output_tokens": "Limite de saída em tokens",
          "max_tool_iterations": "Limite de chamadas de ferramentas", "command_timeout": "Tempo limite do comando",
          "retrieve_memory": "Consultar memórias", "prompt": "Instruções", "model": "Modelo",
          "language": "Idioma", "timeout_seconds": "Tempo limite em segundos", "auto_discover": "Descoberta automática"}


def field_label(field):
    return FIELDS.get(field, field.replace("_", " ").capitalize())


def yes_no(value):
    return "Sim" if value is True else "Não" if value is False else "Indeterminada"


class Management(QWidget):
    def __init__(self, submit, appearance):
        super().__init__()
        self.submit, self.appearance = submit, appearance
        self.page = None
        self.cache, self.pending = {}, {}
        self.busy = False
        self.wake_status = ""
        layout = QVBoxLayout(self)
        self.title = QLabel()
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setStyleSheet("font-size: 16pt; font-weight: 650")
        layout.addWidget(self.title)
        bar = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText("Pesquisar por nome, Skill, estado ou permissão")
        self.query.textChanged.connect(self.populate)
        self.query.returnPressed.connect(self.refresh)
        bar.addWidget(self.query, 1)
        self.skill_filter = QComboBox()
        self.skill_filter.setAccessibleName("Filtrar por Skill")
        self.skill_filter.currentIndexChanged.connect(self.populate)
        bar.addWidget(self.skill_filter)
        self.refresh_button = QPushButton("Atualizar")
        self.refresh_button.clicked.connect(self.refresh)
        bar.addWidget(self.refresh_button)
        layout.addLayout(bar)
        split = QSplitter(Qt.Orientation.Vertical)
        self.rows = QTreeWidget()
        self.rows.setHeaderHidden(True)
        self.rows.setAlternatingRowColors(True)
        self.rows.setTabKeyNavigation(True)
        self.rows.setAccessibleName("Itens da página administrativa")
        self.rows.currentItemChanged.connect(self.show_selection)
        self.rows.itemChanged.connect(self.change_check)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setAccessibleName("Detalhes do item selecionado")
        split.addWidget(self.rows)
        self.detail = QStackedWidget()
        self.detail.addWidget(self.output)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        summary = QWidget()
        self.fields = QFormLayout(summary)
        self.fields.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        scroll.setWidget(summary)
        self.detail.addWidget(scroll)
        split.addWidget(self.detail)
        split.setStretchFactor(1, 1)
        split.setSizes([300, 160])
        layout.addWidget(split, 1)
        self.status = label("")
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        self.buttons = []
        self.edit = self.button(actions, "Editar", self.edit_row)
        self.apply = self.button(actions, "Aplicar", self.apply_pending)
        self.discard = self.button(actions, "Descartar", self.discard_pending)
        self.extra = self.button(actions, "", self.extra_action)
        self.secondary = self.button(actions, "", self.secondary_action)
        self.copy = self.button(actions, "Copiar", self.copy_details)
        actions.addStretch()
        layout.addLayout(actions)

    def button(self, layout, title, callback):
        button = QPushButton(title)
        button.clicked.connect(callback)
        layout.addWidget(button)
        self.buttons.append(button)
        return button

    def navigate(self, page):
        self.page = page
        self.title.setText(PAGES[page])
        self.query.blockSignals(True)
        self.query.clear()
        self.query.blockSignals(False)
        self.skill_filter.blockSignals(True)
        self.skill_filter.clear()
        self.skill_filter.addItem("Todas as Skills", None)
        self.skill_filter.blockSignals(False)
        self.status.setText(self.wake_status if page == "wake" else "")
        self.populate()
        if page not in self.cache:
            if self.busy:
                self.status.setText("Aguarde a operação atual para consultar esta página.")
            else:
                self.refresh()

    def refresh(self):
        if self.page and not self.busy:
            if self.page in self.pending:
                self.status.setText("Aplique ou descarte a edição antes de atualizar.")
                return
            self.submit("admin_view", (self.page, self.query.text() if self.page == "memory" else ""))

    def receive(self, page, rows):
        if page == "voice" and "Último teste" in self.cache.get(page, {}):
            rows = {"Último teste": self.cache[page]["Último teste"], **rows}
        self.cache[page] = rows
        if page == self.page:
            self.populate()

    def voice_result(self, value):
        rows = {**self.cache.get("voice", {}), "Último teste": value}
        self.cache["voice"] = rows
        self.receive("voice", rows)
        if self.page == "voice":
            last = self.rows.topLevelItem(0)
            if last:
                self.rows.setCurrentItem(last)
            self.status.setText("Teste concluído.")

    def set_busy(self, busy):
        self.busy = busy
        self.controls()

    def controls(self):
        page = self.page
        if page is None:
            return
        current = self.selection()
        current = current if isinstance(current, str) else None
        self.rows.setEnabled(not self.busy or page not in {"skills", "tools"})
        edit_titles = {"permissions": "Alterar regra",
                       "models": "Editar configuração", "agents": "Editar agente", "general": "Editar limites", "web": "Editar configuração web",
                       "memory": "Editar memória", "voice": "Configurar voz", "wake": "Configurar ativação"}
        self.edit.setVisible(page in edit_titles)
        self.edit.setText(edit_titles.get(page, "Editar"))
        self.edit.setEnabled(not self.busy and (page in {"voice", "wake"} or current is not None and
                             (page, current) != ("general", "Aparência")))
        pending = page in self.pending
        for button in (self.apply, self.discard):
            button.setVisible(page in TABLES or pending)
            button.setEnabled(pending and not self.busy)
        self.refresh_button.setEnabled(not self.busy)
        extras = {"memory": "Criar memória", "voice": "Testar microfone", "models": "Consultar provedores",
                  "general": "Aparência", "wake": "Preparar ou reparar extratores"}
        secondary = {"memory": "Excluir memória", "models": "Usar na conversa"}
        self.extra.setVisible(page in extras)
        self.extra.setText(extras.get(page, ""))
        self.extra.setEnabled(not self.busy)
        self.secondary.setVisible(page in secondary)
        self.secondary.setText(secondary.get(page, ""))
        self.secondary.setEnabled(not self.busy and current is not None and not current.startswith("Provedor ")
                                  and current != "Seleção atual")
        selection = self.selection()
        interactive = isinstance(selection, tuple) and selection[0] == "Comandos interativos"
        self.copy.setText("Copiar relatório" if page == "diagnostics" else "Copiar sintaxe" if interactive else
                          "Copiar comando" if page == "help" else "Copiar detalhes")
        self.copy.setEnabled(page != "help" or bool(self.help_command()))

    def selection(self):
        item = self.rows.currentItem()
        return item.data(0, Qt.ItemDataRole.UserRole) if item else None

    def populate(self):
        page = self.page
        if not page:
            return
        previous = self.selection()
        rows = self.cache.get(page, {})
        term = self.query.text().strip().casefold()
        self.rows.blockSignals(True)
        self.rows.clear()
        headers = TABLES.get(page, ("Nome",))
        self.rows.setColumnCount(len(headers))
        self.rows.setHeaderLabels(headers)
        self.rows.setHeaderHidden(page not in TABLES)
        self.rows.setRootIsDecorated(page in {"tools", "permissions", "help"})
        self.query.setPlaceholderText("Pesquisar memórias e pressionar Enter" if page == "memory" else
                                      "Pesquisar nesta página")
        self.skill_filter.setVisible(page == "tools")
        if page == "tools":
            selected = self.skill_filter.currentData()
            self.skill_filter.blockSignals(True)
            self.skill_filter.clear()
            self.skill_filter.addItem("Todas as Skills", None)
            for group in sorted({row["skill"] for row in rows.values()}):
                self.skill_filter.addItem(group, group)
            self.skill_filter.setCurrentIndex(max(0, self.skill_filter.findData(selected)))
            self.skill_filter.blockSignals(False)
        groups = {}
        first = None

        def group_item(name):
            if name not in groups:
                groups[name] = QTreeWidgetItem(self.rows, [name])
                groups[name].setExpanded(True)
            return groups[name]

        for key, row in rows.items():
            if page == "help":
                for command, metadata in row.items():
                    if term in f"{key} {command} {details(metadata)}".casefold():
                        item = QTreeWidgetItem(group_item(key), [command])
                        item.setData(0, Qt.ItemDataRole.UserRole, (key, command))
                        first = first or item
                        if previous == (key, command):
                            self.rows.setCurrentItem(item)
                continue
            if page != "memory" and term not in f"{key} {details(row)}".casefold():
                continue
            parent = self.rows
            changes = self.pending.get(page, {}) if page in TABLES else {}
            if page == "skills":
                values = [row["nome"], key, "", str(row["quantidade_de_ferramentas"]), row["disponibilidade"],
                          row["descricao"], ", ".join(row.get("limitacoes", ()))]
            elif page == "tools":
                if self.skill_filter.currentData() not in (None, row["skill"]):
                    continue
                parent = group_item(row["skill"])
                values = [row["nome"], key, "", yes_no(row["skill_habilitada"]),
                          {"autorizacao_pendente": "Aceite pendente", "proibida": "Proibida"}.get(
                              row["estado_efetivo"], yes_no(row["elegivel"])),
                          self.tool_policy(row), ", ".join(row["bloqueios"])]
            elif page == "permissions":
                parent = group_item(row["skill"])
                values = [key, *(POLICIES[value] for value in (row["padrao"], changes.get(key, row["individual"]),
                           row["perfil"], row["restricao"], row["efetiva"]))]
            else:
                values = [row.get("content", "")[:64] if page == "memory" else key]
            item = QTreeWidgetItem(parent, values)
            item.setData(0, Qt.ItemDataRole.UserRole, key)
            if page in {"skills", "tools"}:
                field = "habilitada" if page == "skills" else "habilitada_individualmente"
                checked = changes.get(key, row[field])
                item.setCheckState(CHECK_COLUMN, Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
                item.setText(CHECK_COLUMN, "Pendente" if key in changes else "")
            elif page == "permissions" and key in changes:
                item.setText(2, item.text(2) + " (pendente)")
            for column, value in enumerate(values):
                item.setToolTip(column, value)
            first = first or item
            if key == previous:
                self.rows.setCurrentItem(item)
        if first is not None and self.rows.currentItem() is None:
            self.rows.setCurrentItem(first)
        for column in range(min(6 if page != "skills" else 5, len(headers))):
            self.rows.resizeColumnToContents(column)
        self.rows.blockSignals(False)
        self.show_selection()

    @staticmethod
    def tool_policy(row):
        policy = POLICIES[row["regra_de_autorizacao_base"]["efetiva"]]
        return f"{policy} (varia por operação)" if row["seletor_de_operacao"] else policy

    def change_check(self, item, column):
        page = self.page
        key = item.data(0, Qt.ItemDataRole.UserRole)
        if self.busy or page not in {"skills", "tools"} or column != CHECK_COLUMN or key is None:
            return
        field = "habilitada" if page == "skills" else "habilitada_individualmente"
        self.stage(key, item.checkState(column) == Qt.CheckState.Checked, field, item=item)

    def stage(self, key, value, field, *, item=None):
        changes = self.pending.setdefault(self.page, {})
        if value == self.cache[self.page][key][field]:
            changes.pop(key, None)
        else:
            changes[key] = value
        if not changes:
            self.pending.pop(self.page)
            self.status.clear()
        if item is None:
            self.populate()
        else:
            self.rows.blockSignals(True)
            item.setText(CHECK_COLUMN, "Pendente" if key in changes else "")
            self.rows.blockSignals(False)
            self.show_selection()

    def selected_row(self):
        key = self.selection()
        rows = self.cache.get(self.page, {})
        return rows[key[0]][key[1]] if isinstance(key, tuple) else rows.get(key)

    def help_command(self):
        key = self.selection()
        if isinstance(key, tuple):
            row = self.selected_row()
            if key[0] == "Comandos interativos":
                return row["sintaxe"][0]
            return row.get("exemplo", "")
        return ""

    def show_selection(self, *_):
        row = self.selected_row()
        self.detail.setCurrentIndex(int(self.page in FORMS))
        if self.page in FORMS:
            while self.fields.rowCount():
                self.fields.removeRow(0)
            fields = row if isinstance(row, dict) else {"Resultado": row} if row is not None else {}
            for field, value in fields.items():
                if isinstance(value, dict):
                    value = "\n".join(f"{field_label(key)}  {yes_no(item) if isinstance(item, bool) else item}"
                                      for key, item in value.items())
                if isinstance(value, (list, tuple)):
                    value = ", ".join(map(str, value))
                text = label(terminal_text(yes_no(value) if isinstance(value, bool) else "—" if value is None else str(value)))
                text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse |
                                             Qt.TextInteractionFlag.TextSelectableByKeyboard)
                self.fields.addRow(label(field_label(field)), text)
        elif row is None:
            self.output.clear()
        elif isinstance(row, dict):
            formatted = "\n".join(
                f"{field_label(field)}  {yes_no(value) if isinstance(value, bool) else value if isinstance(value, str) else details(value)}"
                for field, value in row.items())
            if self.page == "permissions":
                formatted += "\n\nA regra efetiva considera a configuração ou o padrão, as restrições do agente e os limites obrigatórios."
            self.output.setPlainText(terminal_text(formatted))
        else:
            self.output.setPlainText(terminal_text(row if isinstance(row, str) else details(row)))
        if self.page in self.pending:
            self.status.setText("Alterações pendentes. Os estados efetivos refletem a configuração publicada.")
        self.controls()

    def discard_pending(self):
        self.pending.pop(self.page, None)
        self.status.setText("Alterações descartadas.")
        self.populate()

    def apply_pending(self, *, confirm=True):
        if self.busy or self.page not in self.pending:
            return False
        page, changes = self.page, self.pending[self.page]
        if page == "wake":
            return self.submit("save_voice", changes)
        if not confirm:
            return self.submit("admin_apply", (page, changes))
        if page == "permissions":
            rows = self.cache[page]
            before_after = "\n".join(f"{key}: {rows[key]['individual'] or 'herdada'} → {value or 'herdada'}"
                                     for key, value in sorted(changes.items()))
            warning = "Confirme as regras abaixo. As restrições obrigatórias e do agente continuam em vigor."
        elif page in {"agents", "models", "general", "web"}:
            warning = "A alteração é persistente e entra em vigor ao reiniciar a interface."
            before_after = ""
            if page == "web" and changes.get("accept_native_network_risk") is True:
                from core.permissions import NATIVE_NETWORK_NOTICE

                before_after = NATIVE_NETWORK_NOTICE + " O aceite persistente vale até ser revogado."
        else:
            warning = "Confirme a alteração nas capacidades disponibilizadas ao agente."
            before_after = "\n".join(f"{key}: {'habilitar' if value else 'desabilitar'}" for key, value in sorted(changes.items()))
        box = QMessageBox(QMessageBox.Icon.Question, "Aplicar alterações", warning + "\n\n" + before_after,
                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        if box.exec() == QMessageBox.StandardButton.Yes:
            return self.submit("admin_apply", (page, changes))
        return False

    def edit_row(self):
        page, key = self.page, self.selection()
        if page == "voice":
            self.submit("voice_settings")
            return
        if page == "wake":
            self.submit("wake_settings", self.pending.get(page))
            return
        if not isinstance(key, str):
            return
        row = self.cache[page][key]
        if page == "permissions":
            options = list(POLICIES)
            labels = list(POLICIES.values())
            current = self.pending.get(page, {}).get(key, row["individual"])
            choice, ok = QInputDialog.getItem(self, "Permissão", f"Regra configurada para {key}", labels, options.index(current), False)
            if ok:
                self.stage(key, options[labels.index(choice)], "individual")
        elif page == "memory":
            self.memory_form(row)
            return
        elif page == "agents":
            fields = {"name": row["name"], "description": row.get("description", ""),
                      "retrieve_memory": row.get("retrieve_memory", True)}
            for name in ("model", "model_role", "enabled_skills", "disabled_tools", "tool_groups", "tools", "persistent_tools", "web_tools", "context_bytes", "permissions"):
                if name in row:
                    fields[name] = row[name]
            for name in ("tools", "persistent_tools", "web_tools", "tool_groups", "disabled_tools"):
                fields.setdefault(name, [])
            fields.setdefault("permissions", {})
            fields.setdefault("enabled_skills", None)
            if row["prompt"] != "[possível segredo omitido]":
                fields["prompt"] = row["prompt"]
            edited = self.form("Agente " + key, fields)
            if edited:
                self.pending[page] = (key, edited)
        elif page == "models":
            if key == "Seleção atual":
                target, identity = "models", None
                fields = {**{f"alias.{name}": value for name, value in row["aliases"].items()},
                          **{f"papel.{name}": value or "" for name, value in row["papéis"].items() if name != "embedding"}}
            elif key.startswith("Provedor "):
                target = "providers"
                identity = key.removeprefix("Provedor ")
                fields = {"endpoint": row["endpoint"], "timeout_seconds": row.get("timeout_seconds", 120),
                          "auto_discover": row.get("auto_discover", True), "enabled": row.get("enabled", True)}
            else:
                target, identity = "models", key
                fields = {name: row[name] for name in ("temperature", "context_size", "max_output_tokens", "think", "tool_strategy", "keep_alive")}
            edited = self.form(key, fields)
            if edited:
                self.pending[page] = (target, identity, edited)
        elif page == "web":
            edited = self.form(key, {**row, **self.pending.get(page, {})})
            if edited:
                self.pending[page] = {**self.pending.get(page, {}), **edited}
        elif page == "general":
            fields = {name: row[name] for name in ("max_tool_iterations", "max_context_bytes", "command_timeout",
                                                   "command_output_bytes", "diagnostic") if name in row}
            edited = self.form("Limites do Harness", fields)
            if edited:
                self.pending[page] = edited
        self.show_selection()

    def form(self, title, fields):
        form = Settings(self, title)
        readers = {}
        for name, current in fields.items():
            if isinstance(current, bool):
                widget = QCheckBox()
                widget.setChecked(current)
                reader = widget.isChecked
            elif name == "prompt":
                widget = QPlainTextEdit(current)
                reader = widget.toPlainText
            else:
                if name == "enabled_skills":
                    widget = QLineEdit("" if current is None else json.dumps(current, ensure_ascii=False))
                    widget.setPlaceholderText("Vazio para herdar ou lista JSON de Skills")
                    readers[name] = lambda field=widget: json.loads(field.text()) if field.text().strip() else None
                    form.form.addRow(field_label(name), widget)
                    continue
                widget = QLineEdit(", ".join(current) if isinstance(current, list) else json.dumps(current, ensure_ascii=False) if isinstance(current, dict) else "" if current is None else str(current))
                if isinstance(current, (int, float)):
                    reader = lambda field=widget, kind=type(current): kind(field.text())
                elif isinstance(current, list):
                    reader = lambda field=widget: [item.strip() for item in field.text().split(",") if item.strip()]
                elif isinstance(current, dict):
                    reader = lambda field=widget: json.loads(field.text())
                elif name == "browser_channel":
                    reader = lambda field=widget: field.text().strip() or None
                else:
                    reader = widget.text
            form.form.addRow(field_label(name), widget)
            readers[name] = reader
        form.finish()
        if form.exec():
            try:
                return {name: value for name, read in readers.items() if (value := read()) != fields[name]}
            except ValueError:
                self.status.setText("Confira o formato dos campos editados.")
        return None

    def memory_form(self, row=None):
        form = Settings(self, "Editar memória" if row else "Criar memória")
        if not row:
            category = form.combo("Categoria", [(value, value) for value in CATEGORIES], "note")
        content = QPlainTextEdit(row["content"] if row else "")
        form.form.addRow("Conteúdo", content)
        importance = form.number("Importância", row["importance"] if row else 3, 1, 5)
        form.finish()
        if form.exec():
            args = {"conteudo": content.toPlainText(), "importancia": importance.value()}
            if row:
                self.submit("memory_action", ("atualizar_memoria", {**args, "id": row["id"]}))
            else:
                self.submit("memory_action", ("salvar_memoria", {**args, "categoria": category.currentData()}))

    def extra_action(self):
        if self.page == "memory":
            self.memory_form()
        elif self.page == "voice":
            self.submit("voice_test")
        elif self.page == "general":
            self.appearance()
        elif self.page == "wake":
            if QMessageBox.question(self, "Extratores do Matuto", CONSENT, defaultButton=QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
                self.submit("wake_prepare")
        elif self.page == "models":
            if QMessageBox.question(self, "Consultar provedores", "Consultar os catálogos dos endpoints configurados, inclusive os remotos habilitados?",
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                    QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
                self.submit("refresh")

    def secondary_action(self):
        key = self.selection()
        if self.page == "memory" and key:
            self.submit("memory_action", ("excluir_memoria", {"id": key}))
        elif self.page == "models" and key:
            self.submit("model", key)

    def copy_details(self):
        value = (details(self.cache.get(self.page, {})) if self.page == "diagnostics" else
                 details(self.selected_row()) if self.page in FORMS else self.output.toPlainText())
        if self.page == "help":
            value = self.help_command()
            if not value:
                return
        QApplication.clipboard().setText(terminal_text(value))
