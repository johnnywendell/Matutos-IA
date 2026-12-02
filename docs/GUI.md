# Interface gráfica do Harness

Depois do setup inicial, abra a janela a partir do checkout. O extra gui instala apenas a pilha gráfica. Use full para ter também voz, web, navegador e PDF.

```sh
.venv/bin/python -m pip install ".[gui]"
.venv/bin/python main.py --mode installed --gui
.venv/bin/python main.py --mode installed --gui --temporary
```

No pacote instalado use `assistente --gui` com os caminhos XDG. `--agent PERFIL` seleciona o agente e `--resume ID` retoma uma sessão dele. As opções `--config-dir`, `--data-dir`, `--state-dir` e `--cache-dir` têm o mesmo efeito que no terminal. Execute o comando sem `--gui` para abrir a CLI.

## Dependências nativas

`assistente doctor` informa a presença dos plugins Qt, tenta inicializar as plataformas anunciadas em subprocesso e mostra as faltas detectadas. Wayland é tentado primeiro quando anunciado, seguido de X11. `QT_QPA_PLATFORM=xcb` e `QT_QPA_PLATFORM=wayland` escolhem a plataforma explicitamente. `QT_QPA_PLATFORM=offscreen` serve para testes. A GUI trabalha com escala e tema do Qt. Posicionamento inicial fica a cargo do compositor.

| Distribuição | PortAudio | Bibliotecas comuns de X11 | Wayland |
| --- | --- | --- | --- |
| Manjaro/Arch | `portaudio` | `xcb-util-cursor`, `libxkbcommon-x11`, `libglvnd` | `wayland`, `libglvnd` |
| Debian/Ubuntu | `libportaudio2` | `libxcb-cursor0`, `libxkbcommon-x11-0`, `libgl1` | `libwayland-client0`, `libegl1` |
| Fedora | `portaudio` | `xcb-util-cursor`, `libxkbcommon-x11`, `libglvnd-glx` | `wayland-libs`, `libglvnd-egl` |

Peça ao administrador para instalar apenas os pacotes ausentes pelo gerenciador da distribuição. `assistente voice devices` enumera as entradas disponíveis sem gravar. `assistente voice models` verifica os pesos existentes. A instalação de dependências Python e o setup dispensam pesos, microfone e conexão com a sessão gráfica.

## Uso

- Selecione o modelo ou agente na barra superior. **Consultar modelos** consulta os provedores configurados sem iniciar inferência. A troca de modelo mantém o histórico e o agente atuais.
- Use **Nova conversa**, clique numa sessão salva ou use **Pesquisar** e **Renomear**. **Configurações → Conversa temporária** inicia uma conversa em memória. A troca de agente muda o conjunto de sessões disponível.
- Escreva no campo de mensagem e pressione Enter para enviar. Shift+Enter insere linha. Selecione e copie mensagens e blocos de código no histórico. Links permitem copiar o endereço.
- Clique numa entrada de ferramenta para conferir o resultado. Uma solicitação de abertura entregue ao sistema pode ter verificação de janela indisponível. Para autorizar, confira a finalidade e os argumentos, depois escolha **Autorizar**, **Recusar** ou **Cancelar turno**. O diálogo expira após 120 segundos.
- Clique em **Microfone** para preparar o modelo e iniciar cada captura. Após a liberação da entrada, revise e edite o texto, envie, descarte ou regrave. O botão **Cancelar** sinaliza interrupção ao Harness. Um backend ocupado pode precisar concluir antes de liberar seus recursos.
- Abra **Voz** no seletor lateral para ajustar entrada, modelo, idioma, execução, compute type, threads, limites de captura e revisão. **Configurar voz** aplica os valores nesta execução, com opção explícita de salvar em `voice.json`. **Testar microfone** mostra a transcrição e as métricas localmente, sem iniciar um turno.
- Abra **Geral e aparência** para ajustar o tema, a fonte e as dimensões, gravadas em `gui.json`. A aparência entra em vigor na janela atual.

## Central administrativa

| Área | Operações |
| --- | --- |
| Skills e ferramentas | Marcar ou desmarcar a habilitação. Filtrar ferramentas por Skill e consultar esquema, permissão base e todos os bloqueios da linha. |
| Permissões | Editar regras individuais `allow`, `ask` e `deny`, restaurar a herança, aplicar ou descartar o lote. A confirmação apresenta as mudanças. |
| Modelos e provedores | Consultar catálogo, aliases, parâmetros e disponibilidade observada. Consultar provedores mediante confirmação, selecionar um modelo na conversa e editar parâmetros persistentes. |
| Agentes | Consultar e editar perfis existentes e instruções em arquivos de prompt editáveis. |
| Memórias | Pesquisar, consultar origem, criar, editar e excluir pelas autorizações do Harness e no escopo do agente atual. |
| Diagnóstico e ajuda | Atualizar informações locais, copiar relatório sanitizado e consultar a ajuda por comando e copiar exemplos sem executar. |

As caixas de seleção mostram a edição assim que ela é preparada. **Aplicar** grava a configuração com backup e atualiza os estados, e **Descartar** recupera os valores da última consulta. Ao trocar de página com edições pendentes, escolha **Salvar**, **Descartar** ou **Permanecer**. Disponibilidade, elegibilidade e permissões refletem a configuração publicada. Uma ferramenta pode continuar indisponível se sua Skill estiver desabilitada, se faltar uma dependência ou se houver restrições de agente ou de autorização.

