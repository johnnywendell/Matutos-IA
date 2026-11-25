import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


def configure(path: Path, diagnostic: bool) -> None:
    handler = RotatingFileHandler(path, maxBytes=512_000, backupCount=2, encoding="utf-8")
    logging.basicConfig(level=logging.DEBUG if diagnostic else logging.INFO, handlers=[handler],
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
