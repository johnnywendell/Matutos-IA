# Arquitetura

`core.runtime.build_harness` compõe os serviços usados pelo núcleo. `build_cli` conecta a interface real aos mesmos serviços. `interfaces/entrypoint.py` resolve o modo, interpreta a CLI e chama a mesma composição. `RuntimePaths` em `core/paths.py` resolve configuração, dados, estado e cache. O setup usa recursos do wheel, prepara arquivos em uma área privada e valida com a mesma classe de configuração antes da publicação. Os comandos administrativos reaproveitam `interfaces/admin.py`. `Configuration` valida os arquivos de configuração. `Providers` seleciona uma instância por identificador e `Models` combina perfis, aliases, responsabilidades e um catálogo em memória. Cada perfil tem instruções, seleção de ferramentas e restrições de permissões. O SQLite continua isolando sessões e memória por agente.

`core/inference.py` define o contrato de chat, modelos, mensagens, chamadas e descrições de ferramentas. A mensagem contém papel e texto, com chamadas, imagens ou associação ao resultado quando aplicável. Cada chamada contém nome, argumentos JSON e o ID retornado pelo provedor quando existe. O diário grava chamadas e resultados na mesma ordem, incluindo os IDs de associação. Os adaptadores convertem o contrato para o protocolo de rede. Chat Completions usa IDs exigidos pelo protocolo, inclusive ao projetar histórico nativo antigo que não os fornecia. O adaptador extrai somente o conteúdo final e as chamadas.

`Agent` recebe a interface de inferência e coordena as rodadas. `ToolRegistry` mantém metadados, esquema, executor e disponibilidade. `Permissions` decide conforme a operação, o perfil e os mínimos obrigatórios. A CLI interpreta comandos administrativos e usa o mesmo registro para operações expostas ao modelo. Um transporte futuro, como MCP, pode reutilizar o registro com as mesmas verificações.

1. O agente inclui o texto do usuário e as ferramentas do perfil na requisição.
2. Recebidas chamadas, preserva a mensagem original do assistente e reserva um resultado para cada chamada.
3. O registro valida o schema, prepara os argumentos e consulta a autorização independente antes de executar.
4. A execução sequencial retorna dados ou falhas à API, inclusive quando chamadas vêm no mesmo lote.
5. O agente encerra com a resposta final ou apresenta uma falha local ao atingir um limite. Chamadas idênticas no mesmo turno recebem uma rejeição. Há um limite adicional de oito chamadas por rodada.

`Context` compõe a janela enviada ao modelo a partir das instruções, schemas, memórias, resumo e turnos recentes, preservando a ordem dos pares de chamadas e resultados. Resultados extensos de turnos anteriores são projetados antes de decidir se o turno cabe. O histórico integral permanece no banco. Os limites reservam espaço de geração e usam bytes por token como estimativa, com margem e ajuste conservador pela telemetria do provedor. Memórias e resumo entram como dados JSON no conteúdo do usuário. O turno atual tem prioridade e falha com mensagem quando a entrada essencial excede o limite. Resultados extensos podem receber no contexto um marcador de redução, enquanto a sessão guarda o resultado integral sujeito à filtragem de segredos.

`SessionManager` coordena a sessão ativa e o `TurnJournal`. Os repositórios em `storage/` executam SQL parametrizado por agente e usam transações para lotes e resultados. A infraestrutura abre conexões de curta duração, habilita chaves estrangeiras, WAL e espera de 5 segundos. O schema usa versão incremental e associa mensagens, execuções e métricas ao turno por chaves estrangeiras. O registro preserva a ordem e os dados de inferência necessários à retomada. O lock cooperativo por banco serializa turnos, retomadas e alterações do ciclo de vida da sessão entre instâncias do Harness.

`Summarizer` usa uma requisição separada, sem ferramentas, para resumir turnos antigos completos. Resumos têm versão e intervalo por ID de turno. Os IDs representam o intervalo das mensagens, cujas ordens continuam disponíveis. A sumarização mantém dois turnos recentes, reaproveita o resumo anterior e usa um intervalo de novas conversas após falhas. Requisições, inclusive as de resumo, registram métricas disponibilizadas pela API e tempos medidos pelo Harness.

