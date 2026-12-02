"""Seleção de modelo e ciclo de sessão compartilhados pelas interfaces."""
import json
from dataclasses import replace

from .exceptions import AssistenteError
from .privacy import SECRET


class Conversation:
    def __init__(self, agent, models, default, manager=None, generation=None):
        self.agent, self.models, self.default = agent, models, default
        self.alias, self.manager, self.overrides = default, manager, {}
        self.generation = generation or (lambda model: model)

    def new(self):
        session = self.manager.new(self.active_model().identity) if self.manager else None
        self.overrides = {}
        self.agent.context.clear()
        return session

    def rename(self, title):
        if not self.manager or not self.manager.active:
            raise AssistenteError("Crie ou retome uma sessão primeiro.")
        if not 0 < len(title) <= 100 or SECRET.search(title):
            raise AssistenteError("Informe um título válido de até 100 caracteres.")
        self.manager.modify(self.manager.active, title=title)

    def model(self):
        return replace(self.generation(self.active_model()), **self.overrides)

    def active_model(self):
        if self.alias is None:
            raise AssistenteError("Selecione um modelo. Consulte o catálogo do provedor ou use /models refresh.")
        return self.models.select(self.alias) if hasattr(self.models, "select") else self.models[self.alias]

    def start(self, alias=None, resume=None):
        if alias is not None and hasattr(self.models, "select"):
            alias = self.models.select(alias).identity
        if alias is not None and alias not in self.models:
            raise AssistenteError("Modelo desconhecido. Consulte /models.")
        if alias is not None:
            self.generation(self.models[alias])
        if resume:
            self.resume(resume)
            if alias:
                self.change_model(alias)
        else:
            self.alias = alias or self.default
            if self.manager and self.alias is not None:
                self.manager.new(self.models[self.alias].identity)

    def resume(self, identifier):
        target = self.manager.sessions.get(identifier)
        if hasattr(self.models, "select"):
            model = self.models.select(target["model"], legacy=True)
            alias = model.identity
            if alias not in self.models:
                self.models.discovered[alias] = model
        else:
            alias = next((key for key, model in self.models.items() if model.identity == target["model"]), None)
            if alias is None:
                raise AssistenteError("O modelo da sessão não está configurado.")
        options = json.loads(target["settings"])
        replace(self.generation(self.models[alias]), **options)
        session, unknown = self.manager.resume(identifier)
        self.alias, self.overrides = alias, options
        self.agent.context.clear()
        return session, unknown

    def change_model(self, alias):
        previous = self.alias
        if hasattr(self.models, "select"):
            alias = self.models.select(alias).identity
        try:
            self.generation(self.models[alias])
        except KeyError as exc:
            raise AssistenteError("Modelo desconhecido. Consulte /models.") from exc
        except ValueError as exc:
            raise AssistenteError(str(exc)) from exc
        if previous is None or self.models[alias].identity != self.models[previous].identity:
            if self.manager:
                if self.manager.active is None:
                    self.manager.new(self.models[alias].identity)
                else:
                    self.manager.modify(self.manager.active, model=self.models[alias].identity, settings={})
            self.overrides = {}
        self.alias = alias

    def set_override(self, key, value):
        changes = {**self.overrides, key: value}
        try:
            replace(self.generation(self.active_model()), **changes)
        except ValueError as exc:
            raise AssistenteError(str(exc)) from exc
        if self.manager:
            self.manager.modify(self.manager.active, settings=changes)
        self.overrides = changes
        return changes

