import re

from core.context import size
from core.exceptions import ToolError
from core.privacy import SECRET
from storage.memory_repository import MemoryRepository

CATEGORIES = ("preference", "profile", "fact", "project", "workflow", "instruction", "note")
COMMON = set("qual quais como onde que uma para meu minha meus minhas sobre você sabe diga lembre prefiro salvo".split())



def terms(text: str) -> list[str]:
    return list(dict.fromkeys(word for word in re.findall(r"[^\W_]{3,}", text.casefold()) if word not in COMMON))[:12]


class MemoryManager:
    def __init__(self, repository: MemoryRepository, writable: bool):
        self.repo, self.writable = repository, writable
        self.source: tuple[str | None, int | None] = (None, None)

    def validate_write(self, content: str, key: str | None = None, importance: int | None = None) -> None:
        if not self.writable:
            raise ToolError("Gravação de memória indisponível em sessão temporária.")
        if not content.strip() or SECRET.search(content) or (key and SECRET.search(key)):
            raise ToolError("Conteúdo vazio ou com indício de segredo.")
        if importance is not None and not 1 <= importance <= 5:
            raise ToolError("Importância deve estar entre 1 e 5.")

    def save(self, categoria, conteudo, chave=None, importancia=3):
        self.validate_write(conteudo, chave, importancia)
        if categoria not in CATEGORIES:
            raise ToolError("Categoria desconhecida.")
        return self.repo.save(categoria, chave.strip() or None if chave else None, conteudo.strip(), importancia, self.source)

    def update(self, id, conteudo, importancia=None):
        self.validate_write(conteudo, importance=importancia)
        return self.repo.update(id, conteudo.strip(), importancia, self.source)

    def remove(self, id, *, archive=False, expected=None):
        if not self.writable:
            raise ToolError("Alterações de memória indisponíveis em sessão temporária.")
        return self.repo.remove(id, archive=archive, expected=expected)

    def search(self, consulta="", categoria=None, limite=8) -> list[dict]:
        if type(limite) is not int or not 1 <= limite <= 30:
            raise ToolError("Limite de pesquisa deve estar entre 1 e 30.")
        rows = self.repo.search([consulta.strip().casefold()] if consulta.strip() else [], categoria, limite)
        if self.writable:
            self.repo.accessed([row["id"] for row in rows])
        return rows

    def retrieve(self, text: str, budget=600) -> list[dict]:
        words = terms(text)
        if not words:
            return []
        matches, identifiers = [], []
        for row in self.repo.search(words, limit=4):
            item = {"categoria": row["category"], "chave": row["key"], "conteudo": row["content"]}
            cost = size(item)
            if cost <= budget:
                matches.append(item)
                identifiers.append(row["id"])
                budget -= cost
        if self.writable:
            self.repo.accessed(identifiers)
        return matches