`MemoryManager` e seu repositório tratam a memória como informação selecionada separadamente da sessão. A busca usa funções textuais parametrizadas com casefold Unicode, por portabilidade e para preservar busca por trechos. FTS5 é uma opção futura se o volume tornar a varredura custosa. A recuperação automática limita termos, resultados e bytes. Ordena por correspondência dos termos, importância e atualização. A origem aponta para a sessão e a mensagem de autorização quando disponíveis.

`ToolRegistry` mantém a lista segura de funções Python e valida argumentos. `Permissions` combina política padrão, risco e restrições do perfil. `tools/` implementa as funções do sistema, desktop e terminal. `core/logger.py` grava eventos com rotação em `logs/runtime.log`. No modo de diagnóstico, as rodadas, contagens e tipos de erros ficam disponíveis sem gravar conteúdo.

## Skills e interfaces

No MVP 0.4.3, a composição criava configurações, registro, agente e callbacks do terminal juntos. No MVP 0.5, a CLI entrega um pedido a `Agent.interact`, que emite eventos e retorna uma resposta estruturada. O mesmo loop monta contexto, solicita inferência, passa chamadas ao registro e atualiza o diário. A CLI formata a resposta e é responsável pela interação humana.

O registro conhece as operações e consulta o catálogo, as regras de habilitação, o agente e a disponibilidade. Ao executar, repete os filtros, valida e prepara os argumentos, consulta `Permissions` e grava a decisão antes de chamar o serviço. Uma confirmação usa o callback vinculado ao turno. As implementações continuam em `tools/` e nos serviços de domínio, com as fronteiras existentes para rede, Linux e persistência. Consulte [Skills](SKILLS.md) e [Interfaces](INTERFACES.md).

## Ambiente Linux

`environment/` consulta o sistema operacional, CPU, cgroups, memória, DRM/PCI, armazenamento e a sessão gráfica. O catálogo XDG resolve finalidades configuradas pelo operador. `core/process.py` compartilha a captura limitada de subprocessos entre sondagens locais e o terminal autorizado. Sondagens usam comandos fixos, opcionais e de leitura. Aberturas gráficas usam vetores de argumentos e os lançadores do sistema.

A composição em `core/runtime.py` entrega disponibilidade dinâmica ao mesmo Tool Registry que valida e executa ferramentas. As categorias são agrupadas por Skill em `core/skills.py`. O registro combina o estado da Skill, os filtros granulares e o agente, e `Permissions` decide cada execução. O cache de dados estáticos é lazy e invalidável. O diagnóstico administrativo roda sem inferência. As ferramentas do modelo recebem apenas o componente solicitado, com detalhes administrativos locais fora do schema. Os adaptadores de inferência continuam independentes do hardware local.

## Internet

`WebService` coordena o orçamento do turno, pesquisa, fontes, leitor, navegador, downloads, visão e exportação. Os adaptadores de pesquisa e a rede HTTP são independentes. O navegador consulta a política de destinos para operações explícitas das ferramentas. O `ElementRegistry` mantém referências temporárias a elementos inspecionados e verifica novamente antes de executar.

`WebSelection` acrescenta as capacidades autorizadas ao perfil conforme o turno. O Agent Loop preserva o registro de chamadas e mantém as ferramentas locais ao selecionar capacidades web. A migração 2 armazena referências públicas, downloads e métricas operacionais por sessão com as mesmas chaves de escopo do SQLite. Capturas visuais seguem um caminho em memória, em requisição auxiliar sem ferramentas.

## Contexto e autorização em 0.3.1

A execução, o histórico e a projeção para o provedor têm representações distintas. O diário recebe o resultado completo sujeito à filtragem de persistência. O orçamento estima o custo das mensagens e schemas em bytes e reserva tokens para geração. A projeção preserva dados úteis e IDs de fonte, reduz resultados acumulados quando falta espaço e pode finalizar numa chamada sem ferramentas. Lotes de chamadas persistidos mantêm seus resultados na ordem original. A finalização não repete operações já executadas.

As políticas configuradas, o perfil, os mínimos obrigatórios e a avaliação do turno se combinam em `Permissions`. Consultas agrupadas compartilham uma decisão para os termos revisados. O repositório de fontes mantém trechos públicos com validade e capacidade limitadas por sessão, usando a estrutura SQLite existente.

