"""Detalhes de voz adequados à apresentação local."""
import re

from core.exceptions import AssistenteError
from core.privacy import scrub


def failure(component, exc, hint):
    detail = re.sub(r"(?<![\w/])/(?:[^\s'\":,;]+/)+[^\s'\":,;]+", "[caminho]", str(exc))
    detail = scrub(" ".join(detail.split())[:360])
    return AssistenteError(f"{component}: {type(exc).__name__}: {detail}. {hint}")
