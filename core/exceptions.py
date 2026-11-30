class AssistenteError(Exception):
    """Falha operacional que pode ser exibida localmente."""


class ProviderError(AssistenteError):
    pass


class ProviderHTTPError(ProviderError):
    def __init__(self, status: int, path: str):
        self.status = status
        super().__init__(f"Provedor retornou HTTP {status}.")


class ToolError(AssistenteError):
    pass


class ContextError(AssistenteError):
    pass
