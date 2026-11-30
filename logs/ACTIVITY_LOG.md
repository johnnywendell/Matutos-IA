# Histórico do assistente pessoal

## 2026-11-25 — Implementação do MVP 0.1

- Objetivo — desenvolver o Harness local com a API nativa do Ollama.
- Ações — inspecionados o projeto e o ambiente virtual existente; implementados cliente, registro, autorização, agente, contexto, CLI, ferramentas, configuração e documentação. O teste real identificou que o Dolphin recebia a solicitação sem diretório explícito; a ferramenta passou a fornecer a pasta validada.
- Resultado — 23 testes automatizados passaram e 2 integrações ficaram desativadas na execução padrão. Os dois testes de integração passaram com cada modelo local, incluindo consulta real de RAM combinada com abertura gráfica simulada.
- Pendências — validar as janelas reais em sessão KDE com autorização explícita. O sandbox exigiu execução aprovada fora dele para acessar a API local.

## 2026-11-25 — Implementação do MVP 0.2

- Objetivo — persistir sessões e memórias autorizadas, evoluir o contexto e registrar métricas de uso.
- Referência inicial — 23 testes do MVP 0.1 passaram, com 2 integrações opcionais desativadas.
- Ações — implementados SQLite com migração inicial, diário de turnos e ferramentas, busca, sumarização, recuperação de memórias, CLI, modo temporário, backup consistente e launcher no projeto.
- Resultado — 40 testes automatizados passaram, com 3 integrações desativadas na suíte padrão. As 3 integrações passaram no Ollama real com cada modelo. O teste de saída abrupta confirmou o estado desconhecido após um efeito simulado, sem repetição automática.
- Pendências — eventual instalação manual do launcher no PATH. O executável preexistente foi preservado.

## 2026-11-25 — MVP 0.3 de pesquisa e navegação

- Objetivo — adicionar pesquisa, leitura pública, navegador, documentos, visão e referências ao Harness.
- Referência — 40 testes passaram antes das mudanças, com 3 integrações desativadas na suíte padrão.
- Ações — implementados provedores DDGS, Wikimedia e GitHub, HTTP com IP validado, Chromium isolado, revisão de interações, arquivos, PDF, visão e migração SQLite 2. Instalados os pacotes no venv e a build Chromium em data/playwright.
- Resultado — 55 testes passaram e 10 integrações opcionais foram puladas na suíte padrão. Seis regressões Ollama, oito integrações do módulo web e a navegação visível na documentação de downloads passaram. A pesquisa aprofundada real extraiu três fontes. Em uma rodada anterior o DDGS não retornou resultados, motivando a inclusão de provedores alternativos.
- Pendências — fluxos autenticados, POST, uploads, destino de download escolhido em tempo de conversa e validação do Firefox. O launcher instalado pelo usuário foi preservado.

## 2026-11-25 — MVP 0.3.1

- Objetivo — eliminar estouros do contexto em pesquisas e centralizar permissões sem ampliar as restrições obrigatórias.
- Referência — 55 testes anteriores aprovados e 10 integrações opcionais desativadas. O teto do Harness era de 8.192 bytes para ambos os modelos independentemente de num_ctx. A projeção acumulava resultados no turno e a busca interna revisava cada consulta separadamente.
- Ações — implementados políticas por operação, escopo público por tarefa, compactação progressiva, recuperação por ID, cache, retenção de trechos, métricas e modos de pesquisa. A importação de Trafilatura deixou de emitir apenas o aviso de SOCKS, recurso que o extrator local não usa. Nenhuma dependência nova. O SHA-256 de config/models.json permaneceu idêntico.
- Resultado — 64 testes automatizados aprovados e 12 integrações opcionais desativadas na suíte padrão. Oito pesquisas A–D aprovadas na rodada final, em quatro turnos consecutivos por modelo, com 2 requisições ao Ollama e nenhuma confirmação em cada turno. A validação real de allow, ask e deny usou uma cópia temporária de permissões. O formulário controlado continuou protegido. HTTP, PDF e provedores alternativos passaram. O teste dedicado ao DDGS não retornou resultado em uma rodada. A ferramenta do Dolphin informou processo iniciado; a janela não foi inspecionada.

| Modelo | Caso | Duração em s | Tokens de entrada | Tokens de saída | Fontes lidas | Pico total de GPU em MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 9B | A | 17,4 | 1935 | 551 | 4 | 8326 |
| 9B | B | 6,3 | 2047 | 372 | 3 | 8340 |
| 9B | C | 13,8 | 1911 | 847 | 3 | 8340 |
| 9B | D | 19,1 | 1920 | 1197 | 3 | 8342 |
| 14B | A | 18,8 | 2011 | 315 | 2 | 10787 |
| 14B | B | 11,8 | 2075 | 251 | 3 | 10820 |
| 14B | C | 35,0 | 1974 | 763 | 3 | 10751 |
| 14B | D | 43,8 | 1938 | 1013 | 3 | 10741 |

