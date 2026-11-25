class AssistenteError(Exception):
    """Falha operacional que pode ser exibida localmente."""


class OllamaError(AssistenteError):
    pass


class OllamaHTTPError(OllamaError):
    def __init__(self, status: int, path: str):
        self.status = status
        super().__init__(f"Ollama retornou HTTP {status} em {path}.")


class ToolError(AssistenteError):
    pass


class ContextError(AssistenteError):
    pass
