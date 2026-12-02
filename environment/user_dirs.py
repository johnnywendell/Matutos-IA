"""Resolução de diretórios locais e destinos padronizados pelo XDG."""
import stat
import subprocess
from pathlib import Path

from core.exceptions import ToolError
from core.process import executable


def directory(value):
    try:
        if not value.strip() or any(ord(c) < 32 for c in value):
            raise ValueError
        path = Path(value).expanduser().resolve(strict=True)
        if not stat.S_ISDIR(path.stat().st_mode):
            raise ToolError("O caminho informado não é uma pasta.", state="caminho_invalido")
        return path
    except (FileNotFoundError, NotADirectoryError) as exc:
        raise ToolError("Pasta não encontrada. Informe uma pasta existente.", state="caminho_inexistente") from exc
    except PermissionError as exc:
        raise ToolError("Acesso à pasta negado.", state="acesso_negado") from exc
    except (OSError, RuntimeError, ValueError) as exc:
        raise ToolError("Caminho de pasta inválido.", state="caminho_invalido") from exc


def desktop_directory(value):
    alias = value.casefold().removeprefix("~/")
    if alias not in {"downloads", "@downloads"}:
        return directory(value)
    if alias == "downloads":
        try:
            return directory(value)
        except ToolError as exc:
            if exc.state != "caminho_inexistente":
                raise
    try:
        result = subprocess.run((executable("xdg-user-dir"), "DOWNLOAD"), check=True, capture_output=True, text=True, timeout=2)
        target = Path(result.stdout.rstrip("\n"))
    except (OSError, subprocess.SubprocessError, ValueError, ToolError) as exc:
        raise ToolError("Consulta ao diretório XDG de Downloads indisponível.") from exc
    if not target.is_absolute() or target == Path.home():
        raise ToolError("O Linux não definiu um diretório XDG específico para Downloads.")
    return directory(str(target))