Alterações em Skills, ferramentas e permissões são aplicadas entre turnos. A CLI consulta e edita os mesmos flags com `assistente skills` e `assistente tools`. Use `info ID` para consultar e `enable ID` ou `disable ID` para preparar uma alteração com confirmação no terminal. Alterações persistentes de agentes, provedores, modelos e limites gerais precisam de reinício na GUI e podem ser carregadas na CLI com `/config reload`. Em caso de conflito com outro processo, descarte e atualize a página para revisar a configuração atual.

Clique com o botão direito em uma conversa para arquivar, desarquivar ou solicitar exclusão. Sessões novas podem receber um título local a partir da primeira mensagem. **Copiar resposta** coloca o Markdown da resposta na área de transferência. A seleção convencional copia o texto visível.

## Solução de problemas

- **Downloads** usa o caminho existente informado ou o diretório configurado em `xdg-user-dir DOWNLOAD` para a referência `@downloads`. A resposta indica quando o lançador aceitou o pedido. A confirmação visual depende do desktop.
- **Abrir um site** usa a ferramenta de abertura de URL do desktop. Para inspecionar páginas, interagir com controles ou manter uma aba gerenciada, solicite o navegador controlado explicitamente e consulte a disponibilidade do motor, o aceite de rede e as permissões.
- Se o áudio apresentar tempo limite de enumeração, compare **Voz** com `assistente voice devices` usando o mesmo interpretador e sessão gráfica. Confira a entrada selecionada e o acesso do processo ao servidor de áudio. Se a falha indicar um componente Python, consulte a classe da exceção e a distribuição correspondente em **Diagnóstico**. Se o erro ocorrer ao abrir o modelo, confira os pesos locais, a execução CPU/CUDA e o compute type.

## Ativação por voz

A página **Ativação por voz** mostra o estado do detector Matuto e permite preparar os extratores, configurar os limites de captura, a submissão e os sinais opcionais. Os ajustes ficam pendentes até **Aplicar**. A barra de status mostra a espera e os estágios do turno, com controle de pausa para o microfone de ativação. Veja [preparação e aceitação no desktop](VOICE.md#ativação-com-matuto).

## Validação manual do operador

1. Abra a GUI no desktop e redimensione a janela. Confira foco por Tab, tema, escala e seleção de texto. Envie uma mensagem com Shift+Enter e Enter.
2. Crie uma conversa, dê um nome, alterne 9B e 14B e confirme que o histórico continua acessível. Retome a sessão pela lista e teste uma conversa temporária.
3. Solicite uma operação autorizável de baixo impacto, por exemplo `nproc` em `/tmp` se o perfil habilitar a ferramenta de terminal. Recuse a primeira solicitação. Confira os argumentos antes de aprovar uma nova tentativa. Repita e use o cancelamento enquanto o diálogo estiver aberto.
4. Selecione o microfone e um modelo local. Fale em português, inclua um termo como NVIDIA ou React Native e faça uma pausa natural. Confirme os estados de captura e transcrição. Edite, descarte, regrave e envie em tentativas separadas. Teste o cancelamento e o fechamento durante captura.
5. Teste **Voz → Testar microfone** e confirme que a transcrição fica na central. Compare configurações temporárias antes de salvar.
6. Peça para abrir Downloads e YouTube, confira o resultado na janela externa e verifique o cartão da ferramenta. Solicite o navegador controlado em outro turno, recuse uma operação e envie uma mensagem sobre outro assunto.
7. Confira tabelas e listas em respostas consecutivas, compare a seleção com **Copiar resposta** e volte ao chat depois de visitar as páginas administrativas.
8. Abra e feche a GUI várias vezes após usar chat, voz, pesquisa e navegador, incluindo uma aba ativa e uma autorização em espera. Confira se o processo encerra e se o terminal fica livre do erro de callback.
9. Em um perfil de teste, alterne uma Skill e uma ferramenta, altere uma permissão para `deny` e confira que a operação permanece bloqueada. Carregue a configuração na CLI e verifique os mesmos estados.

## Dependências opcionais

O diagnóstico mostra separadamente se o pacote Playwright está instalado, se o binário do motor foi localizado e se o navegador está ativo. Para pacote ausente, instale o extra `browser` no mesmo ambiente Python usado para abrir a GUI. Para binário gerenciado ausente, consulte o caminho `browser_binaries` e o motor em uso antes de executar a instalação do Playwright descrita no [guia do navegador](BROWSER.md). Para PyMuPDF ausente, instale o extra `pdf`. Use o extra `internet` se precisar de busca DDGS ou extração de texto de HTML. A habilitação das capacidades e as permissões continuam em `tools.json`, no perfil do agente e em `permissions.json`.

A página **Internet e navegador** permite revisar a ativação web, os grupos, o motor, o cache, os aliases públicos e o aceite persistente. O diálogo de aceite temporário mantém a chamada aguardando a decisão. **Diagnóstico** reúne estado efetivo, perfil ativo e motivo dos bloqueios. [Roteiro físico e matriz de autorização](RELEASE-FIX-003.md)