## Contexto operacional em 0.3.2

`WebService` sincroniza o estado da sessão e o navegador real. `WebSelection` identifica intenções e prepara as etapas frequentes. O `Agent` executa essas etapas pelo mesmo registro, autorização, diário e limites do loop de modelo. O contexto operacional é pequeno e pode acompanhar turnos públicos sem incluir histórico ou memórias. [Contexto operacional](OPERATIONAL_CONTEXT.md)

## Navegação nativa em 0.3.6

`browser/service.py` controla abas, contextos, locators, navegação, interação e captura via Playwright. `browser/elements.py` reúne a projeção de controles e suas referências revalidadas. O serviço valida destinos explícitos com a política de rede, sem usar o cliente HTTP para transportar conteúdo do navegador.

A pesquisa pública e o leitor HTTP continuam independentes do navegador. CLI e agente compartilham o registro, as políticas e o serviço. O Chromium processa suas conexões nativas e mantém o armazenamento no contexto escolhido. A opção local de aceite e os limites estão no guia de [segurança](SECURITY.md).


Sob pressão, o loop pode abreviar descrições e priorizar schemas de categorias já selecionadas ou chamadas, com as mesmas regras de disponibilidade e validação. A recuperação pelo `pesquisar_historico` aceita `escopo=sessao_atual` para consultar registros da sessão, inclusive resultados de ferramentas, sob a mesma autorização da operação. `/clear` delimita as entradas recuperáveis pelo modelo. A troca de modelo recalcula a janela com as métricas daquele perfil e preserva a sessão e o estado do navegador.

## Interface de voz

`voice/audio.py` captura PCM em memória e delimita a fala. `voice/stt.py` define o reconhecedor e a transcrição estruturada. `voice/interaction.py` prepara um `InteractionRequest` e continua a sequência de eventos no turno executado por `Agent.interact`. `interfaces/voice_cli.py` apresenta os estados, a revisão e os diagnósticos. Texto e voz usam o runtime, o registro, a confirmação e a sessão existentes. Veja [Voz](VOICE.md) e [Interfaces](INTERFACES.md).

No MVP 0.6.1, `voice/settings.py` concentra catálogo, seleção e preferências. O filtro posterior Silero e a avaliação dos sinais acústicos e dos segmentos ficam no reconhecedor. O controle de revisão em `voice/interaction.py` precede a construção do pedido. `voice/benchmark.py` reutiliza áudio e STT fora do runtime do agente e só grava WAV em modo de corpus acionado pelo operador. A captura e o resultado estruturado podem ser reaproveitados por outras interfaces.

## Interface desktop

`interfaces/gui/application.py` inicia Qt sob demanda. `controller.py` mantém um worker proprietário do runtime, das operações de sessão e dos recursos de voz e navegador. CLI e GUI usam `core.conversation.Conversation` para seleção e geração de modelo, retomada e alteração de sessão. O worker invoca `Agent.interact` e usa eventos para atualizar a janela. O diário SQLite e suas conexões de vida curta continuam sob os serviços existentes. A apresentação só recebe dados e decisões correlacionadas. Consulte [contratos de interação](INTERFACES.md) e [operação da GUI](GUI.md).


## Central administrativa

A central Qt solicita dados e operações ao mesmo worker que possui o runtime. O catálogo usa o `ToolRegistry`, a disponibilidade do ambiente e `Permissions`. A leitura do catálogo não inicia modelos nem navegadores. Consultas explícitas de provedores e o teste de microfone são operações independentes.

`core.config_management` prepara documentos validados sobre uma cópia privada, compara a revisão lida e usa a publicação atômica e o backup do instalador. Skills, ferramentas e permissões atualizam as regras em uso entre turnos. Alterações de perfil, provedor e limites estruturais entram em vigor ao reiniciar a GUI. A CLI pode carregar a configuração publicada com `/config reload`.

Os registros de sessão, mensagens e memórias permanecem nos repositórios compartilhados. O gerenciador pode titular uma sessão recém-criada na primeira mensagem. As respostas renderizadas ocupam quadros próprios no documento Qt e mantêm o Markdown de origem disponível para cópia.
