"""Backup local verificável e importação exclusiva de dados."""
import hashlib
import json
import re
import sqlite3
from contextlib import ExitStack, closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from core.config_io import read_object
from core.configuration import Configuration
from core.installation import (CONFIG_FILES, copy_file, private_directory, rename, safe_path,
                               tree, update_json, write_file)
from core.version import VERSION
from storage.database import backup_sqlite
from storage.migrations import MIGRATIONS


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_db(db):
    db.execute("PRAGMA trusted_schema=OFF")
    versions = {row[0] for row in db.execute("SELECT version FROM schema_migrations")}
    supported = [version for version, _ in MIGRATIONS]
    if not versions or versions != set(supported[:len(versions)]) or db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("Banco incompatível ou corrompido.")


def sqlite_snapshot(source, target):
    safe_path(source)
    if not source.is_file() or source.stat().st_nlink != 1:
        raise ValueError("Banco de origem inseguro.")
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as db:
        backup_sqlite(db, target)
    validate_database(target)


def validate_database(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as reader:
        check_db(reader)


def prompt_label(paths, path):
    if path.is_relative_to(paths.config / "prompts"):
        return path.relative_to(paths.config).as_posix()
    if path.is_relative_to(paths.config):
        return "prompts/from-config/" + path.relative_to(paths.config).as_posix()
    return "prompts/from-agents/" + path.relative_to(paths.root / "agents").as_posix()


def inventory(paths, *, selected=(), config_only=False):
    config = Configuration(paths)
    entries = {f"config/{name}": paths.config / name for name in CONFIG_FILES}
    for name in ("config/voice.json", "config/gui.json"):
        if not entries[name].exists() and not entries[name].is_symlink():
            entries.pop(name)  # Configurações anteriores ao recurso.
    prompts = paths.config / "prompts"
    if prompts.exists():
        entries.update({f"config/prompts/{p.relative_to(prompts)}": p for p in tree(prompts)})
    for profile in config.agents.values():
        path = paths.prompt(profile["prompt_file"])
        label = f"config/{prompt_label(paths, path)}"
        if label in entries and entries[label] != path:
            raise ValueError(f"Conflito de instruções: {label}")
        entries[label] = path
    if not config_only:
        db = safe_path(paths.database(config.settings))
        if db.exists():
            entries["data/assistant.db"] = db
        for key in selected:
            directory = safe_path(paths.storage(config.internet[key]))
            if directory.exists():
                label = "browser-profiles" if key == "profiles" else key
                entries.update({f"data/{label}/{p.relative_to(directory)}": p for p in tree(directory)})
    for item in entries.values():
        safe_path(item)
        if not item.is_file() or item.stat().st_nlink != 1:
            raise ValueError(f"Arquivo inseguro: {item}")
    return config, entries


def backup(paths, *, selected=(), config_only=False, destination=None):
    config, entries = inventory(paths, selected=selected, config_only=config_only)
    folder = private_directory(destination or (paths.state / "backups"))
    with TemporaryDirectory(prefix=".backup-", dir=folder) as temp:
        content = Path(temp) / "snapshot"
        content.mkdir(mode=0o700)
        for name, source in entries.items():
            target = content / name
            if name == "data/assistant.db":
                sqlite_snapshot(source, target)
            else:
                copy_file(source, target)
        agents = read_object(content / "config/agents.json")
        for profile in agents["agents"].values():
            prompt = paths.prompt(profile["prompt_file"])
            profile["prompt_file"] = prompt_label(paths, prompt)
        update_json(content / "config", "agents", agents)
        settings = read_object(content / "config/settings.json")
        settings.pop("database_path", None)
        update_json(content / "config", "settings", settings)
        internet = read_object(content / "config/internet.json")
        for key, name in (("downloads", "downloads"), ("reports", "reports"),
                          ("profiles", "browser-profiles"), ("browser_binaries", "playwright")):
            internet[key] = name
        internet["local_test_origins"] = []
        internet["accept_native_network_risk"] = False
        update_json(content / "config", "internet", internet)
        manifest = {"format": 1, "harness": VERSION, "schema": config.schema,
                    "files": {name: digest(content / name) for name in entries}}
        write_file(content / "manifest.json", json.dumps(manifest, indent=2).encode())
        target = folder / f"assistente-{uuid4().hex}"
        rename(content, target)
    return target


def verify(source):
    source = safe_path(source)
    files = {p.relative_to(source).as_posix(): p for p in tree(source)}
    marker = files.pop("manifest.json", None)
    if marker is None:
        raise ValueError("Manifesto ausente.")
    manifest = read_object(marker)
    if (type(manifest.get("format")) is not int or manifest["format"] != 1
            or type(manifest.get("schema")) is not int or manifest["schema"] not in (0, 1)
            or not isinstance(manifest.get("files"), dict)
            or not re.fullmatch(r"\d+\.\d+\.\d+", str(manifest.get("harness")))):
        raise ValueError("Formato de backup incompatível.")
    if files.keys() != manifest["files"].keys() or any(digest(p) != manifest["files"][name] for name, p in files.items()):
        raise ValueError("Integridade do backup inválida.")
    for name in files:
        if not (name in {f"config/{f}" for f in CONFIG_FILES} or name == "data/assistant.db" or
                name.startswith(("config/prompts/", "data/downloads/", "data/reports/", "data/browser-profiles/"))):
            raise ValueError(f"Entrada não permitida no backup: {name}")
    return files, manifest


def validate_target(candidate, paths):
    if paths.database(candidate.settings) != paths.data / "assistant.db" or any(
            paths.storage(candidate.internet[key], area) != getattr(paths, area) / default
            for key, area, default in (("downloads", "data", "downloads"), ("reports", "data", "reports"),
                                       ("profiles", "data", "browser-profiles"), ("browser_binaries", "cache", "playwright"))):
        raise ValueError("O backup contém destinos incompatíveis com a restauração.")
    if candidate.internet.get("accept_native_network_risk") or candidate.internet["local_test_origins"]:
        raise ValueError("Reconfigure o aceite de rede e as origens de teste após restaurar.")


def restore(source, paths, *, confirm, dry_run=False, report=None):
    files, manifest = verify(source)
    candidate = Configuration(replace(paths, mode="installed", config=source / "config"))
    for profile in candidate.agents.values():
        if not (source / "config" / profile["prompt_file"]).resolve().is_relative_to((source / "config").resolve()):
            raise ValueError("Instrução fora do backup.")
    validate_target(candidate, paths)
    db = files.get("data/assistant.db")
    if candidate.schema != manifest["schema"]:
        raise ValueError("A versão do esquema não corresponde ao manifesto.")
    if db:
        validate_database(db)
    roots = {}
    if any(name.startswith("data/") for name in files):
        roots["data"] = safe_path(paths.data)
    roots["config"] = safe_path(paths.config)
    conflicts = [str(directory) for directory in roots.values() if directory.exists()]
    preview = {"origem": str(source), "versao_origem": manifest["harness"], "esquema_configuracao": manifest["schema"],
               "destinos": {key: str(p) for key, p in roots.items()}, "arquivos": sorted(files),
               "bytes": sum(p.stat().st_size for p in files.values()), "conflitos": conflicts}
    if report:
        report(preview)
    if dry_run:
        return preview
    if conflicts:
        raise ValueError("Use destinos novos. A restauração preserva configurações e bancos existentes.")
    if not confirm("Confirma importar o conteúdo, as permissões e as autorizações de provedores?"):
        raise ValueError("Restauração cancelada.")
    with ExitStack() as stack:
        staged = {}
        for key, root in roots.items():
            root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            folder = Path(stack.enter_context(TemporaryDirectory(prefix=".restore-", dir=root.parent))) / key
            folder.mkdir(mode=0o700)
            staged[key] = folder
        for name, path in files.items():
            key, _, relative = name.partition("/")
            copy_file(path, staged[key] / relative)
            if digest(staged[key] / relative) != manifest["files"][name]:
                raise ValueError("O backup foi modificado durante a cópia.")
        candidate = Configuration(replace(paths, mode="installed", config=staged["config"]))
        validate_target(candidate, paths)
        published = []
        try:
            for key, target in roots.items():
                rename(staged[key], target)
                published.append(key)
        except OSError:
            for key in reversed(published):
                rename(roots[key], staged[key])
            raise


def migrate(source, paths, *, confirm, dry_run, selected, report=None):
    origin = source.root
    _, entries = inventory(source, selected=selected)
    preview = {"origem": str(origin), "destinos": {"config": str(paths.config), "data": str(paths.data)},
               "arquivos": {name: str(p) for name, p in entries.items()},
               "bytes": sum(p.stat().st_size for p in entries.values()),
               "conflitos": [str(p) for p in (paths.config, paths.data) if p.exists()],
               "ignorados": ["cache", "logs", "credenciais externas", "aceite de rede nativa"],
               "banco_destino": str(paths.data / "assistant.db")}
    if report:
        report(preview)
    if dry_run:
        return preview
    with TemporaryDirectory(prefix="assistente-migrate-") as temp:
        snapshot = backup(source, selected=selected, destination=Path(temp))
        restore(snapshot, paths, confirm=confirm, report=report)
