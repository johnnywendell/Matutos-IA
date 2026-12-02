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

## 2026-11-30 · MVP 0.4.2

- Objetivo — portar as capacidades Linux do Harness para sessões, distribuições e hardwares diferentes.
- Ações — auditada a linha de base, criado e verificado o ponto local de recuperação, integrada a detecção de ambiente e a resolução de aplicativos ao registro, centralizadas preferências e documentadas permissões, diagnóstico e compatibilidade.
- Resultado — Manjaro x86_64 com KDE/Wayland, Intel e NVIDIA confirmado localmente. Solicitações gráficas com dados de teste aceitas. Chromium headless, Chrome visível, Ollama 9B e 14B, pesquisa pública, leitura HTTP, PDF e visão validados em integrações. `pip check` verificou as dependências. A matriz separa fixtures e execução real. A suíte padrão passou com 113 casos, 22 deles opcionais pulados. A rodada de integrações web passou com 11 casos.
- Pendências — Firefox gerenciado, outras distribuições, ARM64 e GPUs AMD e Intel requerem validação em ambiente real.

## 2026-11-30 — MVP 0.4.3

- Objetivo. Distribuir o Harness como pacote Linux com configuração guiada e módulos opcionais.
- Ações. Auditados os caminhos, dependências e launcher. Criado ponto de recuperação em `/tmp/assistente-043-recovery.GvUFJM`, verificado por SHA-256. Implementados os modos desenvolvimento e XDG, console, templates, setup, diagnóstico, snapshots e migração.
- Resultado. Wheel e sdist em `dist/`, com hashes verificados. Suíte de 121 testes concluída, com 22 integrações opcionais ignoradas nessa rodada. Passaram separadamente Ollama local com ferramenta de sistema, Chromium gerenciado com fixtures e integrações públicas de pesquisa, HTTP e PDF. Confirmados setup, chat, banco, backup, restauração e desinstalação em instalação isolada fora do checkout. Atualização de versão simulada e migração de esquema preservaram personalizações.
- Pendências. Validação em outras distribuições, ARM64, desktop X11, Firefox gerenciado e pipx. O launcher existente foi preservado. Migração dos dados pessoais e substituição do launcher dependem de escolha do operador.

## 2026-12-01 — MVP 0.5.0 de Skills e interfaces

- Objetivo. Organizar as ferramentas existentes em Skills e expor um contrato de turno para CLI e futuras interfaces de voz e GUI.
- Auditoria. A árvore inicial continha alterações locais do MVP 0.4.3. A suíte de referência coletou 121 casos e pulou 22 integrações opcionais. O ponto de recuperação privado em `/tmp/assistente-043.3Crrep` guarda a revisão, o estado, o patch dos arquivos rastreados e os arquivos locais rastreados ou não ignorados. Os hashes foram conferidos.
- Ações. Seis Skills agrupam as 23 ferramentas no registro existente. O runtime foi separado da apresentação, com eventos, confirmação por turno e cancelamento cooperativo. O setup e os comandos de Skills reutilizam a publicação segura da configuração. O roadmap passou a priorizar a experiência de voz e desktop.
- Resultado. A suíte padrão coletou 133 casos, com 111 aprovados e 22 pulados pelo padrão. O conjunto web ampliado passou nos 11 casos. Ollama nativo passou nos três testes opcionais para cada modelo 9B e 14B. Uma sessão instalada usou Sistema e Internet, retornou referência verificada e recuperou o contexto. O endpoint OpenAI-compatible local retornou resposta completa. A abertura gráfica foi simulada na suíte dos modelos.
- Distribuição. Wheel 0.5.0 em `dist/`, com 149.461 bytes e SHA-256 `038f3cd8f7904149a8e9e7d99711805ee9518104c2e7e2989bb1c307a9069c6b`. As instalações mínima e com extras foram conferidas fora do checkout em Manjaro Linux x86_64 com Python 3.14.10. A instalação mínima executou uma consulta real de RAM com o 9B. `pip check` e `git diff --check` passaram.
- Medições. Em 101 amostras por versão, composição do runtime de 0,6184 para 0,6453 ms, projeção de um schema de 0,0008 para 0,0028 ms e consulta de catálogo de 0,0392 ms no 0.5. A consulta de RAM com provedor simulado passou de 2,4256 para 0,7844 ms. A primeira projeção comparada manteve 3.564 bytes. Em 31 processos por versão, `--version` levou 62,72 e 64,36 ms de mediana.
- Pendências. Streaming do provedor, integração de áudio e GUI ficam para as etapas seguintes. Linux em outras distribuições, ARM64, versões anteriores do Python declarado, abertura gráfica real e Firefox gerenciado ficam fora desta rodada.

