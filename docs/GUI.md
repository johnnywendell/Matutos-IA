# Interface gráfica do Harness

Atualize o ambiente virtual e abra a janela a partir do checkout.

```sh
venv/bin/python -m pip install .
venv/bin/python main.py --gui
venv/bin/python main.py --gui --model 9b
venv/bin/python main.py --gui --temporary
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
- Em **Configurações → Voz**, ajuste a entrada, o modelo local, o idioma, as threads e o modo inicial de edição da revisão para a execução atual. O envio continua explícito. Preferências persistentes de voz seguem no arquivo `voice.json` ou no setup. A aparência e as dimensões são gravadas em `gui.json` pela infraestrutura de configuração do Harness.

## Validação manual do operador

1. Abra a GUI no desktop e redimensione a janela. Confira foco por Tab, tema, escala e seleção de texto. Envie uma mensagem com Shift+Enter e Enter.
2. Crie uma conversa, dê um nome, alterne 9B e 14B e confirme que o histórico continua acessível. Retome a sessão pela lista e teste uma conversa temporária.
3. Solicite uma operação autorizável de baixo impacto, por exemplo `nproc` em `/tmp` se o perfil habilitar a ferramenta de terminal. Recuse a primeira solicitação. Confira os argumentos antes de aprovar uma nova tentativa. Repita e use o cancelamento enquanto o diálogo estiver aberto.
4. Selecione o microfone e um modelo local. Fale em português, inclua um termo como NVIDIA ou React Native e faça uma pausa natural. Confirme os estados de captura e transcrição. Edite, descarte, regrave e envie em tentativas separadas. Teste o cancelamento e o fechamento durante captura.
5. Compare a transcrição em quatro e oito threads sob condições semelhantes e confirme que a preferência persistente de voz continuou como estava.
