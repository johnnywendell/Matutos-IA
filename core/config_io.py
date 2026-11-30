import json

from .exceptions import AssistenteError


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Chave duplicada: {key}.")
        result[key] = value
    return result


def read_object(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
        if not isinstance(value, dict):
            raise ValueError
        return value
    except (OSError, ValueError) as exc:
        raise AssistenteError(f"Configuração inválida ou inacessível em {path.name}.") from exc