## 2026-12-01 — MVP 0.5.1 de confiabilidade operacional

- O objetivo foi corrigir o diagnóstico de hardware, a projeção de resultados, o contexto e o encadeamento de operações no Harness.
- A suíte de referência coletou 133 testes. Foi guardada uma cópia privada e verificada da árvore inicial em `data/recovery/mvp051-KVDskF`.
- Foram revisados os contratos de diagnóstico, pesquisa, download e leitura, a projeção no contexto e a inspeção por eventos. Os perfis e o prompt pessoal do operador foram preservados.
- A suíte padrão coletou 141 testes, com 119 aprovados e 22 pulados. O wheel 0.5.1 passou pela instalação mínima isolada, pelo diagnóstico real de RAM e GPU e pelo `pip check`. O `git diff --check` passou.
- Nas nove tentativas críticas por modelo e versão, o 9B passou de 3/9 para 7/9 e o 14B de 3/9 para 9/9. Continuaram pendentes a fidelidade do texto em pesquisas de site e PDF, a recuperação histórica sob o teto local e uma falha de DDGS na suíte opcional.
- O relatório registra os resultados, as limitações e os procedimentos de reprodução. [Relatório 0.5.1](../docs/MVP_0.5.1.md)

## 2026-12-01 — MVP 0.6.0, voz local

- Objetivo. Integrar ativação manual, captura e transcrição local ao mesmo Harness textual.
- Ações. Verifiquei o checkout e criei ponto de recuperação privado em `/tmp/assistente-060-recovery.7vxPfC`. Implementei captura PortAudio, VAD, Faster Whisper, revisão textual, integração de eventos, configuração e diagnóstico. Baixei Base e Small após autorização e comparei os mesmos quatro WAVs humanos públicos do FLEURS.
- Resultado. A regressão rodou 152 testes, com 22 integrações opcionais puladas. As três integrações Ollama passaram separadamente com 9B e 14B. O wheel 0.6.0 foi instalado em ambientes XDG isolados nas variantes mínima e voz. O comando instalado transcreveu WAV local. `pip check` e `git diff --check` passaram.
- Pendências. Teste de microfone pelo operador, ajuste do VAD em ambiente real e ampliar a amostra da medição de impacto sobre o LLM. As pendências de contexto e interpretação do MVP 0.5.1 permanecem no roadmap.

## 2026-12-01 — MVP 0.6.1, qualidade e gestão STT

- Objetivo. Melhorar o reconhecimento local e permitir seleção, comparação e diagnóstico de modelos sem alterar o fluxo do Harness.
- Ações. Verifiquei o Git e gerei recuperação privada com patch, arquivo de fontes e hashes. Reaproveitei Base e Small e baixei Medium, Large-v3 Turbo e Large-v3 com revisões e integridade verificadas. Implementei seleção em sessão e configuração, idiomas, vocabulário, filtro Silero, revisão obrigatória de suspeitas e corpus local sob comando explícito.
- Resultado. Comparei os cinco modelos em quatro WAVs humanos públicos, testei ruído sem fala, variações do Turbo, um clipe humano em inglês e quatro, seis e oito threads nos candidatos. A regressão coletou 159 testes, com 137 aprovados e 22 pulados. Três integrações passaram com cada Qwen local. O wheel 0.6.1 passou por instalação mínima e com voz fora do checkout. `pip check` e `git diff --check` passaram.
- Pendências. A validação física e a precisão em comandos técnicos do operador ainda precisam ser medidas. Small permanece como padrão. [Relatório 0.6.1](../docs/MVP_0.6.1.md)

## 2026-12-01 — MVP 0.7.0, núcleo da interface gráfica

