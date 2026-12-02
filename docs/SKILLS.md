# Skills

Uma Skill agrupa uma capacidade e descreve como diagnosticá-la. Uma Tool é uma operação registrada com identificador, schema, preparo, executor e regras de autorização. Um Service implementa a operação e pode ser compartilhado. Infraestrutura de configuração, modelos, SQLite e sessões continua disponível ao Harness de acordo com o modo de execução.

| Skill | Ferramentas | Dependências e configuração |
| --- | --- | --- |
| `system` | `obter_informacoes_sistema`, `executar_comando` | Linux e utilitários locais conforme o diagnóstico. `system.json`, `settings.json`. |
| `desktop` | `abrir_aplicativo`, `abrir_arquivo`, `abrir_pasta`, `abrir_site` | Sessão gráfica acessível e lançadores XDG. A abertura de arquivo requer `xdg-mime`. `system.json`. |
| `internet` | `capacidades_web`, `pesquisar_web`, `pesquisar_aprofundado`, `ler_pagina`, `consultar_fontes`, `exportar_relatorio_pesquisa` | Extra `internet` para extração HTML e DDGS. Provedores de pesquisa alternativos podem funcionar sem DDGS. `internet.json`, `sites.json`. |
| `browser` | `navegador`, `interagir_pagina`, `pesquisar_no_site`, `analisar_pagina_visual` | Extra `browser`, motor compatível, aceite de rede nativa e, no modo visível, sessão gráfica. A análise usa o modelo de visão configurado. `internet.json`, `sites.json`, `models.json`. |
| `documents` | `baixar_arquivo`, `ler_pdf` | Extra `pdf` para leitura. O download HTTP tem requisitos próprios. `internet.json`. |
| `memory` | `consultar_memorias`, `salvar_memoria`, `atualizar_memoria`, `excluir_memoria`, `pesquisar_historico` | SQLite e escopo do agente. Leitura temporária exige `--read-memories` e banco existente. `agents.json`, `settings.json`. |

Internet, Navegador e Documentos compartilham o serviço web e o escopo de turno. As sessões usadas por essas Skills começam conforme `internet.json` e podem ser controladas por `/web on|off`. Um destino ou ID precisa passar pela validação da operação. Desabilitar Internet bloqueia suas ferramentas e mantém a leitura de PDF e a navegação elegíveis pelos próprios filtros. Downloads por URL e PDFs públicos podem funcionar sem abrir um navegador. Downloads a partir de elementos de uma página exigem uma aba e referência válidas.

## Consulta e habilitação

- `assistente skills` lista as Skills do agente selecionado. `assistente skills info browser` exibe configuração, extras, restrições e ferramentas.
- `assistente skills disable browser` e `assistente skills enable browser` pedem confirmação e gravam em `tools.json` com backup. No terminal interativo, use `/skills` e `/skill info|enable|disable ID`.
- `/skills refresh` invalida o cache de detecção. Use `assistente doctor --details` ou `/doctor details` para ver as sondagens, as ferramentas e suas políticas base.
- `/tools` mantém a listagem de ferramentas elegíveis no perfil. A projeção por turno continua sujeita ao modelo, ao contexto e à seleção de capacidades web.

Implementada indica que a capacidade existe no catálogo. Instalada indica que pelo menos uma ferramenta tem a implementação e componentes Python necessários. Disponibilidade técnica considera o ambiente de cada ferramenta. Um estado parcial indica ferramentas disponíveis e indisponíveis na mesma Skill. Habilitação global, restrição por agente, aceite de rede, estado da sessão web e políticas são verificados de forma independente. Desabilitar Memória bloqueia as cinco operações oferecidas ao modelo e a recuperação automática. Os registros SQLite e o gerenciamento local continuam acessíveis pelos comandos administrativos sujeitos às suas próprias autorizações.

## Adicionar uma Skill

1. Defina a responsabilidade e reutilize os serviços existentes. Em Sistema, `tools/system.py` expõe uma consulta estruturada que usa `Environment` para coletar os dados Linux.
2. Declare cada operação como `Tool` com nome único, schema, risco, política, validação no preparo e timeout quando o serviço o suportar. A consulta de sistema declara as seções aceitas no próprio schema.
3. Associe a categoria à Skill em `core/skills.py` e registre a definição uma vez na composição do runtime. O diagnóstico lê a mesma definição.
4. Defina as permissões estáveis em `core/permissions.py`. Preserve os mínimos de confirmação e valide restrições pelo agente e pelo registro.
5. Declare extras e arquivos de configuração apenas quando usados. Reutilize a detecção do ambiente para produzir disponibilidade e motivo. Para configurações de domínio, valide no serviço ou em `Configuration` e distribua um template quando necessário.
6. Adicione cobertura para schema, disponibilidade, habilitação, projeção, execução e autorização. Use fixtures para operações externas e valide a instalação mínima. Se houver pacote novo, inclua-o no wheel em `pyproject.toml`.
7. Documente uso, dependências, comportamento parcial e riscos. Descrições curtas no schema dão orientação ao modelo. Instruções adicionais devem vir de recursos confiáveis e ter escopo e custo definidos.

O catálogo é Python tipado gerenciado pelo projeto. O fluxo de inclusão usa a composição e o registro existentes, com o mesmo loop de agentes, adaptadores de provedor e CLI.


Filtros legados `tool_groups`, `tools`, `persistent_tools` e `web_tools` ainda expressam a lista positiva de um perfil. Quando presentes, atuam junto com `enabled_skills` e `disabled_tools`. Remover essas listas de um perfil com Skills habilitadas pode ampliar o conjunto efetivo de ferramentas. A projeção do turno e disponibilidade técnica podem restringir esse conjunto, e cada chamada ainda passa pela autorização central.