- Comparação — em uma rodada intermediária, o cenário C no 14B usou 10 requisições, 15.047 tokens de entrada e 45,8 s. Na rodada final, após a finalização sem ferramentas quando a evidência era suficiente, usou 2 requisições, 1.974 tokens e 35,0 s. O tempo inclui rede e inferência, portanto não constitui benchmark controlado.
- Regressão final — 3 integrações Ollama passaram por modelo. A visão real com 9B, a leitura de PDF público e o bloqueio de envio do formulário em Chromium também passaram. `pip check` não registrou dependências quebradas.

## 2026-11-26 — MVP 0.3.2

- Objetivo — manter navegação entre mensagens, verificar tarefas compostas no Playwright e preservar as regras de pesquisa pública.
- Causas confirmadas — a seleção anterior ativava grupos de leitura ou pesquisa por palavras-chave e retirava o grupo ativo ao trocar de capacidade. O loop aceitava síntese sem evidência do objetivo. `abrir_site` só devolvia a aceitação do despacho do desktop. A resolução de destinos não tinha aliases. A política de interação tinha piso de confirmação inclusive para cliques documentais. A inspeção aplicava o limite antes de filtrar, omitia destinos de controles e a projeção estreita descartava metadados. O retorno visual podia ser ignorado pela síntese.
- Ações — implementados estado de sessão, etapas verificáveis, resolução por alias, pesquisa semântica, inspeção filtrada, autorização pública por operação, captura com fallback e releitura de PDF com integridade. Os testes públicos encontraram dois comportamentos adicionais. Uma inspeção em iframe do YouTube travava a coleta de elementos após o carregamento da página. A Wikipédia pode redirecionar uma pesquisa via formulário diretamente ao artigo de mesmo título. O primeiro fluxo passou a inspecionar o documento principal e o segundo valida origem, destino e título da correspondência exata.
- Resultado automatizado — 72 aprovados e 16 ignorados na suíte padrão. Com `BROWSER_INTEGRATION=1`, 77 aprovados e 11 ignorados. As fixtures confirmaram preparação de busca sem envio, continuidade sem histórico, troca e fechamento de abas, recusa sem requisição, navegação pública e download autorizado por link e fonte. O PDF alterado foi recusado na leitura pelo SHA-256.
- Cenários reais — validados nos perfis `qwen3.5:9b` e `qwen3:14b`, salvo H, cuja política foi exercitada diretamente com Chromium e páginas controladas. Os cenários A–D, F, G e I usam ferramentas determinísticas com zero inferência textual. O cenário E fez uma inferência em `qwen3.5:9b` com ambos os perfis. O cenário J usou os prompts A–C da regressão de 0.3.1. A configuração de `config/models.json` foi preservada e tem SHA-256 `9e3a344652654f4cb5c4486b4978c2c3d755467112a978f3af146fa8eee8e849`. O 9B usa `num_ctx=32768`, o 14B usa `num_ctx=16384` e ambos têm `num_predict=4096` e teto do Harness de 8192 bytes.

| Cenário | Evidência verificada | 9B em s | 14B em s |
| --- | --- | ---: | ---: |
| A | Sete mensagens na mesma sessão. Django preenchido, enviado e exibido. Após voltar, FastAPI apareceu em `https://www.python.org/search/?q=FastAPI&submit=`. Sete ferramentas e zero confirmações. | 8,33 | 7,23 |
| B | URL `https://www.youtube.com/results?search_query=jogos+MMORPG` e títulos dos vídeos retornados. Duas ferramentas e zero confirmações. | 6,13 | 7,00 |
| C | Wikipédia resolvida por nome e resultados na URL `https://pt.wikipedia.org/w/index.php?search=intelig%C3%AAncia+artificial&fulltext=1`. A variante por elementos chegou ao artigo `https://pt.wikipedia.org/wiki/Intelig%C3%AAncia_artificial`. Duas ferramentas e zero confirmações por variante. | 7,48 / 13,09 | 7,29 / 8,19 |
| D | Cinco ferramentas e zero confirmações. URL `https://docs.python.org/3/tutorial/index.html` e título `The Python Tutorial — Python 3.15.2 documentation`. | 9,51 | 14,26 |
| E | Captura da página inicial de Python.org descrita com 1.316 tokens de entrada e 480 de saída em ambos os casos. Uma ferramenta e zero confirmações após abrir a página. | 9,89 | 6,67 |
| F | Valor real `carro` inspecionado sem envio e busca seguinte por `IA` confirmada na URL e no corpo dos resultados. | 3,98 | 3,72 |
| G | Leitura do sistema por ferramenta dedicada, com aba preservada. Uma ferramenta e zero confirmações. | 0,017 | 0,018 |
| H | Chromium com fixture. Clique público e pesquisa permitidos. Formulário desconhecido ficou sujeito a confirmação. A recusa deixou o destino sem requisição. | — | — |
| I | PDF público W3C de 13.264 bytes, SHA-256 `3df79d34abbca99308e79cb94461c1893582604d68329a41fd4bec1885e6adb4`. Download confirmado em sessão temporária e leitura seguinte com texto e referência. | 0,21 | 0,15 |