- Objetivo. Entregar a primeira interface Qt Widgets ligada ao mesmo Harness da CLI e disponibilizar GUI e STT na instalação padrão.
- Ações. Auditei o checkout e verifiquei os hashes do ponto de recuperação em `/tmp/assistente-070-recovery.KLIfJw`. Extraí as operações de conversa, integrei o worker, autorizações, sessões, voz e preferências gráficas. Atualizei instalação, diagnósticos e roadmap.
- Resultado. A suíte coletou 166 testes, 144 aprovados e 22 integrações opcionais puladas. Validei o wheel padrão em um venv isolado com XDG fora do checkout. A GUI rodou em Qt offscreen e Wayland. O 9B consultou CPU e o 14B recuperou contexto após a troca de modelo. Ambos registraram recusa de comando no diálogo. O 14B devolveu uma resposta vazia em outra tentativa. O Turbo transcreveu um WAV público em cerca de 2,50 s e 2,47 s sem entrada física. Em outro turno, a GUI enviou a transcrição revisada ao 9B, que recuperou “campainha” na pergunta seguinte.
- Pendências. Aceitação visual e microfone físico da GUI pelo operador, precisão de fala técnica e validações complementares de VAD. Mantidas as pendências de contexto e confiabilidade do MVP 0.5.1. [Guia da interface](../docs/GUI.md)

## 2026-12-02 — MVP 0.7.1

- Objetivo: estabilizar a GUI e disponibilizar a administração das capacidades e preferências.
- Ações: ponto de recuperação com SHA-256, diagnóstico de Qt, PortAudio, roteamento e contexto, correções compartilhadas, central no QThread, testes offscreen e empacotamento isolado.
- Resultado: WAV local de referência transcrito no pipeline de voz, inclusive através do worker da GUI. A abertura simples de site e a navegação gerenciada foram diferenciadas em teste com ferramentas simuladas. As configurações pessoais e o armazenamento foram preservados.
- Pendências: confirmação física de Wayland e microfone, causa da mensagem de importação observada na sessão original, comparação Qwen 9B/14B e integrações com rede e navegador real em ambiente com sockets disponíveis.

## 2026-12-02 — MVP 0.7.2

- Objetivo. Refinar a central Qt e investigar a falha no encerramento, preservando o STT e as configurações do operador.
- Ações. Verifiquei a recuperação privada do Git, reproduzi a perda do loop asyncio entre callbacks Qt e mantive o runtime em uma única execução Python do QThread. Atualizei tabelas, edições pendentes, navegação e ajuda. Validei a persistência compartilhada com a CLI e gerei os pacotes e as capturas.
- Resultado. 157 testes passaram e 23 foram pulados na suíte local. A GUI passou em 19 testes com Chromium e pesquisa em fixture local. A CLI e o worker Qt transcreveram um WAV do ALSA com os pesos existentes, com fechamento confirmado. Wheel padrão e sdist com o extra full passaram em ambientes virtuais separados. `pip check` e `git diff --check` passaram. [Relatório e artefatos](../dist/mvp-0.7.2/RELATORIO.md)
- Pendências. Aceitação no desktop e no microfone pelo operador. A decisão sobre incorporar Internet, Browser e Documents à instalação padrão continua pendente.

## 2026-12-02 — Piloto independente Matuto

- Objetivo. Validar a viabilidade de uma palavra de ativação em português brasileiro e disponibilizar a coleta local para o operador.
- Ações. Preparei um ambiente Python 3.11 isolado, fiz síntese com três variantes fonéticas, treinei um classificador sobre os extratores openWakeWord e exportei ONNX. Validei o coletor Qt com streams simulados e avaliei a cadeia em CPU no Python 3.14.
- Resultado. O teste reservado reconheceu 60 de 60 positivos limpos e 58 de 60 com perturbação, com 22 e 27 falsos disparos, respectivamente. A espera sintética de 30 s consumiu 2,14% de um núcleo e 183,9 MiB de RSS incremental. Quatro testes do piloto passaram. Na regressão principal, 157 passaram e 23 foram pulados. [Relatório](../pilots/matuto/REPORT.md)
- Pendências. Coleta e teste físico pelo operador, redução de falsos disparos e memória, avaliação longa com fala real e esclarecimento da licença dos extratores para redistribuição.

