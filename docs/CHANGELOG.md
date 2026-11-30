# Changelog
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
