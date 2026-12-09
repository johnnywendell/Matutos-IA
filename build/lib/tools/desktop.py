import ipaddress
import re
import subprocess
from threading import Thread
from urllib.parse import urlsplit
from pathlib import Path

from environment.applications import ROLES

from core.exceptions import ToolError
from core.permissions import Policy, Risk
from core.tool_registry import Tool, object_schema

from environment.user_dirs import desktop_directory


def validate_url(url: str) -> str:
    if not url or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url) or "\\" in url:
        raise ToolError("URL HTTP ou HTTPS inválida.")
    try:
        parts = urlsplit(url)
        host = parts.hostname
        if parts.scheme not in {"http", "https"} or not host or parts.username is not None or parts.port == 0:
            raise ValueError
        if ":" in host or "[" in parts.netloc:
            if not re.fullmatch(r"\[[^\[\]]+\](?::[0-9]+)?", parts.netloc):
                raise ValueError
            ipaddress.IPv6Address(host)
        else:
            labels = host.rstrip(".").encode("idna").decode().split(".")
            if any(not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label) for label in labels):
                raise ValueError
        if re.search(r"%(?![0-9a-fA-F]{2})", url):
            raise ValueError
    except (ValueError, UnicodeError) as exc:
        raise ToolError("URL HTTP ou HTTPS inválida.") from exc
    return url


def launch(argv: tuple[str, ...], purpose=None) -> dict:
    try:
        process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as exc:
        raise ToolError("Falha ao iniciar o lançador.") from exc
    try:
        code = process.wait(timeout=0.25)
    except subprocess.TimeoutExpired:
        Thread(target=process.wait, daemon=True).start()
        return {"ok": True, "estado": "processo_iniciado", "janela_verificada": False,
                "status": "Processo iniciado. Confirmação visual indisponível."}
    except KeyboardInterrupt:
        Thread(target=process.wait, daemon=True).start()
        raise
    return {"ok": code == 0, "returncode": code, "janela_verificada": False,
            "estado": "solicitacao_enviada" if code == 0 else "falha",
            "status": "Solicitação de abertura enviada." if code == 0 else "Falha no pedido de abertura."}


FILE_TYPES = {
    "text/plain": "text_editor", "application/pdf": "pdf_viewer", "image/png": "image_viewer",
    "image/jpeg": "image_viewer", "image/gif": "image_viewer", "image/webp": "image_viewer",
}


def desktop_tools(environment):
    applications = environment.apps

    def open_app(args):
        app = args["app"]
        path = args.get("path")
        if path is not None and app != "file_manager":
            raise ToolError("O argumento path é reservado à finalidade file_manager.")
        argv = applications.prepare(app)
        if app == "file_manager":
            argv += (str(desktop_directory(path if path is not None else "~")),)
        if app == "browser" and argv == applications.opener():
            argv += ("about:blank",)
        return {"argv": argv, "purpose": app}

    def open_folder(args):
        return {"argv": (*applications.prepare("file_manager"), str(desktop_directory(args["path"])))}

    def open_site(args):
        return {"argv": (*applications.prepare("browser"), validate_url(args["url"]))}

    def prepare_file(args):
        try:
            return {"path": str(Path(args["path"]).expanduser().resolve())}
        except (ValueError, OSError, RuntimeError) as exc:
            raise ToolError("Caminho de arquivo inválido.") from exc

    def open_file(path):
        target = Path(path)
        try:
            if target.resolve(strict=True) != target or not target.is_file():
                raise ValueError
        except (ValueError, OSError, RuntimeError) as exc:
            raise ToolError("Informe um arquivo regular existente.") from exc
        mime = (environment.command(("xdg-mime", "query", "filetype", str(path)), session=True) or "").strip()
        role = FILE_TYPES.get(mime)
        if not role:
            raise ToolError("Tipo de arquivo indisponível para abertura. São aceitos texto simples, PDF e imagens raster.")
        if applications.settings.get(role, "auto") != "auto":
            argv = applications.prepare(role)
        else:
            argv = applications.opener() or applications.prepare(role)
        return launch((*argv, path))

    path = {"type": "string", "minLength": 1}
    choices = sorted(ROLES.keys() | applications.settings.keys())
    def app_schema(items):
        return object_schema({"app": {"type": "string", "enum": items}, "path": path}, ("app",))

    return [
        Tool("abrir_aplicativo", "Solicita abertura de um aplicativo configurado ou por finalidade. "
             "Use path apenas com file_manager, que abre ~ por padrão.",
             app_schema(choices),
             launch, "desktop", Risk.APP, Policy.ALLOW, prepare=open_app,
             authorize=lambda permissions, args: permissions.check(
                 "abrir_aplicativo", args, extra=("desktop.open_folder",) if args["purpose"] == "file_manager" else ()),
             definition_schema=lambda: app_schema([key for key in choices if applications.resolve(key)[0]])),
        Tool("abrir_pasta", "Solicita abertura de uma pasta existente no gerenciador selecionado. Use ~ para a pasta pessoal ou @downloads para o diretório de Downloads configurado no Linux.",
             object_schema({"path": path}, ("path",)), launch, "desktop", Risk.APP, Policy.ALLOW, prepare=open_folder),
        Tool("abrir_site", "Solicita abertura de URL HTTP ou HTTPS no navegador de desktop selecionado. Use para abrir um site para o usuário, sem controlar a página.",
             object_schema({"url": {"type": "string", "minLength": 1, "maxLength": 2048}}, ("url",)),
             launch, "desktop", Risk.WEB, Policy.ASK, prepare=open_site),
        Tool("abrir_arquivo", "Solicita abertura de arquivo de texto simples, PDF ou imagem raster após confirmação.",
             object_schema({"path": path}, ("path",)), open_file, "desktop", Risk.APP, Policy.ASK, prepare=prepare_file),
    ]
