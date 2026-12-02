"""Ponto de entrada administrativo e interativo do Harness."""
import argparse
import sqlite3
import sys
from pathlib import Path

from core.exceptions import AssistenteError
from core.paths import RuntimePaths
from core.version import VERSION


def path_options(parser, *, subordinate=False):
    settings = {"default": argparse.SUPPRESS} if subordinate else {}
    parser.add_argument("--mode", choices=("development", "installed"), **settings)
    for name in ("config", "data", "state", "cache"):
        parser.add_argument(f"--{name}-dir", **settings)


def parser_for(*, graphical=False):
    class Parser(argparse.ArgumentParser):
        def __init__(self, *args, **kwargs):
            if graphical and sys.version_info >= (3, 14):
                kwargs["color"] = False
            super().__init__(*args, **kwargs)

    parser = Parser(prog="assistente" if graphical else None, description="Harness de IA para Linux")
    parser.example = "--gui"
    parser.add_argument("--version", action="version", version=f"assistente {VERSION}")
    path_options(parser)
    parser.add_argument("--model", metavar="MODELO")
    parser.add_argument("--gui", action="store_true", help="Inicia a interface desktop Qt")
    parser.add_argument("--agent", metavar="PERFIL")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--resume", metavar="ID")
    group.add_argument("--temporary", action="store_true")
    parser.add_argument("--read-memories", action="store_true", help="Autoriza leitura de memórias em sessão temporária")
    parser.add_argument("--voice", action="store_true", help="Habilita ativação manual com /voice listen")
    commands = parser.add_subparsers(dest="command")

    def command(name, help, *, example=None):
        sub = commands.add_parser(name, help=help, description=help)
        if example is not None:
            sub.example = example
        path_options(sub, subordinate=True)
        return sub

    voice = command("voice", "Diagnóstico, modelos e transcrição local", example="status")
    actions = voice.add_subparsers(dest="action", required=True)
    for name in ("devices", "status", "models"):
        actions.add_parser(name)
    wake = actions.add_parser("wake", help="Diagnostica e prepara o detector oficial Matuto")
    wake.add_argument("operation", choices=("status", "prepare"))
    transcribe = actions.add_parser("transcribe")
    transcribe.add_argument("audio", type=Path)
    transcribe.add_argument("--model", dest="stt_model")
    model = actions.add_parser("model").add_subparsers(dest="operation", required=True)
    for operation in ("info", "select", "download", "verify", "repair", "remove", "import"):
        action = model.add_parser(operation)
        action.add_argument("name")
        if operation == "import":
            action.add_argument("source", type=Path)
        if operation == "remove":
            action.add_argument("--yes", action="store_true", help="Confirma a remoção do modelo local")
    benchmark = actions.add_parser("benchmark")
    benchmark.add_argument("manifest", type=Path)
    benchmark.add_argument("--model", dest="stt_models", action="append")
    benchmark.add_argument("--threads", type=int, action="append", choices=range(1, 65), metavar="N")
    benchmark.add_argument("--variants", action="store_true")
    record = actions.add_parser("record")
    record.add_argument("name")
    record.add_argument("reference")
    record.add_argument("--category", choices=("pt", "en", "mixed"), default="pt")
    setup = command("setup", "Configuração guiada")
    setup.add_argument("--configure-voice", action="store_true", help="Inclui preferências de voz e oferece preparar o Matuto")
    setup.add_argument("--non-interactive", action="store_true")
    setup.add_argument("--from-config", metavar="DIRETÓRIO")
    doctor = command("doctor", "Diagnóstico local", example="--details")
    doctor.add_argument("--details", action="store_true")
    doctor.add_argument("--providers", action="store_true", help="Consulta os catálogos configurados, inclusive endpoints remotos autorizados")
    config = command("config", "Caminho e validação de arquivos", example="validate")
    config.add_argument("action", choices=("path", "validate"), nargs="?", default="path")
    models = command("models", "Catálogo de modelos")
    models.add_argument("action", choices=("refresh",), nargs="?", default="")
    for name, purpose in (("skills", "Catálogo e habilitação de Skills"),
                          ("tools", "Catálogo e habilitação individual de ferramentas")):
        sub = command(name, purpose, example="info system" if name == "skills" else "info obter_informacoes_sistema")
        sub.add_argument("action", choices=("info", "enable", "disable"), nargs="?")
        sub.add_argument("identity", nargs="?", metavar="ID")
    command("providers", "Instâncias configuradas")
    web = command("web-config", "Configuração dos recursos web e aceite persistente", example="status")
    web.add_argument("action", choices=("status", "set"), nargs="?", default="status")
    web.add_argument("values", nargs="?")
    backup = command("backup", "Backup local de configuração e dados")
    restore = command("restore", "Restauração em diretórios novos")
    restore.add_argument("source", type=Path)
    restore.add_argument("--dry-run", action="store_true")
    migrate = command("migrate", "Cópia de uma árvore de desenvolvimento")
    migrate.add_argument("source", type=Path)
    migrate.add_argument("--dry-run", action="store_true")
    for sub in (backup, migrate):
        sub.add_argument("--include", choices=("downloads", "reports", "profiles"), action="append", default=[])
    return parser


