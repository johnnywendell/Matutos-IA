# Permissões do Harness

Edite `config/permissions.json` e execute `/permissions reload` na CLI. Um erro de validação interrompe a inicialização ou preserva o conjunto anterior durante uma recarga. `/permissions path` mostra o arquivo. `/permissions internet`, `/permissions memory` e `/permissions terminal` listam as decisões efetivas. `/permissions show internet.search_public` mostra padrão, valor configurado, restrição de perfil e mínimo obrigatório.

## Precedência

1. A política padrão vem da ferramenta. A categoria pode definir `"*"` e uma operação específica pode substituir esse valor.
2. Um perfil em `config/agents.json` pode impor `ask` ou `deny` pelo nome da ferramenta. `allow` no perfil deixa o padrão ou configuração central em vigor.
3. O Harness aplica o mínimo obrigatório de segurança. Se várias políticas incidirem na operação, vale a mais restritiva.
4. `allow` executa automaticamente, `ask` confirma a operação atual e `deny` bloqueia. A confirmação sensível expira com a chamada e nunca é usada para outra.

Todas as chaves válidas aparecem em `/permissions` e no [arquivo distribuído](../config/permissions.json). Elas cobrem sistema, desktop, terminal, internet, navegador, documentos, memória, histórico e relatórios. Opções inéditas são rejeitadas na validação. Alterar o JSON não cria capacidades, não habilita operações ausentes e não altera perfis, URLs privadas ou limites de rede.

Por exemplo, para exigir revisão de toda pesquisa web geral, configure `"internet": {"search_public": "ask"}`. Uma pesquisa aprofundada aplica também as regras da consulta web e da leitura pública, com revisão única dos termos e do escopo. Com `"deny"`, o provedor não recebe as consultas afetadas. Para restaurar a autonomia, use `"allow"`. As chaves de notícias, imagens e vídeos são independentes.

## Escopo e limites

Uma solicitação pública reconhecida usa a mensagem atual e resultados públicos. O contexto desse turno deixa de incluir histórico, resumos e memórias de outras tarefas. Se dados locais forem consultados, a autorização para gerar termos novos deixa de ser automática. Consultas fora de escopo exigem revisão com o provedor e os termos exatos. Indícios de credenciais, identificadores pessoais e caminhos privados podem bloquear a consulta antes da rede. Reconhecimento de intenção e heurísticas têm limites. Uma pesquisa que mistura dados públicos e privados pode pedir confirmação.

Download automático requer pedido explícito, destino dedicado e sessão persistente. Terminal, edição e exclusão de memória, exclusão de sessão e perfil, relatórios, operações ambíguas de formulário, transferência e novas tentativas com resultado desconhecido mantêm a confirmação obrigatória conforme a operação. A validação de rede, a lista fechada do terminal e as restrições de POST, upload e perfis autenticados continuam a valer. O Harness não é um sandbox completo.

## Pesquisa e navegação no site

| Operação | Padrão | Escopo |
| --- | --- | --- |
| `browser.click_navigation` | `allow` | Link de documentação reconhecido e sem parâmetros em contexto descartável |
| `browser.fill_search` | `allow` | Termo público ligado ao pedido e campo de pesquisa reconhecido |
| `browser.submit_search` | `allow` | Envio pelo controle real de um formulário GET reconhecido |
| `browser.fill_form` | `ask` | Preenchimento de formulário fora das regras públicas |
| `browser.submit_form` | `ask` | Envio de formulário fora das regras públicas e permitido pelo transporte |

As políticas configuradas podem restringir cada operação. Perfis persistentes ficam fora da autorização automática de pesquisa. Envio por formulário reconhecido fica restrito ao destino e aos parâmetros revisados. Formulários de escrita, campos protegidos e uploads seguem os bloqueios do navegador.

O diagnóstico de rede e a inspeção usam `browser.inspect_page`. Quando um botão abre a interface de pesquisa, ele passa pela mesma autorização de clique que qualquer outro controle. Formulários GET fora do catálogo exigem confirmação para preenchimento ou envio conforme a operação. Uma recusa encerra a sequência de recuperação. A administração da instância e dos perfis fica na CLI.

`interagir_pagina` concentra a autorização de cliques. Links documentais da própria origem que atendem à regra de leitura pública usam `browser.click_navigation`. Outros cliques passam pela revisão de controle e destino. A abertura de uma referência explícita ou de uma fonte continua disponível pela ferramenta de navegação.

Com transporte nativo, as permissões controlam as operações das ferramentas. A página e o navegador gerenciam as conexões internas. O envio por controle JavaScript exige confirmação e o resultado permanece pendente até a consulta e os resultados serem verificados. [Política de rede](SECURITY.md)


`desktop.open_application`, `desktop.open_folder`, `desktop.open_website` e `desktop.open_file` são operações distintas. A abertura de pasta por `abrir_aplicativo` com a finalidade `file_manager` combina as duas políticas. `desktop.open_file` exige no mínimo confirmação, inclusive sob um grupo configurado como `allow`. Preferências e detecção de aplicativos não concedem autorização.

A habilitação de uma Skill só altera a elegibilidade das ferramentas. As decisões continuam em `Permissions`. Interfaces locais usam o [contrato de confirmação](INTERFACES.md) ao chamar o núcleo.
