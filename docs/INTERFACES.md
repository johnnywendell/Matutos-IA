# Interfaces de interação

`core/interaction.py` define o contrato compartilhado pela CLI e pela GUI. `Agent.interact(request, model, events=..., confirm=...)` executa um turno síncrono. `core.runtime.build_harness` compõe o agente e seus serviços e pode ser chamado pelo código hospedeiro sem iniciar a CLI. A interface seleciona o agente, o modelo e a sessão por meio dos serviços locais. A CLI mantém seus comandos administrativos.

## Pedido e resposta

`InteractionRequest` recebe texto, ID de solicitação, sessão opcional, agente opcional, origem e um `threading.Event` de cancelamento. Quando informados, sessão e agente devem corresponder aos selecionados. A origem serve para correlação operacional. Alternativas de modelo e geração continuam usando `Model`. A análise visual continua sendo uma operação auxiliar estruturada das ferramentas web.

`InteractionResponse` tem ID, sessão, estado, texto, resultados rotulados pelo ID da ferramenta, referências consultadas, descritores de arquivos gerados, métricas, erro e motivo de cancelamento. O histórico, as execuções e as métricas continuam no diário existente. A interface decide como apresentar texto e dados, inclusive quais partes são apropriadas para fala.

## Eventos

Cada evento traz ID de solicitação e sessão, tipo, sequência, horário UTC, estado e dados específicos. O callback roda na thread que executa o turno.

| Evento | Estado |
| --- | --- |
| `request_started`, `inference_started`, `tool_requested` | `processing` |
| `permission_requested` | `awaiting_permission` |
| `permission_resolved` | Retoma o estado anterior |
| `tool_started` | `executing_tool` |
| `tool_finished` | `processing`, com resultado da tentativa mesmo em caso de bloqueio |
| `response_completed`, `request_cancelled`, `request_failed` | `completed`, `cancelled` ou `failed` |

Eventos trazem os resultados de ferramenta filtrados pelas heurísticas de privacidade existentes. Eventos de autorização trazem o identificador da decisão e o tipo de operação. Os argumentos revisáveis são entregues ao callback de confirmação. Callbacks são locais e confiáveis. Uma falha comum do observador é registrada pelo tipo e o turno continua. Recusas de escopo e ocupação retornam falha estruturada antes de abrir o turno.

## Confirmação

A política combina a operação, a configuração global, a restrição do agente e o mínimo obrigatório. Quando o resultado exige confirmação, é entregue um `PermissionRequest` com IDs de correlação, operação, risco quando declarado e cópia dos argumentos preparados. A interface devolve `Decision.APPROVE`, `REFUSE`, `CANCEL` ou `EXPIRE`. O adaptador da CLI só aprova com a resposta humana `s`. A decisão vale para aquela chamada síncrona e os argumentos apresentados. Uma interface sem confirmação recusa por padrão. A GUI usa um prazo de 120 s e retorna `EXPIRE` quando ele termina. Fechar o diálogo devolve recusa.

## Cancelamento e execução

A interface pode sinalizar cancelamento antes de iniciar, durante a confirmação ou entre etapas. Após o retorno de uma inferência ou ferramenta bloqueante, o turno verifica o sinal antes de continuar. Uma operação que terminou mantém o resultado. Uma interrupção durante execução pode deixar o efeito externo desconhecido. O diário preserva essa ocorrência e o Harness exige nova confirmação para ações posteriores naquela sessão. A CLI usa Ctrl+C. Cancelar um turno não gerencia o processo Ollama nem solicita descarga de modelo.

Há um turno ativo por instância de agente. O mesmo ID de solicitação pode estar ativo uma vez por processo. O lock do SQLite existente serializa turnos e operações de sessão entre instâncias no mesmo banco. Na GUI, um QThread possui o runtime e emite sinais Qt para a janela. Uma condição sincronizada entrega decisões de autorização e revisão diretamente ao worker, vinculadas ao turno e ao identificador do diálogo. O cancelamento seta o evento do pedido e acorda o worker. Sessão ativa, configuração, cache de ambiente e navegador devem permanecer sob o mesmo proprietário. Playwright deve ser usado e fechado na thread que abriu seu contexto. Mudanças administrativas devem acontecer entre turnos.

Os provedores atuais entregam respostas completas. O envelope de eventos pode carregar futuramente um `response_delta` real com conteúdo incremental. A implementação futura deve consumir a geração no mesmo loop, acumular argumentos completos antes de validar chamadas e preservar métricas, erros e cancelamento. O texto revisado do STT segue pelo mesmo contrato com origem `voice`. Consulte [interface gráfica](GUI.md).


Em `/verbose on`, `tool_requested` identifica a chamada e os argumentos, `tool_started` inclui a validação, os argumentos preparados e a autorização, `tool_finished` inclui o resultado original e a duração, e `inference_started` expõe as últimas projeções e marcadores de compactação. Quando houver confirmação, `permission_resolved` identifica sua decisão. Os eventos aplicam a filtragem de segredos existente. A CLI resume a apresentação de payloads acima do limite. Em sessões persistentes, `/history ID_DO_TURNO` permite consultar o registro original daquele turno.

Para abertura de desktop, o resultado pode trazer `solicitacao_enviada`, `processo_iniciado` ou `falha` em `estado`, com `janela_verificada=false`. Em documentos, o ID acompanha o arquivo verificado e é a referência para `ler_pdf`. Recusa e falha podem encerrar a interação com resultados das etapas que já terminaram.

## Origem de voz

O adaptador prepara um pedido de origem `voice` com o ID da sessão e do agente ativos. Captura, STT, revisão e cancelamento emitem `InteractionEvent`. O observador recebe a sequência contínua ao encaminhar o pedido revisado para `Agent.interact`. Eventos administrativos carregam métricas e estados. A interface revisa o texto usando `Transcription` e continua apresentando `PermissionRequest` pelo mecanismo existente.


## Administração na GUI

O controlador enfileira trabalhos de catálogo, edição, memória e diagnóstico para o QThread. O método `run()` mantém uma única chamada Python ativa durante a vida do runtime. Assim o dispatcher síncrono do Playwright pode manter seu loop asyncio entre trabalhos. No fechamento, a GUI recusa novos pedidos e cancela o pedido ativo, acordando também uma decisão pendente. O worker conclui o trabalho ativo, libera STT, contexto, navegador e driver, e salva as preferências da janela. As conexões SQLite são fechadas no escopo de cada operação. A GUI aguarda a saída do QThread antes de aceitar o fechamento. A interface mantém a revisão e a confirmação visual, e o worker mantém a cópia dos documentos lidos e rejeita conflitos de configuração. Catálogos, configurações preparadas e resultados administrativos não entram no contexto de inferência.

O teste de microfone usa `voice.interaction.listen` com o mesmo reconhecedor e captura da conversa. Seu callback devolve o resultado à central de voz e encerra a preparação do pedido antes de entrar em `Agent.interact`. A apresentação inclui métricas do áudio e do processamento.
