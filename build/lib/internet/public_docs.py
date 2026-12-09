"""Atalhos de projetos conhecidos para leitura das fontes primárias."""

DOCS = {
    "fastapi": ("https://fastapi.tiangolo.com/features/",),
    "django": ("https://www.djangoproject.com/start/overview/",),
    "flask": ("https://flask.palletsprojects.com/en/stable/",),
    "playwright": ("https://playwright.dev/python/docs/intro",),
    "selenium": ("https://www.selenium.dev/documentation/",),
    "splinter": ("https://splinter.readthedocs.io/en/latest/",),
}


def documentation(text):
    import re

    names = set(re.findall(r"\w+", text.casefold()))
    if "automação" in names and "navegadores" in names:
        names |= {"playwright", "selenium", "splinter"}
    if "django" in names and names & {"versão", "estável", "novidades", "release"}:
        return ["https://www.djangoproject.com/download/"]
    primary = [links[0] for name, links in DOCS.items() if name in names]
    extra = [url for name, links in DOCS.items() if name in names for url in links[1:]]
    return [*primary, *extra]


def related_terms(text):
    import re

    words = set(re.findall(r"\w+", text.casefold()))
    if words & {"navegador", "navegadores"} and "automação" in words:
        return {"playwright", "selenium", "splinter", "pyppeteer", "puppeteer", "webdriver", "browser", "automation"}
    return set()
