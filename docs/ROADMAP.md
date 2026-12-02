# Roadmap

O Harness oferece capacidades de computadores Linux a diferentes modelos, provedores e agentes, com contexto, sessões, memória e autorização.

| Fase | Escopo |
| --- | --- |
| MVP 0.1 | Harness local, ferramentas básicas, CLI, permissões, contexto volátil e logs |
| MVP 0.2 | Sessões persistentes, contexto avançado, memória SQLite, métricas e backup |
| MVP 0.3 | Pesquisa, leitura pública, navegação Playwright, fontes, downloads, documentos e visão |
| MVP 0.3.1 | Orçamento de contexto, permissão por operação, retenção de fontes e modos de pesquisa |
| MVP 0.3.2 | Contexto operacional, navegação contínua, pesquisa no site e evidências de conclusão |
| MVP 0.3.3 | Renderização, diagnóstico por página, inspeção genérica e recuperação de navegação |
| MVP 0.3.4 | Transporte restritivo encapsulado, referências por documento e recuperação operacional |
| MVP 0.3.5 | Simplificação arquitetural e consolidação do Harness |
| MVP 0.3.6 | Chrome e Playwright com transporte nativo, aceite local e permissões de ação |
| MVP 0.4 | Memória persistente |
| MVP 0.4.1 | Independência de modelos, provedores e perfis de agentes |
| MVP 0.4.2 | Portabilidade Linux, hardware e detecção de ambiente |
| MVP 0.4.3 | Instalação, configuração e módulos opcionais |


## Experiência do assistente

| Fase | Escopo |
| --- | --- |
| MVP 0.5 | Arquitetura de Skills e preparação das interfaces |
| MVP 0.6 | Infraestrutura de áudio e reconhecimento de voz |
| MVP 0.6.1 | Qualidade STT, gestão de modelos e benchmark local. Teste físico preliminar satisfatório |
| MVP 0.7.0 | Interface gráfica — núcleo |
| MVP 0.7.1 | Estabilização e central administrativa Qt. Validação física do operador pendente |
| MVP 0.7.2 | Refinamento da GUI, estabilidade do encerramento e validação física pelo operador |
| MVP 0.8.0 | Ativação experimental por Matuto 0.3.0 na GUI e validação física pelo operador |
| MVP 0.8.1 | Streaming de respostas e reprodução progressiva |
| MVP 0.9.0 | Conversação contínua e interrupção por voz |
| MVP 0.9.1 | Integração com o desktop e execução em segundo plano |
| MVP 0.9.2 | Integração MCP |
| MVP 1.0.0 | Estabilização, segurança, desempenho e distribuição |

## Backlog independente de Skills

- E-mail e calendário.
- Automação residencial e de processos.
- Programação.
- Controle visual do desktop.
- Documentos e planilhas avançados.
- Integrações externas.

## Pendências mantidas do MVP 0.5.1

- Perda de contexto após pesquisas extensas e adequação do teto local de 8.192 bytes.
- Recuperação inconsistente de medições históricas e reutilização indevida delas em perguntas sobre o estado atual.
- Confusão entre GB e GiB no 9B e fidelidade variável dos modelos aos resultados estruturados.

## Validação complementar

O operador relatou resultado físico preliminar satisfatório com Whisper Large-v3 Turbo, com transcrição em cerca de 2,36 s em quatro threads e 3,78 s em oito. Reconheceu melhor React Native, Beatles, Pink Floyd, Apple, NVIDIA e Google. A aceitação da GUI e do microfone pela nova interface, a calibração do VAD para pausas e ruído, o corpus técnico misto e a medição ponta a ponta seguem pendentes.
