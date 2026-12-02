"""Catálogo interno. As categorias conservam a granularidade dos perfis existentes."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    categories: tuple[str, ...]
    config: tuple[str, ...] = ()
    extras: tuple[str, ...] = ()


SKILLS = {
    "system": Skill("Sistema Linux", "Informações e diagnósticos locais.", ("sistema", "terminal"), ("system.json", "settings.json")),
    "desktop": Skill("Desktop", "Abertura de aplicativos, arquivos e destinos.", ("desktop",), ("system.json",)),
    "internet": Skill("Internet", "Pesquisa, leitura, fontes e relatórios públicos.",
                      ("web_discovery", "web_search", "web_read", "web_report"), ("internet.json", "sites.json"), ("internet",)),
    "browser": Skill("Navegador", "Navegação controlada, interação e análise visual.", ("browser", "vision"),
                     ("internet.json", "sites.json", "models.json"), ("browser",)),
    "documents": Skill("Documentos", "Download solicitado e leitura de PDF público.", ("documents",), ("internet.json",), ("pdf",)),
    "memory": Skill("Memória", "Consulta e manutenção de memórias e pesquisa no histórico.",
                    ("memória", "histórico"), ("agents.json", "settings.json")),
}
CATEGORY_SKILLS = {category: key for key, skill in SKILLS.items() for category in skill.categories}
