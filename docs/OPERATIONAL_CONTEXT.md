# Contexto operacional do navegador

O `WebService` possui um `OperationalContext` em memória vinculado à sessão. O estado combina a capacidade ativa, o objetivo previsto, etapas pendentes e verificadas, a última ação e as falhas com o estado atual do `BrowserService`. O Playwright fornece a aba selecionada, atividade do contexto, origem, URL, título inspecionado e geração dos elementos. O estado de diagnóstico omite queries, fragmentos e os endereços de perfis persistentes.

## Ciclo de vida

A mesma sessão mantém o navegador controlado entre turnos, mesmo com o histórico omitido ou limpo do contexto do modelo. Ao trocar de sessão, o Harness fecha o Playwright, invalida os elementos e descarta o plano e o rascunho do campo. O PDF mais recente pode ser recuperado pelo registro persistente de downloads da mesma sessão. A recuperação de um turno interrompido segue o diário existente e exige autorização adicional para efeitos cujo resultado ficou desconhecido.

IDs de elementos valem para a aba e o documento em que foram coletados. Novas leituras preservam as referências. Navegação, troca de aba e fechamento podem invalidá-las. Antes de iniciar uma interação, o Harness confere a conexão do elemento ao DOM, seus atributos e a visibilidade. A busca de alto nível reinspeciona o campo sem reutilizar IDs anteriores. O termo preenchido fica disponível como rascunho apenas para pesquisa pública reconhecida na mesma aba, URL e geração de navegação.

## Seleção e conclusão

Pedido de abertura simples usa a ferramenta de desktop. Pedido de interação no navegador e continuação dependente da aba ativa priorizam Playwright. Pesquisa informativa usa os provedores. Um pedido sobre o sistema pode mudar de capacidade mesmo com uma aba aberta.

O Harness traduz padrões de navegação frequentes em etapas curtas verificadas pela ferramenta. Um pedido composto como abrir e pesquisar exige a página carregada e a evidência de resultados. Preencher confirma o valor do campo e mantém o envio pendente para uma solicitação posterior. A síntese determinística desses fluxos evita chamadas adicionais ao modelo. Pedidos fora dos padrões usam o loop de ferramentas com schemas de navegação e um resumo compacto do estado.

A resolução aceita aliases de `config/sites.json` mencionados pelo usuário, URLs explícitas e fontes descobertas pelas ferramentas. Para um site fora do catálogo, o Harness aceita um domínio explícito. O modelo também pode obter uma referência pelo provedor quando falta o endereço. A pesquisa no site usa o formulário GET reconhecido ou um controle sem formulário com origem pública, termo explícito e confirmação específica. A página pode gerar o destino final de um controle JavaScript. A verificação confirma a consulta e a atualização da página. A inspeção confirma destino, consulta e evidência de resultados. Recusas e resultados desconhecidos encerram as etapas com a pendência registrada. Falhas recuperáveis podem acionar inspeção e inferência.

## Comandos

- `/browser state` e `/browser current` mostram a instância e a aba atuais.
- `/browser elements` e `/browser inspect` inspecionam os controles da página.
- `/browser back`, `/browser forward`, `/browser reload` e `/browser search TERMO` usam a política das ferramentas correspondentes.
- `/browser screenshot` captura em memória e informa a referência.
- `/task status` exibe etapas e falhas. `/task cancel` descarta etapas pendentes e o rascunho local entre turnos.

## Limites

A inspeção pode incluir frames e Shadow DOM aberto. Formulários em iframes, formulários com JavaScript que não produzem uma navegação verificável, sites que dependem de sessão autenticada, CAPTCHA ou redes bloqueadas podem interromper o fluxo. Downloads baseados em link passam pela ferramenta dedicada. Eventos de download nativos do navegador permanecem bloqueados. A CLI executa um turno por vez e aceita `/task cancel` entre turnos.

O teto efetivo de entrada é o menor entre o limite global, `context_budget` do modelo e a estimativa para `num_ctx - num_predict`. A reserva cobre a geração. A contagem inclui schemas, mensagens, resultados e estado operacional. O estado recebe espaço quando cabe no orçamento e as etapas determinísticas usam diretamente o resultado estruturado. `/web stats` mostra métricas recentes em sessões persistentes.

## Validação manual

