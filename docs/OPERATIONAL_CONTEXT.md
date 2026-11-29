# Contexto operacional do navegador

O `WebService` possui um `OperationalContext` em memória vinculado à sessão. O estado combina a capacidade ativa, o objetivo previsto, etapas pendentes e verificadas, a última ação e as falhas com o estado atual do `BrowserManager`. O Playwright fornece a aba selecionada, atividade do contexto, origem, URL, título inspecionado e geração dos elementos. O estado de diagnóstico omite queries, fragmentos e os endereços de perfis persistentes.

## Ciclo de vida

A mesma sessão mantém o navegador controlado entre turnos, mesmo com o histórico omitido ou limpo do contexto do modelo. Ao trocar de sessão, o Harness fecha o Playwright, invalida os elementos e descarta o plano e o rascunho do campo. O PDF mais recente pode ser recuperado pelo registro persistente de downloads da mesma sessão. A recuperação de um turno interrompido segue o diário existente e exige autorização adicional para efeitos cujo resultado ficou desconhecido.

IDs de elementos valem para a inspeção, aba e página que os geraram. Navegação, nova inspeção, troca de aba e fechamento descartam referências. Antes de iniciar uma interação, o Harness confere a conexão do elemento ao DOM, seus atributos e a visibilidade. A busca de alto nível reinspeciona o campo sem reutilizar IDs anteriores. O termo preenchido fica disponível como rascunho apenas para pesquisa pública reconhecida na mesma aba, URL e geração de navegação.

## Seleção e conclusão

Pedido de abertura simples usa a ferramenta de desktop. Pedido de interação no navegador e continuação dependente da aba ativa priorizam Playwright. Pesquisa informativa usa os provedores. Um pedido sobre o sistema pode mudar de capacidade mesmo com uma aba aberta.

O Harness traduz padrões de navegação frequentes em etapas curtas verificadas pela ferramenta. Um pedido composto como abrir e pesquisar exige a página carregada e a evidência de resultados. Preencher confirma o valor do campo e mantém o envio pendente para uma solicitação posterior. O tutorial do Python exige link inspecionado, URL e título de tutorial. A síntese determinística desses fluxos evita chamadas adicionais ao modelo. Pedidos fora dos padrões usam o loop de ferramentas com schemas de navegação e um resumo compacto do estado.

A resolução aceita aliases de `config/sites.json` mencionados pelo usuário, URLs explícitas e fontes descobertas pelas ferramentas. Para um site fora do catálogo, o modelo pode obter uma referência pelo provedor e continuar no navegador. A pesquisa no site usa formulário GET reconhecido ou, quando o pedido permite, um template local com o termo codificado. A inspeção confirma destino, consulta e evidência de resultados. Erros, recusas e falta de evidência encerram etapas determinísticas com a pendência registrada.

## Comandos

- `/browser state` e `/browser current` mostram a instância e a aba atuais.
- `/browser elements` e `/browser inspect` inspecionam os controles da página.
- `/browser back`, `/browser forward`, `/browser reload` e `/browser search TERMO` usam a política das ferramentas correspondentes.
- `/browser screenshot` captura em memória e informa a referência.
- `/task status` exibe etapas e falhas. `/task cancel` descarta etapas pendentes e o rascunho local entre turnos.

## Limites

A inspeção abrange o documento principal. Widgets em iframes, formulários com JavaScript que não produzem uma navegação verificável, sites que dependem de sessão autenticada, CAPTCHA ou redes bloqueadas podem interromper o fluxo. Downloads baseados em link passam pela ferramenta dedicada. Eventos de download nativos do navegador permanecem bloqueados. A CLI executa um turno por vez e aceita `/task cancel` entre turnos.

O teto efetivo de entrada é o menor entre o limite global, `context_budget` do modelo e a estimativa para `num_ctx - num_predict`. A reserva cobre a geração. A contagem inclui schemas, mensagens, resultados e estado operacional. O estado recebe espaço quando cabe no orçamento e as etapas determinísticas usam diretamente o resultado estruturado. `/web stats` mostra métricas recentes em sessões persistentes.

## Validação manual

1. Inicie `venv/bin/python main.py --temporary --model 9b`. Repita com `--model 14b`.
2. Abra Python.org no navegador controlado. Em mensagens distintas, localize a barra, escreva Django, confira a URL com `/browser state`, envie a busca, mostre os resultados, volte e pesquise FastAPI.
3. Em uma nova sessão, peça para abrir o YouTube e pesquisar jogos MMORPG. Confira a URL e os títulos dos vídeos. Peça uma busca na Wikipédia por nome e repita pedindo interação com o formulário. A variante por formulário pode chegar diretamente ao artigo correspondente.
4. Em outra sessão, peça a navegação da página inicial de Python.org até o tutorial oficial. Confira URL e título. Peça a descrição de uma captura e depois a quantidade de RAM para testar a mudança de capacidade.
5. Baixe o PDF público de teste do W3C e confirme o download se solicitado. Em uma segunda mensagem, peça para ler o último PDF. Confira tamanho, SHA-256, texto e fonte.
6. Para a política de recusa, execute a suíte com `BROWSER_INTEGRATION=1 venv/bin/python -m unittest discover -s tests -v`. As fixtures mostram se a operação recusada gerou tráfego.
