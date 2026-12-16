# Changelog

## Em desenvolvimento

- Mantém referências de pesquisas e páginas consultadas na sessão para retomar a navegação entre mensagens.
- Adiciona leitura de parágrafos e blocos do conteúdo principal, inspeção de paginação e verificação de reprodução de mídia.
- Mantém as ferramentas disponíveis durante sequências longas por meio da compactação dos resultados antigos. Pesquisas públicas retomam a descoberta quando o modelo tenta ler uma URL ainda desconhecida.

## 0.8.1

- Corrige a descoberta das capacidades web, o aceite de rede nativa com retomada da chamada e os estados de execução apresentados ao agente. A central e o doctor mostram o perfil, as dependências e as autorizações efetivas. [RELEASE-FIX-003](RELEASE-FIX-003.md)

- Usa o XDG Data Home para os modelos de voz em instalações e checkouts de desenvolvimento.
- Adiciona gerenciamento supervisionado dos cinco modelos Whisper na central de voz e na CLI, com reaproveitamento de cache, verificação de integridade e carga local. A GUI mostra progresso e permite cancelar sem bloquear a janela.
- Inclui o classificador original Matuto 0.3.0 como detector oficial e preserva a escuta desabilitada por padrão. Adiciona preparação local dos extratores openWakeWord v0.5.1 mediante confirmação e verificação de SHA-256, com diagnóstico ONNX por componente.

## 0.8.0

- Consolidação RELEASE-001. Define os extras Python, separa a instalação mínima e completa e mantém CLI e GUI disponíveis para configurar e diagnosticar a instalação sem um modelo de conversa.
- A ativação local usa diretamente ONNX Runtime em CPU, com equivalência de escores ao piloto nos blocos sintéticos avaliados. Os três pesos permanecem externos.
- Adiciona auditoria de publicação, cópia pública sem arquivos do operador e validação em venv limpo.

- Integra Matuto 0.3.0 à GUI como ativação experimental local em CPU, desabilitada por padrão. Mantém o pipeline e os artefatos de treinamento no piloto.
- Usa um stream contínuo da detecção até o fim da captura, com pré-rolagem e envio automático configurável. Mantém a revisão manual pelo botão Microfone e as permissões por operação.
- Adiciona à central ajustes pendentes, persistência compartilhada com a CLI, pausa na sessão e estado de escuta. Os sinais opcionais são reproduzidos após fechar a entrada.
- Mantém as dependências de detecção e os pesos fora da instalação padrão. A aceitação física do MVP 0.8.0 foi satisfatória segundo o operador. A taxa de falsos disparos prolongados permanece em avaliação.

## 0.7.2

- Mantém o runtime gráfico em uma execução Python contínua do QThread. Fecha o contexto, o navegador e o driver Playwright antes de sair do worker.
- Exibe habilitação individual, estado publicado, disponibilidade e bloqueios em tabelas de Skills e ferramentas. Destaca edições pendentes e consulta o estado após publicar. A CLI administrativa usa o mesmo caminho de publicação para habilitação individual de ferramentas.
- Organiza permissões, diagnóstico, ajuda por comando e formulários. A ajuda gráfica desativa cores do argparse e sanitiza sequências de controle.
- Preserva o fluxo de reconhecimento de voz e os extras opcionais. A aceitação no desktop fica a cargo do operador.

## 0.7.1

- Central Qt para Skills, ferramentas, permissões, modelos, provedores, agentes, memórias, voz, configuração, diagnóstico e ajuda.
- Edição preparada com revisão de configuração, backup e publicação atômica compartilhada.
- Isolamento da apresentação de mensagens em quadros Qt, cópia do Markdown de origem e ações de arquivamento e exclusão de sessões.
- Resolução XDG de Downloads, distinção entre abertura de site e automação de navegador e limpeza da evidência operacional a cada turno.
- Diagnósticos de componentes de voz e teste de microfone com o pipeline compartilhado. Validação física pendente.

