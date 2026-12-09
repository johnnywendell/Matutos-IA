"""Templates e aplicação atômica de configurações locais."""
import ctypes
import fcntl
import hashlib
import json
import os
import shutil
from contextlib import contextmanager
from dataclasses import replace
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from core.configuration import Configuration
from core.paths import CODE

CONFIG_FILES = tuple(f"{name}.json" for name in
                     ("settings", "providers", "models", "agents", "permissions", "tools", "system", "internet", "sites", "voice", "gui"))


def defaults():
    if (source := CODE / "config/distribution").is_dir():
        return source
    return files("assistente_defaults")


def safe_path(path):
    path = path.absolute()
    if ".." in path.parts or any(part.is_symlink() for part in (path, *path.parents)):
        raise ValueError(f"Link simbólico recusado: {path}")
    return path


def private_directory(path):
    safe_path(path)
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError(f"Use um diretório privado, com modo 700: {path}")
    return path


def copy_file(source, target):
    safe_path(source)
    if not source.is_file() or source.stat().st_nlink != 1:
        raise ValueError(f"Arquivo inseguro: {source}")
    with source.open("rb") as stream, new_file(target) as output:
        shutil.copyfileobj(stream, output)


def new_file(target):
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    return os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "wb")


def write_file(target, content):
    with new_file(target) as stream:
        stream.write(content)


def tree(source, *, skip=(), directories=False):
    safe_path(source)
    if not source.is_dir():
        raise ValueError(f"Diretório inválido: {source}")
    for entry in sorted(source.iterdir()):
        if entry.name in skip:
            continue
        safe_path(entry)
        if entry.is_dir():
            if directories:
                yield entry
            yield from tree(entry, skip=skip, directories=directories)
        elif entry.is_file() and entry.stat().st_nlink == 1:
            yield entry
        else:
            raise ValueError(f"Entrada insegura: {entry}")


def seed(target):
    source = defaults()
    for name in CONFIG_FILES:
        write_file(target / name, (source / name).read_bytes())
    for item in (source / "prompts").iterdir():
        if item.name.endswith(".md"):
            write_file(target / "prompts" / item.name, item.read_bytes())


def update_json(folder, name, value):
    target = folder / f"{name}.json"
    target.unlink()
    write_file(target, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode())


def rename(source, target, *, exchange=False):
    # Linux oferece troca atômica e publicação exclusiva pelo mesmo syscall.
    renameat2 = ctypes.CDLL(None, use_errno=True).renameat2
    renameat2.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    if renameat2(-100, os.fsencode(source), -100, os.fsencode(target), 2 if exchange else 1):
        errno = ctypes.get_errno()
        raise OSError(errno, os.strerror(errno), str(target))


@contextmanager
def stage_config(paths, source=None):
    target = safe_path(paths.config)
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".assistente-config-", dir=target.parent) as temp:
        staged = replace(paths, config=Path(temp) / "config")
        staged.config.mkdir(mode=0o700)
        if source is None:
            seed(staged.config)
        else:
            for item in tree(source, skip=("__pycache__",) if source == paths.config else ("distribution", "__pycache__"), directories=True):
                target = staged.config / item.relative_to(source)
                if item.is_dir():
                    target.mkdir(mode=0o700)
                else:
                    copy_file(item, target)
        yield staged


def fingerprint(folder):
    return {item.relative_to(folder): None if item.is_dir() else hashlib.sha256(item.read_bytes()).digest()
            for item in tree(folder, skip=("__pycache__",), directories=True)}


def apply_config(current, staged, original=None):
    Configuration(staged)
    target = safe_path(current.config)
    if original is None:
        rename(staged.config, target)
        return None
    # Alterações de configuração compartilham o lock do diretório pai.
    lock = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return replace_config(current, staged, target, original)
    finally:
        os.close(lock)


def replace_config(current, staged, target, original):
    if fingerprint(target) != original:
        raise ValueError("A configuração mudou durante a edição. Reabra o comando para revisar.")
    folder = private_directory(current.state / "backups")
    with TemporaryDirectory(prefix=".config-", dir=folder) as temp:
        archive = Path(temp) / "config"
        archive.mkdir(mode=0o700)
        for relative, content in original.items():
            if content is None:
                (archive / relative).mkdir(mode=0o700)
            else:
                copy_file(target / relative, archive / relative)
        if fingerprint(archive) != original or fingerprint(target) != original:
            raise ValueError("A configuração mudou durante o backup.")
        previous = folder / f"config-{uuid4().hex}"
        rename(archive, previous)
    rename(staged.config, target, exchange=True)
    return previous