def installed():
    return run("installed")


def run(default_mode):
    parser = parser_for()
    options = parser.parse_args()
    if options.read_memories and not options.temporary:
        parser.error("--read-memories exige --temporary")
    if options.command and (options.temporary or options.resume or options.model or options.read_memories or options.voice or options.gui):
        parser.error("Opções de conversa só podem ser usadas sem um comando administrativo.")
    try:
        paths = RuntimePaths.select(options.mode or default_mode, options)
        if paths.mode == "development" and not (paths.root / "config/distribution").is_dir():
            raise ValueError("O modo de desenvolvimento exige execução a partir de um checkout.")
        return execute(paths, options)
    except (EOFError, KeyboardInterrupt):
        print("\nOperação cancelada.", file=sys.stderr)
        return 1
    except (AssistenteError, ValueError, KeyError, TypeError, OSError, sqlite3.Error) as exc:
        print(f"Erro ({type(exc).__name__}): {exc}", file=sys.stderr)
        return 1


def execute(paths, options):
    from core.configuration import Configuration
    from interfaces.session_cli import display

    command = options.command
    if command == "voice":
        from interfaces.voice_cli import administrative
        return administrative(paths, options)
    if command == "config" and options.action == "path":
        display(str(paths.config))
        return 0
    if command == "setup":
        from interfaces.setup import setup
        return setup(paths, non_interactive=options.non_interactive, source=options.from_config,
                     configure_voice=options.configure_voice)
    if command in {"backup", "restore", "migrate"}:
        from core.snapshots import backup, migrate, restore
        from interfaces.setup import yes

        if command == "backup":
            print(backup(paths, selected=options.include))
        elif command == "restore":
            restore(options.source.absolute(), paths, confirm=yes, dry_run=options.dry_run, report=display)
        else:
            if paths.mode != "installed":
                raise ValueError("Selecione --mode installed como destino da migração.")
            origin = RuntimePaths.select("development", root=options.source.absolute())
            migrate(origin, paths, confirm=yes, dry_run=options.dry_run, selected=options.include, report=display)
        return 0
    if getattr(options, "gui", False):
        if not paths.config.exists():
            raise AssistenteError("Configuração ausente. Execute assistente setup.")
        from interfaces.gui.application import launch
        return launch(paths, options)
    try:
        config = Configuration(paths)
    except (AssistenteError, KeyError, ValueError, TypeError, OSError) as exc:
        if command == "doctor":
            from environment.detection import Environment
            from interfaces.admin import installation_report
            from environment.applications import system_config
            from environment.gui import report as gui_report
            from interfaces.voice_cli import status as voice_status
            env = Environment(system_config({}))
            display({"harness": VERSION, "instalacao": installation_report(paths),
                     "sistema": env.info(), "modulos": env.modules(), "desktop_qt": gui_report(), "voz": voice_status(paths, detailed=options.details),
                     "configuracao": "inválida" if paths.config.exists() else "ausente", "erro": str(exc)})
        elif not paths.config.exists():
            print("Configuração ausente. Execute assistente setup.", file=sys.stderr)
        else:
            raise
        return 1
    from interfaces.admin import command as admin
    from main import build_cli
    if command:
        cli = build_cli(options, configuration=config, inspect=True)
        if command == "doctor":
            cli.probe_providers = options.providers
        argument = ("details" if options.details else "") if command == "doctor" else getattr(options, "action", "")
        if command == "web-config" and options.values:
            argument += " " + options.values
        if command in {"skills", "tools"}:
            if bool(options.action) != bool(options.identity):
                raise ValueError(f"Use {command} ou {command} info|enable|disable ID.")
            if command == "tools":
                from interfaces.admin import tool_command
                tool_command(cli, options.action, options.identity)
                return 0
            if options.action:
                admin(cli, "/skill", f"{options.action} {options.identity}")
                return 0
            argument = ""
        admin(cli, "/" + command, argument)
        return 0
    agent = options.agent or config.default
    if agent not in config.agents:
        raise AssistenteError("Agente desconhecido. Consulte /agents.")
    if options.temporary:
        import logging
        logging.disable(logging.CRITICAL)
    cli = build_cli(options, configuration=config, allow_unconfigured=True)
    try:
        if options.voice:
            cli.voice_command("on")
        cli.run()
    finally:
        cli.web.browser.close()
    return 0
