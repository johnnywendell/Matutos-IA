from core.permissions import Policy, Risk
from core.tool_registry import Tool, object_schema

SECTIONS = ("info", "cpu", "ram", "gpu", "armazenamento", "desktop", "pacotes", "audio")


def system_tool(environment):
    def query(section):
        direct = {"info": environment.info, "desktop": environment.desktop, "pacotes": environment.packages,
                  "audio": environment.audio}
        result = direct[section]() if section in direct else environment.hardware(component=section)
        return {**result, "categoria": section}

    return Tool("obter_informacoes_sistema",
                "Consulta o Linux sob demanda. Use gpu para placa de vídeo, utilização gráfica e VRAM; "
                "ram para memória do sistema; info para distribuição e kernel. "
                "Use cpu, armazenamento, desktop, pacotes ou audio para os demais componentes.",
                object_schema({"section": {"type": "string", "enum": list(SECTIONS)}}, ("section",)),
                query, "sistema", Risk.SYSTEM, Policy.ALLOW)