| Modelo | Pesquisa J | 0.3.1 em s | 0.3.2 em s | Ollama / ferramentas | Tokens de entrada / saída | Pico total da GPU em MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 9B | FastAPI | 17,4 | 15,49 | 2 / 1 | 1923 / 448 | 10803 |
| 9B | Django | 6,3 | 7,53 | 2 / 1 | 2042 / 467 | 8375 |
| 9B | Comparação Django, FastAPI e Flask | 13,8 | 14,62 | 2 / 1 | 1910 / 726 | 8376 |
| 14B | FastAPI | 18,8 | 35,94 | 2 / 1 | 1963 / 685 | 10811 |
| 14B | Django | 11,8 | 16,53 | 2 / 1 | 2073 / 374 | 10927 |
| 14B | Comparação Django, FastAPI e Flask | 35,0 | 37,00 | 3 / 2 | 2919 / 828 | 10927 |

- Comparação — os seis casos de regressão passaram com fontes lidas, nenhuma confirmação e sem recuperação por estouro de contexto. A comparação no 14B precisou de uma rodada adicional. Os tempos incluem rede, inferência e carregamento do modelo. Os picos indicam uso total da GPU no momento da amostra.
- Pendências — navegação em iframes, automação autenticada, download por evento nativo, pesquisa dinâmica sem evidência verificável e validação em Firefox. [Roteiro e limites](../docs/OPERATIONAL_CONTEXT.md)

- Arquivos criados — `core/operational_context.py`, `config/sites.json`, `docs/OPERATIONAL_CONTEXT.md` e `tests/test_operational_context.py`.
- Arquivos alterados — `core/agent.py`, `core/context.py`, `core/permissions.py`, `core/results.py`, `browser/elements.py`, `browser/manager.py`, `internet/service.py`, `internet/documents.py`, `tools/web.py`, `interfaces/cli.py`, `interfaces/web_cli.py`, `agents/personal/config.json`, `agents/personal/system_prompt.md`, `config/permissions.json`, `pyproject.toml`, `AGENTS.md`, `README.md`, este registro e os guias de arquitetura, navegador, internet, permissões, segurança, roadmap e changelog em `docs/`.

## 2026-11-29 — MVP 0.3.3 de navegação e renderização

- Objetivo — reproduzir a diferença entre Playwright isolado e Harness, corrigir a renderização e validar navegação e recuperação genéricas.
- Ações — comparados seis sites públicos em Chromium headed com capturas, contagens e tempos. Reproduzidos o teto de 36 requisições, o encerramento em DOMContentLoaded e a exclusão de recursos durante uma pesquisa. O transporte também confirmou que o script principal do YouTube excedia o teto de resposta. Implementados diagnóstico por aba, espera adaptativa, normalização de domínios, inspeção semântica e recuperação com confirmação.
- Resultado — a barra do YouTube voltou a renderizar e as buscas por formulário apresentaram títulos de vídeos. O Google recuperou a caixa de busca, e PyPI funcionou fora do catálogo. Os dois modelos foram usados para consultas públicas e a visão local analisou capturas. Um PDF público foi baixado para uma sessão isolada, verificado por SHA-256 e relido com fonte.
- Pendências — o Google tentou acrescentar um parâmetro fora da consulta autorizada, o teste público recusou o clique de abertura do GitHub, e a coluna lateral do YouTube permaneceu ausente na captura do Harness. A fixture confirmou a recuperação após clique autorizado. Chrome e Firefox não foram usados na validação.
- Validação — 74 testes passaram na suíte padrão e 82 com Chromium. Na suíte pública, DDGS passou em uma rodada e retornou vazio em outra. A inspeção por inferência de PyPI foi verificada com ambos os modelos, e o pico total observado foi de 8.691 MiB no 9b e 10.888 MiB no 14b.

## 2026-11-29 — MVP 0.3.4 de transporte e recuperação

