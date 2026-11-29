import re

SECRET = re.compile(r"-----BEGIN .*PRIVATE KEY-----|\b(?:senha|password|token|cookie|api[_ -]?key|segredo)\s*[:=]"
                    r"|\b(?:sk-[A-Za-z0-9_-]{16,}|AKIA[A-Z0-9]{16})\b", re.I)


def scrub(value):
    if isinstance(value, str):
        return "[possível segredo omitido]" if SECRET.search(value) else value
    if isinstance(value, list):
        return [scrub(item) for item in value]
    if isinstance(value, dict):
        return {key: "[possível segredo omitido]" if SECRET.search(f"{key}=") else scrub(item)
                for key, item in value.items()}
    return value
