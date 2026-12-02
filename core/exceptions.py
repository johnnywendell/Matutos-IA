class AssistenteError(Exception):
    """Falha operacional que pode ser exibida localmente."""


class ProviderError(AssistenteError):
    pass


class ProviderHTTPError(ProviderError):
    def __init__(self, status: int, path: str):
        self.status = status
        super().__init__(f"Provedor retornou HTTP {status}.")


class ToolError(AssistenteError):
    def __init__(self, message, *, state=None):
        super().__init__(message)
        self.state = state


class ContextError(AssistenteError):
    pass
