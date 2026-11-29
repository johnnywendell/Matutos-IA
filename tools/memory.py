from core.exceptions import ToolError
from core.permissions import Policy, Risk
from core.tool_registry import Tool, object_schema
from memory.manager import CATEGORIES

TEXT = {"type": "string", "minLength": 1, "maxLength": 1000}
QUERY = {"type": "string", "maxLength": 200}
KEY = {"type": "string", "maxLength": 100}
ID = {"type": "string", "minLength": 1, "maxLength": 32}
CATEGORY = {"type": "string", "enum": list(CATEGORIES)}
INTEGER = {"type": "integer"}


def memory_tools(manager):
    def search(consulta, categoria=None, limite=5):
        fields = ("id", "category", "key", "content")
        rows = manager.search(consulta, categoria, limite)
        return {"memorias": [{key: row[key] for key in fields} for row in rows]}

    def deletion(args):
        row = manager.repo.find(args["id"])
        return {"id": row["id"], "conteudo": row["content"]}

    def delete(id, conteudo):
        # A informação exibida ao usuário precisa continuar sendo a mesma.
        return manager.remove(id, expected=conteudo)

    def prepare_write(args):
        manager.validate_write(args["conteudo"], args.get("chave"), args.get("importancia"))
        return args

    specs = [Tool("consultar_memorias", "Busca memórias por texto ou categoria.",
                  object_schema({"consulta": QUERY, "categoria": CATEGORY, "limite": INTEGER}, ("consulta",)),
                  search, "memória", Risk.READ, Policy.ALLOW)]
    if manager.writable:
        specs.extend([
            Tool("salvar_memoria", "Salva uma memória com confirmação do usuário.",
                 object_schema({"categoria": CATEGORY, "chave": KEY, "conteudo": TEXT, "importancia": INTEGER}, ("categoria", "conteudo")),
                 manager.save, "memória", Risk.WRITE, Policy.ASK, prepare=prepare_write),
            Tool("atualizar_memoria", "Atualiza o conteúdo de uma memória com confirmação.",
                 object_schema({"id": ID, "conteudo": TEXT, "importancia": INTEGER}, ("id", "conteudo")),
                 manager.update, "memória", Risk.WRITE, Policy.ASK, prepare=prepare_write),
            Tool("excluir_memoria", "Exclui uma memória após confirmação.",
                 object_schema({"id": ID}, ("id",)), delete, "memória", Risk.WRITE, Policy.ASK, prepare=deletion),
        ])
    return specs


def history_tool(service):
    def search(consulta):
        term = consulta.strip()
        if not term:
            raise ToolError("Informe um termo de pesquisa.")
        return {"mensagens": service.messages.search(term, 5, exclude=service.active)}

    return Tool("pesquisar_historico", "Busca trechos em sessões anteriores deste agente.",
                object_schema({"consulta": {**QUERY, "minLength": 1}}, ("consulta",)),
                search,
                "histórico", Risk.READ, Policy.ASK)
