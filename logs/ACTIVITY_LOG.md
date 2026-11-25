# Histórico do assistente pessoal

## 2026-11-25 — Implementação do MVP 0.1

- Objetivo — desenvolver o Harness local com a API nativa do Ollama.
- Ações — inspecionados o projeto e o ambiente virtual existente; implementados cliente, registro, autorização, agente, contexto, CLI, ferramentas, configuração e documentação. O teste real identificou que o Dolphin recebia a solicitação sem diretório explícito; a ferramenta passou a fornecer a pasta validada.
- Resultado — 23 testes automatizados passaram e 2 integrações ficaram desativadas na execução padrão. Os dois testes de integração passaram com cada modelo local, incluindo consulta real de RAM combinada com abertura gráfica simulada.
- Pendências — validar as janelas reais em sessão KDE com autorização explícita. O sandbox exigiu execução aprovada fora dele para acessar a API local.