## 0.7.0

- Interface Qt Widgets com chat, seleção de modelo e agente, sessões, revisão de voz e decisões de ferramenta pelo Harness.
- Runtime gráfico em worker único, cancelamento cooperativo e encerramento com liberação dos serviços.
- Instalação padrão com GUI e voz, diagnóstico nativo e pesos STT gerenciados à parte. Mantida a compatibilidade com os extras `voice` e `full`.
- Preferências gráficas locais e cobertura Qt offscreen. A aceitação física e visual do operador permanece pendente.

## 0.6.1

- Catálogo de cinco modelos Faster Whisper com seleção persistente e substituição temporária na conversa.
- Idioma fixo, automático e por segmento, vocabulário configurável, beam size e filtro posterior Silero opcional.
- Diagnóstico acústico e revisão obrigatória de transcrições suspeitas.
- Gravação de corpus sob comando explícito e benchmark local de qualidade e recursos.

## 0.6.0

- Interface de voz com captura manual, detecção por energia, revisão e transcrição local opcional.
- Diagnóstico PortAudio, teste por WAV, configuração XDG e extra `voice`.
- Interações faladas passam pelo contrato e pelas permissões existentes do Harness.

## 0.5.1

- Diagnóstico exige categoria explícita e fornece RAM e VRAM em bytes e GiB, com amostra datada e atividade da GPU separada da ocupação de memória.
- Busca pública mantém seu escopo com uma aba aberta. Downloads diretos verificados disponibilizam o ID para a leitura posterior no mesmo turno.
- O contexto limita resultados individuais antes de descartar turnos. Histórico da sessão pode recuperar resultados estruturados. A troca de modelo preserva o contexto e deixa o ciclo de vida do modelo a cargo do provedor.
- Eventos detalham argumentos, autorização e projeções. Aberturas de desktop informam a etapa confirmada pelo lançador.

## 0.5.0

- Seis Skills agrupam as ferramentas existentes, com catálogo, filtros por agente, diagnóstico e gerenciamento no setup e na CLI.
- O turno estruturado oferece resultados, eventos, confirmações e cancelamento cooperativo fora da apresentação do terminal.
- A gravação de estados das Skills usa a validação e os backups da configuração existente. Campos opcionais mantêm configurações anteriores legíveis.
- A CLI e o núcleo compartilham o registro, as políticas e a persistência. O roteiro passa a priorizar voz e experiência desktop.


## 0.4.3 — Instalação e configuração guiada

- Wheel e comando assistente com configuração, dados, estado e cache XDG.
- Setup textual com validação, reconfiguração e seleção de provedor, perfil, módulos e permissões.
- Núcleo sem dependências externas obrigatórias e extras independentes de internet, navegador e PDF.
- Backup verificável, restauração em destinos novos e cópia de uma instalação de desenvolvimento.
- Diagnóstico administrativo com versão, modo, diretórios, recursos e esquema de configuração.

## 0.4.2

- Detecção Linux sob demanda de sistema, hardware, desktop, aplicativos, pacotes e áudio.
- Preferências de aplicativos em `system.json`, resolução XDG e ferramentas semânticas com autorização central.
- Diagnóstico `/doctor`, catálogo `/apps` e comandos `/system`, com degradação de desktop e navegador na exposição de ferramentas.
- Launcher com interpretador configurável e matriz de portabilidade no guia Linux.
## 0.4.1

- Contrato de inferência com adaptadores para Ollama nativo e OpenAI Chat Completions, endpoints por instância e autorização explícita para inferência remota.
- Catálogo descoberto em memória, seleção por identidade ou alias, responsabilidades e diagnóstico de capacidades.
- Perfis de agentes e grupos de ferramentas configuráveis, com autorização central e isolamento de sessões e memórias.
- Histórico preservado na troca de modelo, ajustes temporários limpos e associação de chamadas e resultados no SQLite.
- Diagnóstico de provedor e chat textual, métricas normalizadas e modelo visual selecionável por responsabilidade.

