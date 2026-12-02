"""Cria uma cópia de publicação sem histórico nem configurações do operador."""
from argparse import ArgumentParser
from pathlib import Path
import shutil
import subprocess


ROOT = Path(__file__).resolve().parents[1]
DIRECTORIES = {"browser", "core", "docs", "environment", "interfaces", "internet", "memory",
               "providers", "scripts", "storage", "tests", "tools", "voice"}
FILES = {".gitignore", "AGENTS.md", "MANIFEST.in", "README.md", "main.py", "pyproject.toml"}
SUFFIXES = {".py", ".md", ".json", ".toml", ".yml", ".yaml", ".txt"}


def public(path):
    if len(path.parts) == 1:
        return path.name in FILES or path.stem in {"LICENSE", "NOTICE"}
    if path.as_posix() == "scripts/assistente":
        return True
    if path.suffix not in SUFFIXES or any(part.startswith(".") for part in path.parts[1:]):
        return False
    return (path.parts[0] in DIRECTORIES or path.parts[:2] in {("config", "distribution"), (".github", "workflows")})


def export(destination):
    names = subprocess.check_output(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT)
    paths = {Path(name.decode()) for name in names.split(b"\0") if name}
    selected = sorted(path for path in paths if public(path) and (ROOT / path).exists())
    for path in selected:
        source = ROOT / path
        if not source.is_file() or source.resolve() != source:
            raise ValueError(f"Recurso público inválido: {path}")
    destination.mkdir()
    for path in selected:
        target = destination / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / path, target)
    return len(selected)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("destino", type=Path, help="Diretório novo, fora do checkout")
    args = parser.parse_args()
    target = args.destino.resolve()
    if target.is_relative_to(ROOT):
        parser.error("Escolha um destino novo fora do checkout.")
    print(f"Arquivos exportados para {target}: {export(target)}")