## 2026-12-02 — Matuto 0.3.0

- Objetivo. Inventariar a coleta local, comparar o modelo original a 0,98 e executar o segundo treinamento sem integrar o piloto ao Harness.
- Ações. Verifiquei 16 WAVs, salvei a referência original, revisei os rótulos com transcrição local e treinei em CPU com negativos difíceis da partição de desenvolvimento. Congelei limiar e confirmação temporal antes do teste e disponibilizei seleção de modelo no utilitário independente.
- Resultado. Zero falsos disparos nos testes sintéticos limpo e perturbado, ante 22 e 27, e 3/3 positivos reais detectados, ante 2/3. Inferência validada em Python 3.14 com CPU. Cinco testes do piloto passaram. Na suíte principal, 157 passaram e 23 foram pulados. [Relatório](../pilots/matuto/REPORT-v2.md)
- Pendências. Teste físico, negativos reais independentes, comandos emendados e variantes ausentes na coleta, além das licenças dos pesos para redistribuição.

## 2026-12-02 — MVP 0.8.0, integração experimental do Matuto

- Objetivo. Integrar o Matuto 0.3.0 aprovado no piloto físico ao fluxo Qt de voz, com opção de desabilitar e pausar.
- Ações. Implementei detecção local em CPU, fluxo de captura contínuo com pré-rolagem, descarte de ausência de fala, envio opcional por ativação, revisão pelo microfone manual e central com persistência compartilhada. Verifiquei o hash do classificador e vinculei os três ONNX locais do piloto ao caminho padrão em dados. Mantive a ativação desabilitada e documentei as licenças pendentes e a aceitação no Manjaro.
- Resultado. A regressão Qt offscreen no Python 3.14 coletou 193 testes, com 170 aprovados e 23 integrações opcionais puladas. A regressão de encerramento do driver Playwright passou. Wheel e sdist excluíram pesos e áudios, e o console do wheel extraído validou versão, configuração e estado de voz fora do checkout. Nos ensaios com ONNX e STT locais, seis de oito comandos emendados e sete de oito com pausa chegaram com a primeira palavra, com os demais sem disparo. Nenhuma das oito ativações isoladas gerou envio.
- Pendências. Aceitação física da integração, falsos positivos em uso prolongado e comparação de CPU com o mesmo backend de microfone. O teste opcional de navegação Qt com Chromium exigiu um socket local bloqueado pelo sandbox. Os sinais opcionais são tocados após liberar a entrada para preservar a captura.

## 2026-12-02 — RELEASE-001, instalação e auditoria do MVP 0.8.0

- Objetivo. Consolidar a instalação Linux e preparar uma cópia pública do MVP experimental.
- Ações. Centralizei as dependências em pyproject.toml, separei configuração pública e de desenvolvimento, mantive a CLI e a GUI disponíveis sem seleção de modelo, reforcei o doctor e troquei a dependência de extração do piloto por um adaptador ONNX equivalente. Documentei o fluxo e adicionei a validação GitHub Actions.
- Resultado. Instalação completa do PyPI em venv novo, clone temporário, instalação editável, sdist mínimo, wheel instalado fora do checkout e preservação dos JSONs ao atualizar e desinstalar. Regressão com Chromium em Manjaro x86-64 e Python 3.11.18 e 3.14.10, com 184 aprovados e 11 integrações opcionais puladas por versão. O Ollama local listou cinco modelos. A fixture TCP confirmou catálogo vazio, múltiplos modelos, modelo removido, porta personalizada, recusa e timeout. A comparação do Matuto registrou 4.002 escores iguais ao piloto.
- Pendências. A licença do projeto depende do responsável. A publicação deve usar uma cópia limpa, preservando o histórico de desenvolvimento privado. Os pesos permanecem externos. A aceitação em outras distribuições, a execução remota do workflow e a verificação física após a troca do adaptador ficam para o operador.
- Conclusão após a retomada. Comparei os 155 arquivos da cópia pública atual com a árvore do build final. Revalidei o wheel instalado fora do checkout e reuni o wheel, o sdist e os checksums verificados em `dist/mvp-0.8.0/`.
