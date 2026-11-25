import ipaddress
import re
import subprocess
from threading import Thread
from urllib.parse import urlsplit

from core.exceptions import ToolError
from core.permissions import Policy, Risk
from core.tool_registry import Tool, object_schema

from .terminal import directory, executable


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


def launch(program: str, *args: str) -> dict:
    command = [executable(program), *args]
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        code = process.wait(timeout=0.25)
    except subprocess.TimeoutExpired:
        Thread(target=process.wait, daemon=True).start()
        return {"ok": True, "status": "Processo iniciado. A janela não foi verificada."}
    except KeyboardInterrupt:
        Thread(target=process.wait, daemon=True).start()
        raise
    return {"ok": code == 0, "returncode": code,
            "status": "Pedido de abertura aceito." if code == 0 else "Falha no pedido de abertura."}



def desktop_tools(applications: dict[str, str]) -> list[Tool]:
    def open_app(app: str, path: str | None = None) -> dict:
        program = applications.get(app)
        if not program:
            raise ToolError("Aplicativo não autorizado.")
        if app == "dolphin" and program == "dolphin":
            return launch(program, str(directory(path if path is not None else "~")))
        if path is not None:
            raise ToolError("Apenas o Dolphin aceita uma pasta.")
        if app == "navegador" and program == "xdg-open":
            return launch(program, "about:blank")
        return launch(program)

    def open_folder(path: str) -> dict:
        return launch("xdg-open", str(directory(path)))

    def open_site(url: str) -> dict:
        return launch("xdg-open", url)

    return [
        Tool("abrir_aplicativo", "Abre um aplicativo da lista. Para o Dolphin, path é uma pasta existente e o padrão é ~.",
             object_schema({"app": {"type": "string", "enum": sorted(applications)},
                            "path": {"type": "string", "minLength": 1}}, ("app",)),
             open_app, "desktop", Risk.APP, Policy.ALLOW),
        Tool("abrir_pasta", "Abre uma pasta existente no gerenciador padrão. Use ~ para a pasta pessoal.",
             object_schema({"path": {"type": "string", "minLength": 1}}, ("path",)),
             open_folder, "desktop", Risk.APP, Policy.ALLOW),
        Tool("abrir_site", "Abre uma URL HTTP ou HTTPS no navegador padrão.",
             object_schema({"url": {"type": "string", "minLength": 1, "maxLength": 2048}}, ("url",)),
             open_site, "desktop", Risk.WEB, Policy.ASK, prepare=lambda args: {"url": validate_url(args["url"])}),
    ]
