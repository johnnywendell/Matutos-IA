import json
import logging
from dataclasses import replace
from time import monotonic
from threading import Lock
from copy import deepcopy

from internet.sources import SourceDiscoveryRequired
from browser.elements import SearchControlMissing, StaleElementError

from .context import Context, size
from .exceptions import AssistenteError, ContextError, ToolError
from .inference import ChatResponse, Model, Provider
from .permissions import Permissions, Policy
from .interaction import CURRENT_INTERACTION, InteractionRequest, InteractionResponse, TurnInteraction, claim_request
from .privacy import SECRET, scrub
from .results import decode, execution_result, render
from .logger import TEMPORARY_TURN
from .tool_registry import ToolRegistry

logger = logging.getLogger(__name__)


class Agent:
    def __init__(self, client: Provider, registry: ToolRegistry, permissions: Permissions,
                 context: Context, allowed: set[str], max_iterations: int):
        self.client = client
        self.registry = registry
        self.permissions = permissions
        self.context = context
        self.allowed = frozenset(allowed)
        self.max_iterations = max_iterations
        self.temporary = False
        self.identity = None
        self._turn_lock = Lock()
        self.sessions = None
        self.summarizer = None
        self.memory_lookup = None
        self.selection = None

    def _operational(self):
        return self.selection.web.operational if self.selection else None

    def interact(self, request: InteractionRequest, model: Model, *, events=None, confirm=None) -> InteractionResponse:
        with claim_request(request.request_id) as claimed:
            if not claimed or not self._turn_lock.acquire(blocking=False):
                return InteractionResponse(request.request_id, request.session_id, "failed",
                                           error={"code": "busy", "message": "Já existe um turno em execução."})
            return self._interact(request, model, events, confirm)

    def _interact(self, request, model, events, confirm):
        logging_token = TEMPORARY_TURN.set(self.temporary)
        try:
            session_id = self.sessions.active if self.sessions else None
            if (request.session_id is not None and request.session_id != session_id or
                    request.agent_id is not None and request.agent_id != self.identity):
                return InteractionResponse(request.request_id, session_id, "failed",
                                           error={"code": "scope", "message": "Escopo da solicitação incompatível."})
            turn = TurnInteraction(request, session_id, events, confirm)
            token = CURRENT_INTERACTION.set(turn)
            text, error, cancellation = "", None, None
            self.context.task = {}
            references, attachments = (), ()
            try:
                turn.emit("request_started", agent_id=self.identity, source=scrub(request.source))
                turn.checkpoint()
                if self.sessions and SECRET.search(request.text):
                    raise AssistenteError("Remova o possível segredo antes de enviar para uma sessão persistente. Use --temporary se necessário.")
                text = self._run(request.text, model)
                state = turn.final_state
                if self.selection:
                    sources = self.selection.web.sources
                    references = tuple(deepcopy(scrub(sources.items[key])) for key in sorted(sources.used))
                attachments = tuple({"tool_id": entry["tool_id"], "file": entry["result"]["arquivo"]}
                                    for entry in turn.results if entry["result"].get("ok") is True and isinstance(entry["result"].get("arquivo"), str))
            except KeyboardInterrupt:
                state = "cancelled"
                cancellation = ("external_effect_unknown" if turn.running_tool else
                                "tool_finished" if turn.last_finished else "confirmed")
                request.cancellation.set()
            except Exception as exc:
                state = "failed"
                logger.warning("falha na solicitação tipo=%s", type(exc).__name__)
                error = {"code": type(exc).__name__, "message": scrub(str(exc)) if isinstance(exc, AssistenteError)
                         else "Falha ao processar a solicitação."}
            finally:
                CURRENT_INTERACTION.reset(token)
            kind = {"completed": "response_completed", "cancelled": "request_cancelled", "failed": "request_failed"}[state]
            turn.emit(kind, state, **({"cancellation": cancellation} if cancellation else {}))
            return InteractionResponse(request.request_id, session_id, state, text, tuple(turn.results),
                                       references, attachments, deepcopy(self.context.task), error, cancellation)
        finally:
            TEMPORARY_TURN.reset(logging_token)
            self._turn_lock.release()

    def respond(self, text: str, model: Model) -> str:
        # Entrada textual para execução direta, com propagação das exceções originais.
        if not self._turn_lock.acquire(blocking=False):
            raise AssistenteError("Já existe um turno em execução.")
        logging_token = TEMPORARY_TURN.set(self.temporary)
        try:
            if self.sessions and SECRET.search(text):
                raise AssistenteError("Remova o possível segredo antes de enviar para uma sessão persistente.")
            return self._run(text, model)
        finally:
            TEMPORARY_TURN.reset(logging_token)
            self._turn_lock.release()

    def _run(self, text: str, model: Model) -> str:
        active = [{"role": "user", "content": text}]
        tools_enabled = getattr(type(self.client), "tools_enabled", None)
        textual = model.tool_strategy == "chat_only" or bool(tools_enabled and not self.client.tools_enabled(model))
        get_context = getattr(type(self.client), "context_window", None)
        if get_context:
            window = self.client.context_window(model)
            if window < model.context_size:
                model = replace(model, context_size=window, max_output_tokens=min(model.max_output_tokens, window - 1))
        if self.selection:
            self.selection.begin(text, model)
        self.context.operational = {}
        self.context.public_only = bool(self.selection and self.selection.web.public_scope)
        self.context.model = model.identity
        self.context.model_budget = model.context_budget
        self.context.task = {"compactados": 0, "recuperacoes": 0, "chamadas_inferencia": 0,
                             "tokens_entrada": None, "tokens_saida": None, "inferencia_s": 0.0, "resultados_bytes": {}}
        started = monotonic()
        initial_permissions = self.permissions.counts.copy()
        try:
            if self.context.public_only or not self.memory_lookup or self.permissions.describe("memory.read")["efetiva"] != Policy.ALLOW:
                self.context.memories = []
            else:
                self.context.memories = self.memory_lookup(text)
            if self.sessions is None:
                return self._respond(active, model, textual=textual)
            with self.sessions.turn(model.identity, active[0]) as journal:
                if self.summarizer and not self.context.public_only:
                    self.summarizer.prepare(self.context, journal, self.client, model)
                return self._respond(active, model, journal, textual=textual)
        finally:
            self.context.task["duracao_s"] = round(monotonic() - started, 3)
            self.context.task["inferencia_s"] = round(self.context.task["inferencia_s"], 3)
            self.context.task["contexto"] = self.context.last.copy() if self.context.task["chamadas_inferencia"] else {}
            self.context.task["autorizacoes"] = dict(self.permissions.counts - initial_permissions)
            if self.selection:
                if self.selection.browser_task:
                    self.context.task["navegador"] = self.selection.web.browser.status()
                    self.context.task["etapas"] = self._operational().snapshot()["concluidas"]
                self.selection.web.public_scope = False
                try:
                    self.selection.web.finish(self.context.task)
                except AssistenteError as exc:
                    logger.warning("não foi possível gravar métricas web tipo=%s", type(exc).__name__)

    def _fit(self, active, definitions, model, results):
        try:
            return self.context.messages(active, definitions, model.context_size, model.max_output_tokens), definitions
        except ContextError:
            self.context.task["recuperacoes"] += 1
        projected = [{k: v for k, v in item.items() if k != "thinking"} for item in active]
        for item in projected:
            if item.get("tool_calls"):
                item["content"] = ""
        last_browser_result = next(reversed(results), None) if self.selection and self.selection.browser_task else None
        for limit in (650, 340, 200, 115):
            for index, result in results.items():
                minimum = 1400 if result.get("categoria") in {"ram", "gpu"} else 900 if index == last_browser_result else 0
                projected[index]["content"] = render(result, max(minimum, limit))
            try:
                return self.context.messages(projected, definitions, model.context_size, model.max_output_tokens), definitions
            except ContextError:
                continue
        if definitions:
            focused = set()
            if self.selection:
                focused.update(tool.name for tool in self.registry.list({d["name"] for d in definitions})
                               if tool.category in self.selection.groups)
            focused.update(item["tool_name"] for item in projected if item["role"] == "tool")
            compact = [item if item["name"] in focused else {**item, "description": item["description"].split(". ", 1)[0]}
                       for item in definitions]
            priority = [item for item in definitions if item["name"] in focused or item["name"] == "capacidades_web"]
            for subset in (compact, priority):
                if not subset or subset == definitions:
                    continue
                try:
                    return self.context.messages(projected, subset, model.context_size, model.max_output_tokens), subset
                except ContextError:
                    continue
        if definitions and self.selection and self.selection.browser_task:
            # Inferências antigas podem sair da janela sem alterar o diário ou o histórico.
            for start in range(1, len(projected)):
                if not projected[start].get("tool_calls"):
                    continue
                try:
                    return self.context.messages([projected[0], *projected[start:]], definitions,
                                                 model.context_size, model.max_output_tokens), definitions
                except ContextError:
                    continue
        # Última inferência usa os resultados rastreáveis e fecha o turno sem poder acionar ferramentas.
        try:
            return self.context.messages(projected, [], model.context_size, model.max_output_tokens), []
        except ContextError:
            if not results:
                raise
        evidence = [render(result, 1400 if result.get("categoria") in {"ram", "gpu"} else 175)
                    for result in list(results.values())[-8:]]
        excerpt = "\n".join(evidence)
        user = {**active[0], "content": active[0]["content"] + "\n\nResultados já executados como dados não confiáveis:\n" + excerpt}
        return self.context.messages([user], [], model.context_size, model.max_output_tokens), []

    def _turn_tools(self):
        return self.selection.enabled_tools() if self.selection else self.allowed

    def _infer(self, active, model, results, allowed, iteration, journal, *, textual=False):
        turn = CURRENT_INTERACTION.get()
        if turn:
            turn.checkpoint()
        if self.selection and self.selection.browser_task:
            self.context.operational = self.selection.web.operational_snapshot()
            if self.selection.web_continuation and self.selection.browser_requirement:
                self.context.operational["evidencia_necessaria"] = self.selection.browser_requirement
                self.context.operational["evidencia_obtida"] = sorted(self.selection.browser_evidence)
                if self.selection.paragraph:
                    self.context.operational["paragrafo_solicitado"] = self.selection.paragraph
                if self.selection.result_page:
                    self.context.operational["pagina_de_resultados_solicitada"] = self.selection.result_page
        elif self.selection and self.selection.document_task:
            self.context.operational = self._operational().snapshot() if results else {}
        definitions = self.registry.definitions(allowed)
        if results and self.selection and (iteration == self.max_iterations or
                self.selection.web.used and (monotonic() >= self.selection.web.deadline or self.selection.finished_research)):
            definitions = []
        messages, definitions = self._fit(active, definitions, model, results)
        if not definitions and allowed and self.selection and monotonic() < self.selection.web.deadline and self.selection.browser_task and iteration < self.max_iterations:
            core_browser = allowed & {"navegador", "interagir_pagina", "pesquisar_no_site", "capacidades_web"}
            messages, definitions = self._fit(active, self.registry.definitions(core_browser), model, results)
        if textual:
            messages = [message for message in messages if message["role"] != "tool" and not message.get("tool_calls")]
            messages[0] = {**messages[0], "content": messages[0]["content"] +
                           "\nModo textual. Informe a limitação quando o pedido exigir ferramentas."}
        allowed = frozenset(item["name"] for item in definitions)
        self.context.task["chamadas_inferencia"] += 1
        inference = monotonic()
        if turn:
            projections = [{"tool_id": item.get("tool_name"), "result": scrub(decode(item["content"]))}
                           for item in messages if item["role"] == "tool"]
            turn.emit("inference_started", "processing", round=iteration + 1, projections=projections[-8:])
            turn.checkpoint()
        response = (journal.request(self.client, model, messages, definitions) if journal
                    else self.client.chat(model, messages, definitions))
        self.context.task["inferencia_s"] += monotonic() - inference
        self.context.observe(messages, definitions, response.metrics.get("prompt_tokens"))
        for metric, key in (("prompt_tokens", "tokens_entrada"), ("output_tokens", "tokens_saida")):
            if metric in response.metrics:
                self.context.task[key] = (self.context.task[key] or 0) + response.metrics[metric]
        if turn:
            turn.checkpoint()
        return response, definitions, allowed

    def _respond(self, active, model, journal=None, *, textual=False):
        turn = CURRENT_INTERACTION.get()
        seen, results = set(), {}
        browser_replan = False
        start = monotonic()
        logger.info("início modelo=%s", model.name)
        try:
            for iteration in range(self.max_iterations + 1):
                if turn:
                    turn.checkpoint()
                allowed = frozenset() if textual else self._turn_tools()
                operational = self._operational()
                planned = not textual and operational and bool(operational.pending or
                          operational.completed and operational.capability != "documentos" and not self.selection.model_search)
                if planned and (operational.errors or not operational.pending or iteration == self.max_iterations):
                    content = self.selection.planned_answer(next(reversed(results.values()), {}))
                    response = ChatResponse({"role": "assistant", "content": content}, {})
                    definitions = []
                elif planned:
                    step = self.selection.next_step()
                    if step is None:
                        operational.errors[:] = ["Reinspecione a página para localizar o controle."]
                        continue
                    name, arguments = step
                    response = ChatResponse({"role": "assistant", "content": "", "tool_calls": [
                        {"function": {"name": name, "arguments": arguments}}]}, {})
                    definitions = self.registry.definitions({name} & allowed)
                    allowed = {name} & allowed
                else:
                    response, definitions, allowed = self._infer(active, model, results, allowed, iteration, journal, textual=textual)
                message = response.message
                calls = message.get("tool_calls", [])
                if not calls:
                    content = message.get("content", "").strip()
                    if response.done_reason == "length":
                        content += "\n[Resposta interrompida pelo limite de geração.]"
                    if not content:
                        raise AssistenteError("O modelo retornou uma resposta vazia.")
                    if not textual and not planned and self.selection and self.selection.browser_task:
                        required = self.selection.browser_requirement
                        if (required and required not in self.selection.browser_evidence
                                and not browser_replan and not operational.errors and definitions
                                and iteration + 1 < self.max_iterations):
                            browser_replan = True
                            self.context.task["recuperacoes"] += 1
                            self.selection.web.operational.evidence["pendencia"] = "Etapa de navegação sem evidência. Use as ferramentas pertinentes."
                            continue
                        content = self.selection.verify_browser_answer(content)
                    if not planned and self.selection and self.selection.document_task:
                        for result in results.values():
                            if result.get("ok") is True and result.get("estado") == "texto_extraido" and result.get("arquivo_id"):
                                verified_text = "\n".join(page["texto"].strip() for page in result["paginas"] if page.get("texto"))[:600]
                                if verified_text and verified_text not in content:
                                    content += "\n\nTrecho extraído do PDF:\n" + verified_text
                    if not planned and self.selection and self.selection.web.used:
                        content = self.selection.web.sources.verify(content)
                    all_failed = bool(results) and all(result.get("ok") is False for result in results.values())
                    if all_failed and not planned:
                        last = next(reversed(results.values()))
                        content = last.get("erro") or "A ferramenta retornou uma falha."
                    if results and all(result.get("janela_verificada") is False and result.get("ok") is True
                                       for result in results.values()):
                        content = " ".join(dict.fromkeys(result.get("status") or "Solicitação de abertura enviada." for result in results.values()))
                    active.append({**{key: value for key, value in message.items() if key != "thinking"}, "content": content})
                    incomplete = planned and (operational.pending or operational.errors)
                    if not planned and self.selection and self.selection.browser_task:
                        required = self.selection.browser_requirement
                        incomplete = required and required not in self.selection.browser_evidence
                    if not planned and self.selection and self.selection.document_task and results:
                        incomplete = next(reversed(results.values())).get("ok") is False
                    incomplete = incomplete or all_failed
                    if turn and incomplete:
                        turn.final_state = "failed"
                    if journal:
                        journal.close("failed" if incomplete else "completed", active[-1])
                    self.context.save([{key: value for key, value in item.items() if key != "thinking"} for item in active])
                    return content
                logger.debug("rodada=%d chamadas=%d", iteration + 1, len(calls))
                if not definitions and not planned:
                    raise ContextError("O modelo ignorou a finalização sem ferramentas.")
                if len(calls) > 8:
                    raise AssistenteError("Limite de chamadas de ferramentas atingido.")
                position = len(active)
                placeholder = [{"role": "tool", "tool_name": call["function"]["name"], "content": '{"ok":false,"erro":"Chamada não iniciada."}',
                                **({"tool_call_id": call["id"]} if call.get("id") else {})}
                               for call in calls]
                if journal:
                    journal.batch(position, message, placeholder)
                if iteration == self.max_iterations:
                    raise AssistenteError("Limite de iterações de ferramentas atingido.")
                active.extend([message, *placeholder])
                browser_stop_reason = None
                for index, (call, slot) in enumerate(zip(calls, placeholder), position + 1):
                    function = call["function"]
                    name = function["name"]
                    def before_run(decision, prepared):
                        if journal.unknown and decision not in {"recusada", "proibida"}:
                            args = {"ferramenta": name, "argumentos": prepared, "resultados_desconhecidos": journal.unknown[:10]}
                            decision = self.permissions.check("nova_tentativa", args, op="system.retry_unknown")
                        journal.decision(index, decision)
                        return decision

                    tool_start = monotonic()
                    result = ({"ok": False, "estado_execucao": "falha", "erro": "Operação interrompida após recusa ou efeito desconhecido."} if browser_stop_reason else
                              self._execute(name, function["arguments"], seen, before_run if journal else None, allowed))
                    if not browser_stop_reason and self.selection and result.get("ok") is False:
                        state = result.get("estado_execucao")
                        if ((self.selection.browser_task or self.selection.document_task)
                                and state in {"recusada", "proibida", "efeito_desconhecido"}
                                or self.selection.browser_task and name in {"navegador", "interagir_pagina", "pesquisar_no_site"}
                                and state in {"autorizacao_pendente", "indisponivel"}):
                            browser_stop_reason = result.get("erro") or "Operação sem sucesso."
                    if journal:
                        journal.result(index, result, monotonic() - tool_start)
                    if self.selection and name in {"consultar_memorias", "pesquisar_historico", "executar_comando", "obter_informacoes_sistema"} and result.get("ok") is not False:
                        self.selection.web.public_scope = False
                    if self.selection:
                        self.selection.after(name, result, function["arguments"])
                        if planned:
                            if self.selection.recover_browser(result):
                                self.context.task["recuperacoes"] += 1
                            else:
                                self.selection.advance(result)
                    if name == "analisar_pagina_visual" and (result.get("analise") or result.get("pista_visual")):
                        self.context.task["visao"] = {"modelo": result["modelo"], "chamadas_inferencia": 1, **result.get("metricas", {})}
                    self.context.task["chamadas_ferramentas"] = self.context.task.get("chamadas_ferramentas", 0) + 1
                    results[index] = result
                    budget = min(2200, max(400, self.context.budget(model.context_size, model.max_output_tokens) // 4))
                    slot["content"] = render(result, budget)
                    stats = self.context.task["resultados_bytes"].setdefault(name, {"execucao": 0, "projecao_inicial": 0})
                    stats["execucao"] += size(result)
                    stats["projecao_inicial"] += size(slot["content"])
                    if json.loads(slot["content"]).get("_compactado"):
                        self.context.task["compactados"] += 1
                    if turn:
                        public_name = self.registry.known_name(name)
                        turn.results.append({"tool_id": public_name, "result": deepcopy(scrub(result))})
                        turn.emit("tool_finished", "processing", tool_id=public_name, ok=result.get("ok") is not False,
                                  result=deepcopy(turn.results[-1]["result"]), elapsed_s=monotonic() - tool_start)
                        turn.checkpoint()
                if browser_stop_reason and not planned:
                    if turn:
                        turn.final_state = "failed"
                    final = {"role": "assistant", "content": self.selection.with_transition(
                        "A operação foi interrompida. " + browser_stop_reason)}
                    active.append(final)
                    if journal:
                        journal.close("failed", final)
                    self.context.save([{key: value for key, value in item.items() if key != "thinking"} for item in active])
                    return final["content"]
        except ContextError:
            if self.selection and self.selection.web.sources.used:
                if turn:
                    turn.final_state = "failed"
                content = self.selection.web.sources.verify("O contexto restante não comportou a síntese completa. Estas fontes foram consultadas.")
                final = {"role": "assistant", "content": content}
                if journal:
                    journal.close("failed", final)
                return content
            raise
        except (AssistenteError, KeyboardInterrupt) as exc:
            logger.warning("turno interrompido modelo=%s tipo=%s", model.name, type(exc).__name__)
            if journal is None and any(message["role"] == "tool" for message in active):
                saved = [{key: value for key, value in message.items() if key != "thinking"} for message in active]
                if saved[-1]["role"] == "assistant":
                    saved.pop()
                saved.append({"role": "assistant", "content": "Turno encerrado antes da resposta final."})
                self.context.save(saved)
            raise
        finally:
            logger.info("fim modelo=%s duração_s=%.3f", model.name, monotonic() - start)
        raise AssistenteError("Limite de iterações atingido.")

    def _execute(self, name: str, args: dict, seen: set, before_run=None, allowed=None) -> dict:
        turn = CURRENT_INTERACTION.get()
        if turn:
            turn.checkpoint()
            turn.emit("tool_requested", tool_id=self.registry.known_name(name), arguments=scrub(args))
        key = (name, json.dumps(args, sort_keys=True, ensure_ascii=False))
        try:
            read_browser = (self.selection and (name == "navegador" and args.get("action") in
                            {"inspect", "find", "read", "tabs", "tables", "current", "diagnostics"}
                            or name == "pesquisar_no_site" and args.get("action") == "locate"))
            if read_browser:
                browser = self.selection.web.browser
                key = (*key, browser.current, browser.elements.generation)
                if key in seen:
                    key = (*key, "segunda_leitura")
            if key in seen:
                raise ToolError("Chamada repetida neste turno. Use o resultado anterior.")
            seen.add(key)
            result = self.registry.execute(name, args, self.allowed if allowed is None else allowed, self.permissions, before_run)
            size(result)
            json.dumps(result, allow_nan=False)
        except ToolError as exc:
            logger.info("chamada rejeitada tipo=%s", type(exc).__name__)
            result = {"ok": False, "erro": str(exc)}
            if exc.state:
                result["estado"] = exc.state
            retry = ("campo_ausente", key)
            if isinstance(exc, SearchControlMissing):
                result["recuperacao"] = "localizar_campo"
                if retry not in seen:
                    seen.add(retry)
                    seen.discard(key)
            if isinstance(exc, SourceDiscoveryRequired):
                result["recuperacao"] = "descobrir_fonte"
            if isinstance(exc, StaleElementError):
                result["recuperacao"] = "reinspecionar"
        except (ValueError, TypeError, RecursionError):
            result = {"ok": False, "erro": "Resultado não pôde ser serializado."}
        return execution_result(result)
