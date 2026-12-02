# RELEASE-FIX-003 · 0.8.1

## Reprodução e causas

A reprodução inicial usou a configuração do checkout e, em separado, `setup --non-interactive` com XDG Config, Data, State e Cache novos. As três chamadas foram executadas pelo Harness com o desktop substituído por um lançador de fixture. O Chrome do checkout foi detectado em disco. A fixture do lançador aceitou o pedido e saiu com código zero. Ela não abriu uma janela real.

| Solicitação | Checkout antes da correção | Instalação limpa antes de configurar |
| --- | --- | --- |
| Quero que abra o YouTube | `abrir_site` usou a Skill Desktop e a regra `desktop.open_website`. `tools/desktop.py` retornou `solicitacao_enviada` e `janela_verificada=false`. | `tools.json` desabilitava a Skill Desktop. |
| Pesquise no Google qual a média de habitantes em Camaçari-BA | `WebSelection.browser_plan` resolveu o alias de `sites.json` e planejou `navigate`. O checkout tinha recursos web ativos e Chrome instalado. A composição em `internet/service.py` leu o aceite ausente em `internet.json` e não encontrou aceite legado em `data/browser-native-network-consent`. `core/tool_registry.py` bloqueou a chamada antes do Playwright. | A Skill Navegador e os recursos web começavam desabilitados. O perfil `personal` já incluía as ferramentas. O catálogo instalado era vazio, o cache não tinha Chromium e o aceite persistente era falso. |
| Abra o navegador do assistente | Sem URL, o planejador delegava ao modelo. `capacidades_web` executava sob `internet.discover`. A validação confirmava apenas o argumento `grupo`. `WebSelection.enable` usava a lista filtrada pelo estado de execução e atribuía ao perfil a ausência provocada pelo aceite. | A Skill Internet desabilitada impedia a descoberta. A Skill Navegador também estava desabilitada. |

O texto “Etapa pendente: página carregada” vinha de `WebSelection.planned_answer`, que reutilizava o rótulo de sucesso para descrever a etapa que falhou. Agora a etapa usa uma ação como “carregar a página”. Uma recusa encerra o plano. Iniciar o navegador interno tem operação própria e requer evidência de um contexto ativo. Encerrar confirma a liberação do contexto.

Os templates mantêm as Skills optativas, o padrão restritivo de permissões e o aceite persistente falso. A distribuição inclui os aliases públicos do checkout. As regras de formulário do checkout ficaram a cargo da configuração local. Instalações existentes com catálogo vazio podem cadastrar aliases pela central ou fornecer a URL diretamente. Configurações existentes são preservadas. O modo de desenvolvimento mantém a leitura do aceite legado quando o campo JSON está ausente. O diagnóstico identifica essa origem. Gravar `false` explicitamente revoga esse aceite após recarregar o runtime.

## Matriz de capacidades

