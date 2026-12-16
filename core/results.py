import json

from .context import size

IDENTITY = {"id", "url", "titulo", "estado", "estado_execucao", "pagina", "proximo", "captura", "arquivo", "erro", "ok", "projeto", "versao_estavel_confirmada", "etapa", "geracao", "campo", "controle", "proximo_elemento", "estado_carregamento", "contagens", "motivo", "recuperacao", "pista_visual", "referencia_visual", "encontrado", "acao_sugerida", "ferramenta", "message_id", "role", "content", "arquivo_id", "ordem", "paragrafo", "tipo", "indice", "continuacao", "rel", "atual", "reproduzindo", "segundos", "pagina_atual", "controle_acionado"}
ELEMENT = {"id", "href", "tag", "tipo", "role", "label", "placeholder", "name", "html_id", "form_action", "form_method", "disabled", "editavel"}
EXACT = {"id", "href", "url", "form_action", "campo", "sha256"}
DETAIL = {"texto", "trecho", "descricao", "analise", "stdout", "stderr"}
KEYS = {"fonte", "fontes", "fontes_extraidas", "resultados", "linhas", "elementos", "blocos", "midia", "paginas", "mensagens"}


def execution_result(result):
    if result.get("etapa") == "pagina_parcial":
        result = {**result, "ok": False, "erro": result.get("erro") or "O navegador retornou uma página parcial."}
    ok = result.get("ok", True) is True
    state = result.get("estado_execucao")
    if not ok:
        state = result.get("estado") if result.get("estado") in {
            "autorizacao_pendente", "indisponivel", "proibida", "recusada", "efeito_desconhecido"} else "falha"
    elif state not in {"solicitada", "iniciada", "concluida"}:
        state = {"solicitacao_enviada": "solicitada", "processo_iniciado": "iniciada"}.get(result.get("estado"), "concluida")
    return {**result, "ok": ok, "estado_execucao": state}


def decode(content):
    try:
        result = json.loads(content)
    except (TypeError, ValueError):
        return None
    return result if isinstance(result, dict) else None


def render(value, budget):
    """Retém dados estruturados na projeção de contexto. O resultado de execução fica intacto."""
    def encode(item):
        return json.dumps(item, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

    full = encode(value)
    if size(full) <= budget:
        return full

    if value.get("categoria") in {"ram", "gpu"} and value["categoria"] in value:
        category = value["categoria"]
        if category == "gpu":
            metrics = [{key: device.get(key) for key in ("modelo", "endereco", "metricas", "vram", "origem_vram", "coletado_em")}
                       for device in value["gpu"]]
        else:
            metrics = {key: val for key, val in value["ram"].items() if not key.startswith(("swap_", "limite_", "uso_cgroup"))}
        status = {key: value[key] for key in ("ok", "estado_execucao") if key in value}
        fitted = encode({**status, "categoria": category, category: metrics, "_compactado": True})
        if size(fitted) <= budget:
            return fitted
        omitted = {**status, "categoria": category, "_compactado": True, "dados_omitidos": True}
        if category == "gpu":
            for count in range(len(metrics) - 1, 0, -1):
                candidate = {**omitted, "gpu": metrics[:count], "gpus_omitidas": len(metrics) - count}
                if size(encode(candidate)) <= budget:
                    return encode(candidate)
        return encode(omitted) if size(encode(omitted)) <= budget else "{}"

    def project(item, width, depth=0):
        if isinstance(item, str):
            return item if len(item) <= width else item[:width] + "…"
        if isinstance(item, list):
            return [project(entry, width, depth + 1) for entry in item[:max(1, width // 40)]]
        if isinstance(item, dict):
            return {key: val if key in EXACT else project(val, width if key in DETAIL else max(45, width), depth + 1)
                    for key, val in item.items() if width >= 160 or key in IDENTITY | DETAIL | KEYS | ELEMENT or depth == 0 and not isinstance(val, (list, dict))}
        return item

    for width in (320, 200, 130, 80, 45):
        projected = project(value, width)
        if len(projected.get("elementos", ())) < len(value.get("elementos", ())):
            projected["elementos_omitidos"] = True
        projected["_compactado"] = True
        fitted = encode(projected)
        if size(fitted) <= budget:
            return fitted

    refs = []
    def collect(item):
        if isinstance(item, dict):
            ref = item.get("id")
            if isinstance(ref, str) and ref.startswith("w") and ref not in refs:
                refs.append(ref)
            for key in KEYS:
                collect(item.get(key))
        elif isinstance(item, list):
            for child in item[:20]:
                collect(child)

    collect(value)
    compact = {"ok": value.get("ok", True), "_compactado": True}
    if "versao_estavel_confirmada" in value:
        compact["versao_estavel_confirmada"] = value["versao_estavel_confirmada"]
    if "elementos" in value:
        compact["elementos_omitidos"] = True
    if "analise" in value and budget >= 80:
        compact["analise"] = str(value["analise"])[:max(5, (budget - 65) // 4)] + "…"
    for key in ("id", "estado_execucao", "estado", "janela_verificada"):
        if key in value:
            compact[key] = value[key]
    if "erro" in value:
        compact["erro"] = str(value["erro"])[:70]
    for ref in refs[:8]:
        candidate = {**compact, "fontes": [*compact.get("fontes", []), ref]}
        if size(encode(candidate)) > budget:
            break
        compact = candidate
    return encode(compact) if size(encode(compact)) <= budget else "{}"
