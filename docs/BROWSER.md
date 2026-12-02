# Navegador nativo

O Harness usa Playwright para controlar um navegador convencional. Na instalação atual, Chrome abre em janela visível e recebe a interação manual na mesma janela. O contexto padrão é descartável e separado do perfil de uso pessoal.

## Configuração

Em `config/internet.json`, `browser_engine: "chromium"` com `browser_channel: "chrome"` seleciona o Chrome instalado. Com canal `null`, o motor Chromium usa o binário gerenciado do Playwright. Firefox exige `browser_engine: "firefox"`, canal `null` e um binário Firefox compatível com Playwright. Ajuste `headless`, `browser_timeout`, `browser_viewport`, `browser_locale` e `browser_binaries` conforme o ambiente.

A primeira operação de início ou navegação pode solicitar aceite temporário da rede nativa. A mesma operação prossegue após aprovação, e o aceite vale até fechar o contexto. O setup e a central **Internet e navegador** também oferecem aceite persistente em `internet.json`. Na CLI use `web-config status` ou `web-config set` com as opções em JSON. No desenvolvimento, um valor explícito prevalece sobre o arquivo legado `data/browser-native-network-consent`. [Matriz de capacidades e roteiro físico](RELEASE-FIX-003.md)

Com `persistent_profiles: true`, a CLI pode selecionar `/browser profile NOME` para usar um perfil dedicado. `/browser profile temporary` volta ao descartável. A exclusão de perfis dedicados exige confirmação. Sessões temporárias usam exclusivamente perfis descartáveis.

O navegador padrão do desktop atende `abrir_site`. O navegador controlado usa o motor e o canal de `internet.json`. Em servidor sem sessão gráfica, configure `headless: true`. Em uma sessão aberta, `/browser hide` solicita o modo headless após fechar as abas. `/doctor` diferencia binário localizado, sessão gráfica acessível e aceite de rede. A inicialização do motor é a verificação efetiva do binário e das bibliotecas. Pesquisa e leitura HTTP têm caminhos próprios.

## Operação

Inicie com `venv/bin/python main.py --temporary`. Use `/browser open URL`, `/browser current`, `/browser tabs`, `/browser inspect`, `/browser search TERMO`, `/browser back`, `/browser forward`, `/browser reload`, `/browser screenshot` e `/browser close`. Para trocar entre `/browser show` e `/browser hide`, feche primeiro a instância. O `/help` lista os comandos.

`/browser diagnostics` reúne motor, canal, perfil, última ação, status HTTP observado na navegação e contagens de falhas. Eventos de rede brutos e valores de formulários ocultos ficam fora do diagnóstico. A automação valida URLs de navegação e controles antes de agir. Voltar e avançar exigem que o motor exponha o destino do histórico para validação. O Chrome pode ocultar entradas de outra origem pela Navigation API.

Os locators retornam controles com referências por aba e documento. Uma nova inspeção preserva IDs ainda válidos. A operação revalida o nó e usa a espera nativa do Playwright. A ferramenta de pesquisa preenche, verifica o valor, envia no controle real e confirma a mudança de resultados. Formulários desconhecidos e controles cujo envio depende de JavaScript exigem revisão. Visão local pode sugerir o controle, cuja identidade ainda é verificada no DOM.

## Roteiro manual

1. Abra Google, localize a caixa e digite construção civil em turno separado. Confira o valor antes de enviar. Se aparecer página de verificação, registre a limitação.
2. Pesquise Godot Engine no YouTube, liste três títulos, troque o termo e abra um vídeo. Confira a URL e o título da página aberta.
3. No GitHub, revise o clique de abertura e o envio da busca. Abra um repositório retornado. Refaça o fluxo recusando o clique.
4. Navegue em outro site público, abra um link encontrado na inspeção e leia a página renderizada. Consulte informações do Linux e retome a aba.
5. Execute `BROWSER_INTEGRATION=1 venv/bin/python -m unittest discover -s tests -v` para exercitar as fixtures nativas. Ative também `WEB_INTEGRATION=1` para integrações públicas.

## Validação da versão

| Caso | Chrome isolado, contexto descartável | BrowserService direto |
| --- | --- | --- |
| Google | Campo pronto em 0,61 / 0,47 s. O valor foi confirmado. Dois envios ficaram sem resultados verificáveis. | Campo pronto em 0,82 s. O valor foi confirmado. O envio ficou sem resultados verificáveis. |
| YouTube | Campo pronto em 1,00 / 0,62 s. Uma rodada exibiu resultados em 2,77 s no total. A outra atingiu o limite de espera. | Campo pronto em 1,81 s. O envio e a verificação levaram 1,48 s. |
| GitHub | Busca e abertura do repositório em 5,03 s. | Campo pronto em 3,80 s. O envio e a verificação levaram 1,59 s. A abertura do repositório foi confirmada. |

No Harness, o Google preencheu construção civil e chegou à página de verificação do site em `/sorry/index`. Voltar restaurou a página inicial. No YouTube, Godot Engine retornou títulos, a troca para jogos de estratégia alterou os resultados, e a URL, o título e o elemento de vídeo confirmaram a abertura da página de um resultado. Isso verifica a página, enquanto a reprodução completa fica fora deste teste. No GitHub, a busca e a abertura autorizadas confirmaram Coding-Solo/godot-mcp. A rodada separada de recusa parou no acionador da busca.

IETF, W3C e GNU tiveram navegação, localização, clique e leitura confirmados sem seletores dedicados. A continuidade foi exercitada em turnos separados e numa alternância entre YouTube e consulta de RAM. O PDF de teste do W3C foi baixado, verificado por SHA-256 e relido.

Os fluxos principais usaram ferramentas determinísticas. Os dois perfis executaram inspeção semântica no RFC Editor. O 9b levou 7,21 s, com duas chamadas e 3.267/154 tokens de entrada/saída. O 14b levou 14,55 s, com duas chamadas e 2.851/153 tokens. Firefox não foi validado com um binário compatível com Playwright nesta rodada.