| Operação | Skill e seleção do perfil | Pré-requisitos técnicos e estado | Autorização |
| --- | --- | --- | --- |
| `abrir_site` | Desktop, grupo `desktop`, lista `tools` | Sessão gráfica e associação ou navegador de desktop configurado | `desktop.open_website`. O resultado confirma encaminhamento ou início do lançador. |
| Pesquisa pública | Internet, `web_search`, lista `web_tools` | Recursos web ativos e pelo menos um provedor. DDGS requer seu módulo; Wikimedia e GitHub usam HTTP. | Regra correspondente ao modo ou pesquisa aprofundada. Consulta sensível pode exigir revisão. |
| Leitura e fontes | Internet, `web_read`, lista `web_tools` | Recursos web ativos. Leitura HTML requer o extra Internet. | `internet.read_public_page` ou `internet.read_sources`. HTTP valida destino e redirecionamentos. |
| Descoberta | Internet, `web_discovery`, lista `web_tools` | Recursos web ativos. Os grupos anunciados acompanham as ferramentas elegíveis. | `internet.discover`. A descoberta pode indicar aceite pendente. A operação-alvo aplica suas próprias regras. |
| Iniciar ou navegar pelo Harness | Navegador, `browser`, lista `web_tools` | Recursos web ativos, Playwright e binário compatível. O modo visível também exige desktop acessível. | `browser.navigate_public` e aceite explícito da rede nativa. |
| Inspecionar, pesquisar no site e interagir | Navegador, `browser`, lista `web_tools` | Requisitos do navegador. Ações sobre conteúdo exigem aba e controle válidos. | Regras `browser.inspect_page`, `fill_search`, `submit_search`, `click_navigation`, `fill_form`, `submit_form` ou `interact`, conforme a operação preparada. |
| Capturar ou usar visão | Navegador, `vision`, lista `web_tools` | Requisitos do navegador. Análise usa o modelo de visão configurado. | `browser.capture_screenshot` e/ou `browser.analyze_image`. |
| PDF e download | Documentos, `documents`, lista `web_tools` | Recursos web ativos, PyMuPDF para PDF. Link por elemento requer uma aba válida. | `documents.read_public_pdf` ou `documents.download_requested`. A política HTTP continua aplicada. |

O perfil seleciona ferramentas. `disabled_tools` do perfil e sua lista `enabled_skills`, quando presente, restringem a seleção. As listas de ferramentas e `tool_groups` dão acesso ao perfil dentro dessas restrições. A Skill global, a chave do grupo e a habilitação individual também precisam permitir o uso. Dependências e estado da sessão determinam a disponibilidade técnica. Uma proibição inequívoca oculta a ferramenta ou a ação do modelo.

Depois de validar o esquema e preparar os argumentos, o Harness resolve a política da operação. A regra específica em `permissions.json` precede a regra `*` do grupo, seguida do padrão da operação. A restrição mais forte do perfil e o mínimo obrigatório podem elevar a exigência para `ask` ou `deny`. As verificações de destino, origem, formulário, limites e escopo continuam no serviço. O aceite nativo é uma barreira adicional. Uma política `allow` para navegação deixa o aceite obrigatório.

### Aceite e retomada

Quando só falta o aceite nativo, o esquema oferece `start` e `navigate` identificados como ações condicionais. A interface apresenta a operação, os argumentos e o risco de conexões iniciadas pela página a loopback, rede local e serviços internos. O callback de autorização existente suspende a chamada no mesmo turno. Após resposta positiva, o Harness verifica a revisão da configuração, recarrega permissões, revalida os argumentos e executa uma vez. Recusa, expiração e cancelamento seguem o fluxo da interface. Operações recuperadas de um processo interrompido conservam as regras do diário de sessão.

O aceite temporário termina com o contexto do navegador. Fechar o navegador, trocar de sessão ou desligar os recursos web encerra esse contexto. Quem deseja manter o aceite entre sessões pode gravá-lo pelo setup ou pela central, com uma confirmação separada. Quem deseja impedir novas solicitações deve desabilitar a Skill Navegador, remover a capacidade do perfil ou proibir a operação correspondente.

No turno, os eventos distinguem solicitação, autorização pendente e início da execução. O resultado acrescenta `estado_execucao` a `ok` e aos campos de domínio. Os estados finais incluem `solicitada`, `autorizacao_pendente`, `indisponivel`, `proibida`, `recusada`, `iniciada`, `concluida`, `falha` e `efeito_desconhecido`. Uma página parcial é projetada como insucesso. As mensagens ao modelo exigem evidência específica. O agente usa o retorno estruturado diretamente quando todas as chamadas falham ou quando só recebe comprovantes de encaminhamento do desktop.

## Operação após instalação limpa