## 0.3.6

- Substituído o gerenciador de navegador por BrowserService sobre Playwright nativo. Removidos o adaptador de respostas e o rastreamento do transporte anterior.
- Aceite explícito de rede nativa por instalação, contexto descartável e validação dos destinos pedidos pelas ferramentas.
- Busca pelo controle real com preenchimento verificado, revisão de formulários e verificação de evidência após a navegação.

## 0.3.5

- Pesquisa no navegador usa controles reais e seleção genérica de resultados. Removidos o caminho por template de URL e o roteiro dedicado ao tutorial Python.org.
- Inspeção, CLI e agente usam o mesmo registro de ferramentas. Histórico detalhado de rede agora começa sob demanda.
- Transporte restritivo consolidado como único backend ativo. Testes isolados medem o navegador nativo e documentam os requisitos para adoção.

## 0.3.4

- Transporte restritivo de navegador encapsulado, seleção de transporte pelo operador e diagnóstico de bloqueios por motivo.
- Classificação comum a inspeção e pesquisa, referências válidas após novas leituras e reinspeção limitada por documento.
- Continuidade do objetivo de busca, recuperação por ferramentas e pista visual estruturada para validação no DOM.
## 0.3.3

- Renderização adaptativa e tráfego público auxiliar com limites próprios e diagnóstico sanitizado por página.
- Domínios sem esquema, locators semânticos, referências verificáveis e pesquisa GET pelo formulário real.
- Recuperação híbrida com inspeção orientada, clique autorizado, inferência e visão local.
- Comandos de diagnóstico, configurações de navegador e testes Chromium de política e renderização.

## 0.3.2

- Estado operacional da sessão integrado à seleção de ferramentas, com etapas verificadas de navegação e pesquisa.
- Aliases locais, inspeção semântica e paginada e políticas para operações públicas de leitura e pesquisa no navegador.
- Captura com fallback para viewport e resposta baseada no modelo visual. Download explícito e leitura do último PDF com verificação de integridade.
- Comandos de diagnóstico de navegador e tarefa e métricas de ferramentas e visão.

## 0.3.1

- Permissões centralizadas, revisão por lote de consultas e restrições obrigatórias preservadas.
- Compactação progressiva, recuperação por ID, telemetria de contexto e modos de pesquisa.
- Busca de evidências primárias, cache por sessão e retenção limitada de fontes públicas.
- Filtro específico do aviso SOCKS emitido na importação do extrator Trafilatura. O transporte HTTP do Harness permanece independente.

## 0.3.0

- Pesquisa extensível com DDGS, leitura HTTP com validação de rede e extração estruturada.
- Chromium sob demanda, inspeção por IDs, interações confirmadas, documentos e visão Ollama.
- Fontes verificadas, pesquisa com múltiplas páginas, relatórios e métricas web.
- CLI web e migração incremental de referências públicas, artefatos e métricas.

## 0.2.0

- Sessões SQLite por agente, histórico pesquisável, retomada, arquivamento e exclusão confirmada.
- Diário transacional de chamadas, estados de interrupção e proteção contra repetição automática de efeitos.
- Resumo automático, orçamento de contexto por modelo e recuperação de memórias autorizadas.
- Métricas de requisição, turno, ferramenta e modelo. Backup consistente e modo temporário.
- CLI ampliada, controle de thinking e temperatura, e launcher no projeto.

## 0.1.0

- Cliente nativo do Ollama, seleção de modelos, ciclo de ferramentas e contexto volátil por turnos.
- Perfil pessoal em português, autorização independente e cinco ferramentas de sistema, desktop e terminal.
- CLI, logs de metadados com diagnóstico, testes e documentação.
- Orientações de desenvolvimento do Harness adicionadas ao AGENTS.md. A configuração legada do OpenCode foi preservada.
