import fcntl
import os
import sqlite3
import stat
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from core.exceptions import AssistenteError
from .migrations import MIGRATIONS


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def private_file(path: Path, *, exclusive: bool = False) -> int:
    flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(path, flags | (os.O_EXCL if exclusive else 0), 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
            raise AssistenteError("Arquivo de persistência inseguro.")
        os.fchmod(fd, 0o600)
        return fd
    except BaseException:
        os.close(fd)
        raise


def backup_sqlite(source, target: Path) -> None:
    os.close(private_file(target, exclusive=True))
    try:
        with closing(sqlite3.connect(target)) as destination:
            source.backup(destination)
    except BaseException:
        target.unlink(missing_ok=True)
        raise


class Database:
    def __init__(self, path: Path, *, readonly=False):
        self.path = path.absolute()
        self.readonly = readonly
        if not readonly:
            self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        info = self.path.parent.stat()
        if self.path.parent.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise AssistenteError("Use um diretório de dados privado, de sua propriedade e com modo 700.")
        if readonly:
            info = self.path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise AssistenteError("Banco de memórias sem permissões privadas.")
            return
        os.close(private_file(self.path))
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY, applied TEXT NOT NULL)")
            versions = {row[0] for row in db.execute("SELECT version FROM schema_migrations")}
            if versions - {version for version, _ in MIGRATIONS}:
                raise AssistenteError("O banco foi migrado por uma versão mais recente.")
            for version, sql in MIGRATIONS:
                if version not in versions:
                    for statement in sql.split(";"):
                        if statement.strip():
                            db.execute(statement)
                    db.execute("INSERT INTO schema_migrations VALUES (?, ?)", (version, now()))

    @contextmanager
    def connect(self, *, write: bool = False):
        try:
            target = self.path.as_uri() + "?mode=ro" if self.readonly else self.path
            db = sqlite3.connect(target, timeout=5, uri=self.readonly)
            try:
                db.row_factory = sqlite3.Row
                db.create_function("fold", 1, lambda value: (value or "").casefold(), deterministic=True)
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("PRAGMA busy_timeout=5000")
                with db:
                    if write:
                        db.execute("BEGIN IMMEDIATE")
                    yield db
            finally:
                db.close()
        except sqlite3.Error as exc:
            raise AssistenteError("Falha no banco de dados local. Confira o arquivo e as permissões.") from exc

    @contextmanager
    def session_lock(self):
        # Um único arquivo por banco evita retirar o lock de outro processo ao excluir uma sessão.
        fd = private_file(self.path.with_name(self.path.name + ".lock"))
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise AssistenteError("Outra operação de sessão está em andamento neste banco.") from exc
            yield
        finally:
            os.close(fd)

    def backup(self) -> Path:
        folder = self.path.parent / "backups"
        folder.mkdir(mode=0o700, exist_ok=True)
        if folder.is_symlink() or folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o077:
            raise AssistenteError("O diretório de backups deve ser privado.")
        target = folder / f"assistant-{uuid4().hex}.db"
        with self.connect() as source:
            backup_sqlite(source, target)
        return target