1. Execute o setup oficial e configure um modelo que suporte ferramentas. A instalação Python `.[full]` inclui Playwright. Instale o Chromium gerenciado separadamente no cache indicado no [guia de instalação](INSTALLATION.md) se for usar o canal gerenciado. O setup valida a configuração e a sondagem verifica a presença do executável. A inicialização testa as bibliotecas e o sandbox.
2. Habilite apenas as Skills necessárias. Use Desktop para abrir URLs no sistema, Internet para pesquisar e ler via HTTP, Navegador para Playwright e Documentos para PDF e download. Na GUI use **Administração → Skills**. Na CLI use `assistente skills enable ID`.
3. Habilite os recursos web na página **Internet e navegador**, no setup, ou com `assistente web-config set '{"enabled":true}'`. Na CLI interativa, `/web on` vale para a sessão. Revise motor, canal, modo, cache e grupos. A página também permite consultar e editar o catálogo de sites. Aplique e reinicie a GUI ou use `/config reload` na CLI.
4. Confira o agente ativo e as listas do perfil em **Agentes** ou com `/agent info`. A GUI, `/agent set JSON` e o setup editam a seleção. **Ferramentas** e `assistente tools info navegador` mostram a habilitação e os bloqueios. **Permissões**, `/permissions show browser.navigate_public` e `/permissions set OPERAÇÃO REGRA` consultam e alteram as regras, conforme a política. Preserve `ask` quando desejar confirmar cada operação.
5. Veja **Diagnóstico** ou `assistente doctor --details`. Confira perfil, Skill, grupo, disponibilidade do binário, Playwright, aceite e permissão. Para conceder aceite persistente na CLI use `assistente web-config set '{"accept_native_network_risk":true}'` e revise o aviso antes de confirmar. Na GUI, use **Internet e navegador**. Para aceite temporário, inicie o navegador e responda ao diálogo.

## Roteiro físico

1. Na GUI ou na CLI, peça “quero que abra o YouTube”. Observe a janela do navegador padrão. O Harness deve reportar o pedido encaminhado ou o processo iniciado. A confirmação visual é do operador.
2. Com o aceite persistente falso, peça “abra o navegador do assistente”, ou use `/browser start`. Autorize a operação se a regra exigir e recuse o aceite nativo. Confira que o navegador interno continua encerrado, sem nova solicitação no mesmo turno.
3. Repita e conceda o aceite temporário. Confira o contexto ativo no diagnóstico. Em modo visível observe a janela gerenciada. Faça uma navegação pública e uma leitura por `/browser inspect`. Verifique título, URL, trecho e estado. Use `/browser search TERMO` para testar o formulário da aba.
4. Peça “pesquise no Google qual a média de habitantes em Camaçari-BA”. Confirme separadamente a abertura, o envio da pesquisa e a evidência de resultados. Se houver CAPTCHA, conexão recusada ou página parcial, confira que o agente descreve a etapa sem evidência. Para validar a leitura HTTP separadamente, solicite leitura de uma URL pública ou pesquisa com fontes oficiais pela Skill Internet.
5. Encerre com “feche o navegador do assistente” ou `/browser close`. Confira que o aceite volta a pendente e que a GUI fecha normalmente. Em um perfil sem a ferramenta, repita o pedido e confira o nome do perfil e a orientação. Repita com a ferramenta ou grupo desabilitado e, em um cache vazio separado, com o binário ausente.

## Evidência da validação automatizada

A suíte com Qt offscreen, Chromium gerenciado e fixtures em loopback executou 215 testes, com 204 aprovados e 11 integrações opcionais ignoradas. A cobertura inclui início, navegação, leitura, pesquisa em fixture, conexão recusada, liberação do driver e regressões de QThread e asyncio. O Chromium e o Shell Headless da revisão Playwright 1255 foram reutilizados de uma instalação de validação anterior. O `playwright install --dry-run chromium` confirmou os caminhos em um XDG vazio.

O wheel 0.8.1 foi construído localmente. A configuração inicial executada com o conteúdo do wheel e um novo XDG confirmou os valores restritivos e o catálogo de aliases empacotado. O wheel incluiu o recurso Matuto. O navegador padrão foi validado com um lançador de fixture. A abertura em desktop real e os fluxos em Google e YouTube ficam para o roteiro físico.