1. Inicie `venv/bin/python main.py --temporary --model 9b`. Repita com `--model 14b`.
2. Abra Python.org no navegador controlado. Em mensagens distintas, localize a barra, escreva Django, confira a URL com `/browser state`, envie a busca, mostre os resultados, volte e pesquise FastAPI.
3. Em uma nova sessão, peça para abrir o YouTube e pesquisar jogos MMORPG. Confira a URL e os títulos dos vídeos.
4. Em outra sessão, inspecione uma página, solicite a abertura de um link encontrado e confira URL e título. Peça a descrição de uma captura e depois a quantidade de RAM para testar a mudança de capacidade.
5. Baixe o PDF público de teste do W3C e confirme o download se solicitado. Em uma segunda mensagem, peça para ler o último PDF. Confira tamanho, SHA-256, texto e fonte.
6. Para a política de recusa, execute a suíte com `BROWSER_INTEGRATION=1 venv/bin/python -m unittest discover -s tests -v`. As fixtures mostram se a operação recusada gerou tráfego.

## Continuidade e recuperação em 0.3.3

Se uma abertura tiver sido feita pelo navegador padrão, o contexto da sessão guarda o endereço informado para uma continuação compatível. O Harness abre esse endereço numa aba controlada quando a interação exigir e informa a transição. Uma instância ativa pode ter zero abas, e a próxima abertura cria uma aba. IDs continuam vinculados à inspeção e ao documento em que foram coletados.

A busca tenta localizar controles visíveis por atributos, rótulos e evidência estrutural. Se faltar o campo, a sequência inspeciona controles de pesquisa, executa o clique permitido, reinspeciona e retoma a etapa. Quando a abertura é ambígua, o modelo pode usar as ferramentas do navegador, obter diagnóstico e consultar a visão. O formulário GET validado recebe somente o termo e parâmetros fixos aprovados. A consulta só é concluída com evidência de resultados.

## Referências e recuperação em 0.3.4

O registro mantém até 256 referências. A leitura e a filtragem não alteram a geração. Antes de interagir, o Harness verifica aba, frame, conexão ao documento, visibilidade e atributos observados. Uma substituição no DOM invalida o nó antigo, mesmo quando o substituto tem os mesmos atributos. Navegações do frame descartam suas referências, inclusive mudanças de URL dentro do mesmo documento.

A proteção antirrepetição permite duas leituras idênticas por combinação de ferramenta, argumentos, aba e geração. Operações que alteram estado continuam sujeitas à antirrepetição e à autorização. Uma referência obsoleta fornece sinal de reinspeção. O modelo recebe as etapas pendentes e concluídas e o erro anterior ao assumir uma recuperação. O objetivo de busca fica associado à aba para que o próximo pedido possa preencher mesmo depois de uma localização inconclusiva.

`analisar_pagina_visual` com `action=locate` e `target` retorna pista compacta. O agente ainda precisa achar e validar o controle no DOM antes da interação.

Em 0.3.5, a recuperação usa sinais de ferramenta para campo ausente e referência obsoleta. Campo ausente pode acionar uma abertura autorizada e uma tentativa adicional. A referência obsoleta pode acionar reinspeção pelo modelo. O transporte e a autorização continuam válidos durante a recuperação.


## Leitura e continuidade de pesquisas

A sessão guarda referências recentes das buscas verificadas no navegador descartável, com o endereço de resultados e a aba de origem. Uma solicitação pode retomar uma pesquisa de outro turno, mesmo após a compactação. As referências de pesquisas no navegador são mantidas em memória. O histórico de fontes segue as regras de retenção da sessão.

- `navegador` com `action=read` lê blocos visíveis do conteúdo principal. `paragraph=2` seleciona o segundo parágrafo e `proximo` indica o próximo `offset`. A leitura inclui títulos e listas quando nenhum parágrafo específico foi solicitado.
- `inspect` com `kind=results` identifica links de resultados e sua ordem. `kind=pagination` localiza números de página e controles de avanço e retorno. Depois de navegar, uma nova inspeção fornece IDs do documento atual.
- `inspect` com `kind=media` localiza controles de reprodução e consulta o estado de áudio e vídeo da aba. Quando a pesquisa e a posição identificam um resultado, o Harness usa o ID observado no DOM para abrir o item, localiza o controle de reprodução e consulta o estado do player. A confirmação exige evidência de reprodução após a abertura do resultado.

Os filtros dependem da estrutura e da acessibilidade do site. Quando o navegador não expõe evidência da leitura, da página de resultados ou da reprodução, o agente informa a pendência. Cliques continuam sujeitos às permissões da operação.
