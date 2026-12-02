from core.exceptions import AssistenteError
from core.results import execution_result
from core.permissions import require_allowed
from core.interaction import CURRENT_INTERACTION, Decision, InteractionRequest, TurnInteraction
from . import admin
from .cli import confirm
from .session_cli import SessionCLI, display

VOICE_HELP = "/voice on|off|listen|status|devices|models|model NOME"

WEB_HELP = ("/web [status|on|off|stats]  /browser [start|show|hide|tabs|close|profile [NOME]|open URL]\n"
            "/browser current|inspect|diagnostics|back|forward|reload|search TERMO|screenshot\n"
            "/task [status|cancel]  /sources  /downloads  /research [mode fast|normal|deep]")


class WebCLI(SessionCLI):
    def use(self, replacement):
        self.close_voice()
        self.web.browser.close()
        self.__dict__.update(replacement.__dict__)

    def reload_config(self):
        try:
            replacement = self.rebuild(self.load_config(), self.alias)
        except (ValueError, KeyError, TypeError, OSError) as exc:
            raise AssistenteError(f"Configuração inválida: {exc}") from exc
        if not self.manager:
            replacement.agent.context.turns = self.agent.context.turns
            replacement.overrides = self.overrides.copy()
        self.use(replacement)

    def close_voice(self):
        if voice := getattr(self, "voice", None):
            voice.close()

    def voice_command(self, args):
        from .voice_cli import VoiceCLI

        if getattr(self, "voice", None) is None:
            self.voice = VoiceCLI(self.configuration.paths)
        try:
            self.voice.command(args, self)
        except ValueError as exc:
            raise AssistenteError(str(exc)) from exc

    def run(self):
        try:
            super().run()
        finally:
            self.close_voice()
            self.web.browser.close()

    def command(self, line):
        command, _, args = line.partition(" ")
        args = args.strip()
        if command == "/voice" and hasattr(self, "configuration"):
            return self.voice_command(args)
        web = self.web
        try:
            if hasattr(self, "configuration") and admin.command(self, command, args):
                return
        except (ValueError, KeyError, TypeError) as exc:
            raise AssistenteError(f"Configuração inválida: {exc}") from exc
        if command not in {"/web", "/browser", "/sources", "/downloads", "/research", "/task"}:
            previous = self.manager.active if self.manager else None
            try:
                super().command(line)
            finally:
                current = self.manager.active if self.manager else None
                if previous != current or (self.manager is None and command == "/new"):
                    web.scope = None
                    web.sync()
            if command == "/help":
                print(WEB_HELP)
                print(admin.HELP)
                print(VOICE_HELP)
            return
        if command == "/browser" and (not self.agent.selection or "navegador" not in self.agent.selection.extra
                                      or not self.agent.registry.configured(self.agent.registry.get("navegador"))):
            raise AssistenteError("Navegador indisponível neste perfil.")
        web.sync()
        if command == "/web":
            if args in {"", "status"}:
                display(web.status())
            elif args in {"on", "off"}:
                web.set_enabled(args == "on")
                if not web.enabled:
                    web.browser.close()
                print("Internet habilitada." if web.enabled else "Internet desabilitada.")
            elif args == "stats":
                display(web.stats())
            else:
                raise AssistenteError("Use /help para consultar os comandos.")
        elif command == "/browser":
            self.browser_command(args)
        elif command == "/task":
            if args == "cancel":
                web.operational.pending.clear()
                web.operational.errors[:] = ["Tarefa descartada pelo usuário."]
                web.draft = None
            elif args not in {"", "status"}:
                raise AssistenteError("Use /task status ou /task cancel.")
            display(web.operational_snapshot())
        elif command == "/sources":
            display(list(web.sources.items.values()))
        elif command == "/downloads":
            display(list(web.files.values()))
        elif command == "/research":
            if args.startswith("mode "):
                mode = args.removeprefix("mode ").strip()
                if mode not in {"fast", "normal", "deep"}:
                    raise AssistenteError("Escolha fast, normal ou deep.")
                web.mode = mode
            elif args:
                raise AssistenteError("Use /research mode fast|normal|deep.")
            display({"modo": web.mode, "limites": {k: v for k, v in web.config.items() if k.startswith("max_") or k == "task_seconds"},
                     "uso": web.stats()})

    def browser_command(self, args):
        browser = self.web.browser
        if args in {"", "state", "current"}:
            self.browser_tool("navegador", {"action": "current"})
        elif args == "close":
            require_allowed(self.agent.permissions.check("navegador", {"action": "stop"}, confirm=self.confirmer))
            browser.close()
            self.web.draft = None
        elif args == "tabs":
            self.browser_tool("navegador", {"action": "tabs"})
        elif args == "profile":
            display({"perfil": browser.profile.name if browser.profile else "descartável"})
        elif args == "profile temporary":
            browser.close()
            browser.profile = None
        elif args.startswith("profile delete "):
            name = args.removeprefix("profile delete ").strip()
            if not self.web.config["persistent_profiles"] or self.web.temporary:
                raise AssistenteError("Perfis persistentes indisponíveis.")
            import re
            import shutil
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", name):
                raise AssistenteError("Nome de perfil inválido.")
            path = self.web.profiles / self.manager.sessions.agent / name
            if path.is_symlink() or not path.is_dir():
                raise AssistenteError("Perfil não encontrado.")
            if self.agent.permissions.check("excluir_perfil_navegador", {"perfil": name, "diretorio": str(path)},
                                            op="browser.delete_profile", confirm=confirm) == "confirmada":
                browser.close()
                shutil.rmtree(path)
                browser.profile = None
        elif args.startswith("profile "):
            self.web.select_profile(args.removeprefix("profile ").strip())
        elif not self.web.enabled:
            raise AssistenteError("Habilite a internet com /web on.")
        elif args in {"show", "hide", "start"}:
            previous = browser.headless
            if args != "start" and previous != (args == "hide"):
                if browser.context:
                    raise AssistenteError("Feche as abas com /browser close antes de trocar o modo.")
                browser.headless = args == "hide"
            try:
                self.browser_tool("navegador", {"action": "start"}, args)
            finally:
                if not browser.context:
                    browser.headless = previous
        elif args in {"diagnostics", "inspect", "elements", "back", "forward", "reload", "screenshot"} or args.startswith(("open ", "search ")):
            action, _, value = args.partition(" ")
            name = "navegador"
            if action == "open":
                arguments = {"action": "navigate", "reference": value.strip()}
            elif action == "search":
                name, arguments = "pesquisar_no_site", {"action": "search", "term": value.strip()}
            elif action == "screenshot":
                name, arguments = "analisar_pagina_visual", {"action": "capture"}
            else:
                arguments = {"action": "inspect" if action == "elements" else action}
            self.browser_tool(name, arguments, args)
        else:
            raise AssistenteError("Use /help para consultar os comandos.")

    def browser_tool(self, name, arguments, command=""):
        self.web.begin(command, self.model())
        session_id = self.manager.active if self.manager else None
        request = InteractionRequest(command, session_id, self.agent.identity, "cli")
        turn = TurnInteraction(request, session_id, None,
                               lambda prompt: Decision.APPROVE if self.confirmer(prompt.tool_id, prompt.arguments)
                               else Decision.REFUSE)
        token = CURRENT_INTERACTION.set(turn)
        try:
            result = self.agent.registry.execute(name, arguments, self.agent.selection.extra, self.agent.permissions)
            action = arguments["action"]
            if action not in {"current", "tabs", "diagnostics"}:
                self.web.operational.begin("navegador", action, [])
                self.web.operational.record(name, result)
            browser = self.web.browser
            if browser.profile and action not in {"current", "tabs", "diagnostics"}:
                display({"estado": browser.status(), "etapa": result.get("etapa")})
            else:
                display(execution_result(result))
        finally:
            CURRENT_INTERACTION.reset(token)
            self.web.finish({})
