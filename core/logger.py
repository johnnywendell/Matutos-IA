from contextvars import ContextVar
import fcntl
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import os

from storage.database import private_file


TEMPORARY_TURN = ContextVar("temporary_turn", default=False)


class PrivateRotatingHandler(RotatingFileHandler):
    def emit(self, record):
        target = Path(self.baseFilename)
        try:
            lock = private_file(target.with_name(target.name + ".lock"))
            try:
                fcntl.flock(lock, fcntl.LOCK_EX)
                if self.stream is not None:
                    try:
                        current = target.stat(follow_symlinks=False)
                    except FileNotFoundError:
                        current = None
                    if current is None or not os.path.samestat(current, os.fstat(self.stream.fileno())):
                        self.stream.close()
                        self.stream = None
                super().emit(record)
            finally:
                os.close(lock)
        except OSError:
            self.handleError(record)

    def _open(self):
        fd = private_file(Path(self.baseFilename))
        return os.fdopen(fd, "a", encoding=self.encoding)


def configure(path: Path, diagnostic: bool) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.is_symlink():
        raise ValueError("Diretório de logs inválido.")
    os.close(private_file(path))
    handler = PrivateRotatingHandler(path, maxBytes=512_000, backupCount=2, encoding="utf-8", delay=True)
    handler.addFilter(lambda record: not TEMPORARY_TURN.get())
    logging.basicConfig(level=logging.DEBUG if diagnostic else logging.INFO, handlers=[handler],
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