- Objetivo — corrigir classificação, continuidade, referências e recuperação do navegador.
- Ações — reproduzidos o filtro que separava textarea de acionadores, a perda de IDs em inspeção e o bloqueio de leituras repetidas. Encapsulado o transporte restritivo. Classificação compartilhada, reinspeção por documento, contexto de busca e pista visual estruturada foram validados com fixtures e sites públicos.
- Resultado — 77 testes passaram na suíte padrão, 89 com Chromium e quatro na integração pública dedicada. YouTube e GitHub tiveram pesquisas verificadas. A recusa no GitHub interrompeu o fluxo. Debian e RFC Editor passaram em navegação e rolagem. Ambos os modelos executaram inspeção semântica, e o modelo visual configurado localizou a caixa do Google.
- Pendências — a consulta pública do Google ficou sem resultados confirmados após preencher o valor exato. O transporte nativo foi usado apenas no Playwright isolado. A integração desse transporte depende de mediação efetiva de rede. DDGS apresentou oscilação.

## 2026-11-29 — MVP 0.3.5 de simplificação arquitetural

- Objetivo — consolidar pesquisa pública, leitura HTTP e navegação e remover os caminhos duplicados acumulados.
- Ações — ponto de recuperação privado com revisão Git, patch, arquivos de código locais e SHA-256. Comparação do Chromium nativo isolado com as duas revisões do Harness. Removidos busca por URL montada, roteiro dedicado ao tutorial Python.org, redirecionamento especial da Wikipédia e retry por marcadores de link. CLI e agente passaram a compartilhar situação e abas pelo registro. O histórico detalhado de rede ficou sob demanda.
- Resultado — pesquisa e abertura de repositório verificadas no GitHub. Busca, títulos e troca de termo verificadas no YouTube. IANA e Debian tiveram clique e leitura genéricos. Continuidade após consulta de RAM, inspeção com os dois perfis e download e leitura de PDF público foram verificados.
- Pendências — Google ainda não retornou resultados verificáveis após o envio. O YouTube chegou à URL do vídeo com título anterior e ficou parcial. A adoção autônoma do transporte nativo depende de confinamento de saída com política efetiva de destinos.
- Validação — 76 testes passaram na suíte padrão, 89 com Chromium e 93 com Chromium e rede pública. O teste visual local passou e pip check não encontrou dependências quebradas.

## 2026-11-29 — MVP 0.3.6 de navegação nativa

- Objetivo — substituir o navegador restritivo por Playwright nativo e manter a política das ações explícitas.
- Ações — preservada a árvore de trabalho em ponto de recuperação privado e verificado. Retirados o gerenciador anterior, adaptador de respostas, rastreador e opções exclusivas do transporte antigo. Chrome visível foi habilitado com aceite da instalação e perfil descartável. As fixtures passaram a usar servidores HTTP reais em loopback.
- Resultado — YouTube e GitHub tiveram pesquisas e aberturas verificadas. IETF, W3C e GNU tiveram cliques e leitura confirmados. A recusa, o bloqueio direto de destinos, a continuidade após consulta de RAM e o download e releitura de PDF foram verificados. Ambos os perfis executaram inspeção semântica. Pip check passou.
- Pendências — a busca do Google chegou à verificação do site também observada na comparação nativa. Firefox não foi validado. O aceite do modo nativo cobre a ausência de isolamento completo das conexões iniciadas pela página.

## 2026-11-30 — MVP 0.4.1 de independência de modelos e provedores

- Objetivo — generalizar a inferência e permitir configurar provedores, modelos, agentes e ferramentas sem alterar Python.
- Ações — preservados a revisão e o arquivo local em `data/recovery/mvp041`, com SHA-256 verificado. Introduzidos o contrato de inferência, dois adaptadores, descoberta em memória, perfis, comandos administrativos e IDs de associação em resultados. Os parâmetros de geração do perfil pessoal foram migrados e o prompt foi movido integralmente para `config/prompts/`.
- Resultado — verificados o Ollama nativo com `qwen3.5:9b`, `qwen3:14b` e `qwen3:8b` descoberto, e Chat Completions pelo `/v1` desse mesmo servidor. A troca entre modelos preservou contexto sintético. A integração de 9B validou visão com captura real. Chromium, pesquisa, HTTP, PDFs, permissões e launcher passaram nos fluxos exercitados. Os dois perfis abriram example.org no navegador controlado. No 14B, saúde, listagem de carregados, benchmark textual e solicitação de descarga também responderam.
- Validação — 82 testes executados na suíte padrão, com 22 integrações omitidas pelo padrão. A suíte ampliada executou 103 dos 104 testes coletados. Pip check passou.
- Pendências — repetir a bateria opcional de pesquisa aprofundada, validar outros servidores de inferência e abordar portabilidade e hardware no MVP 0.4.2. Ferramentas estruturadas alternativas, streaming e embeddings ficam reservados.
