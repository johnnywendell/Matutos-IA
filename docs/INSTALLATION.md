# Instalação no Linux

O MVP 0.8.0 é experimental. O Harness pode abrir a CLI e, com o extra gráfico, a GUI sem um modelo selecionado. A conversa precisa de um servidor de inferência e de um modelo previamente disponível nesse servidor.

## 1. Prepare o sistema

Use Python 3.14 ou 3.11 para reproduzir a validação deste MVP. O projeto declara Python 3.11 ou posterior e o pip seleciona wheels compatíveis. A [matriz de validação](RELEASE-001.md) mostra quais combinações foram executadas. Use um Python com `venv` e `pip` e um Linux com glibc. O wheel Qt x86-64 resolvido nos testes exige glibc 2.34 ou posterior.

O pip instala bibliotecas Python no ambiente virtual. O Python do sistema, Git, bibliotecas gráficas e PortAudio vêm da distribuição. Se precisar dos componentes nativos abaixo, peça ao administrador para executar o comando correspondente. Estes são exemplos de preparação por família. Confira os nomes dos pacotes e as versões do Python na sua distribuição antes de instalar.

| Família | Preparação nativa para desktop, áudio e venv |
| --- | --- |
| Arch e Manjaro | `pacman -S git python portaudio xcb-util-cursor libxkbcommon-x11 wayland libglvnd` |
| Debian e Ubuntu | `apt install git python3 python3-venv libportaudio2 libxcb-cursor0 libxkbcommon-x11-0 libwayland-client0 libegl1 libgl1` |
| Fedora | `dnf install git python3 portaudio xcb-util-cursor libxkbcommon-x11 wayland-libs libglvnd-egl libglvnd-glx` |

Para X11, o plugin Qt usa XCB e as bibliotecas associadas. O diagnóstico mostra quais bibliotecas estão faltando. No Wayland, execute dentro da sessão gráfica, com a biblioteca cliente Wayland disponível. O Harness tenta Wayland e X11 quando ambos estão anunciados. Em servidor sem desktop, use a CLI sem `--gui`. `QT_QPA_PLATFORM=offscreen` serve para testes. Ferramentas de desktop podem usar GIO e xdg-utils da distribuição. Uma máquina sem microfone pode usar texto, diagnóstico e, com pesos locais, transcrição de WAV. GPU NVIDIA e CUDA são opcionais. A ativação Matuto usa CPU. [Requisitos Linux do Qt](https://doc.qt.io/qtforpython-6/overviews/qtdoc-linux-requirements.html)

## 2. Clone e instale

Após publicação, copie a URL HTTPS do GitHub e use-a no lugar de `URL_DO_REPOSITORIO`.

```sh
git clone URL_DO_REPOSITORIO assistente-ia
cd assistente-ia
python3 --version
python3 -m venv .venv
.venv/bin/python -m pip install ".[full]"
.venv/bin/assistente setup --non-interactive
.venv/bin/assistente doctor
```

Execute o setup inicial em um diretório de configuração novo. Rode `.venv/bin/assistente setup` para revisar uma instalação existente, com confirmação e backup. Caso queira apenas a CLI, use `.venv/bin/python -m pip install .`. Os extras são `gui`, `voice`, `internet`, `browser` e `pdf`. Para desenvolvimento e empacotamento, use `.venv/bin/python -m pip install -e ".[dev]"`.

### Chromium opcional

O extra `browser` instala a biblioteca Python e o driver Playwright. Se usar o Chromium gerenciado, instale o binário no mesmo cache que o Harness. A linha abaixo usa o caminho XDG padrão. Se você configurou outro cache ou `browser_binaries`, consulte `doctor` e use o caminho efetivo. Primeiro use `--dry-run` para conferir os destinos.

```sh
PLAYWRIGHT_BROWSERS_PATH="${XDG_CACHE_HOME:-$HOME/.cache}/assistente-ia/playwright" .venv/bin/python -m playwright install --dry-run chromium
PLAYWRIGHT_BROWSERS_PATH="${XDG_CACHE_HOME:-$HOME/.cache}/assistente-ia/playwright" .venv/bin/python -m playwright install chromium
```

Se as bibliotecas de sistema estiverem faltando, consulte a lista de sistemas suportados pelo Playwright. Em Debian ou Ubuntu suportado, o administrador pode usar `.venv/bin/python -m playwright install-deps chromium` sob seu controle. Em Arch/Manjaro e Fedora, use o gerenciador local e os diagnósticos do Playwright. Escolha Chromium no `setup` interativo para revisar o aceite de rede nativa. A leitura HTTP do Harness tem política própria e pode ser usada separadamente. [Instalação de navegadores Playwright](https://playwright.dev/python/docs/browsers)

## 3. Prepare o provedor por fora do Harness

Instale o Ollama pelo procedimento oficial para Linux, caso seja o provedor que você escolheu. Inicie a instância local conforme sua instalação. Se o serviço já estiver ativo, passe direto para `ollama list`. Escolha uma tag compatível com sua memória e, para uso de ferramentas, com suporte a chamadas de funções. Verifique os termos do modelo. [Instalação oficial do Ollama no Linux](https://docs.ollama.com/linux)

```sh
ollama serve
```

Em outro terminal, use os comandos abaixo, trocando `MODELO:TAG` pela escolha do operador. O comando `pull` realiza o download explicitamente no Ollama.

```sh
ollama pull MODELO:TAG
ollama list
.venv/bin/assistente doctor --providers
.venv/bin/assistente models refresh
```

O setup padrão cria uma entrada local em `http://127.0.0.1:11434`, sem escolher modelo. Use **Consultar modelos** na GUI ou `/models refresh` no terminal e selecione um retorno pelo seletor ou `/model ollama_local/MODELO:TAG`. Para salvar um modelo principal, execute `.venv/bin/assistente setup`, mantenha o provedor e revise a seleção para a responsabilidade `default`. Para endereço local personalizado, escolha `ollama-local` no setup e informe a URL incluindo a porta. Configurações de servidores compatíveis e HTTPS remoto exigem as permissões existentes. Consulte [configuração dos provedores](CONFIGURATION.md).

O diagnóstico padrão é local. `doctor --providers` e a consulta explícita de modelos fazem requisições aos catálogos configurados para descoberta. A consulta distingue conexão recusada, timeout, resposta sem modelos e modelos configurados que sumiram do catálogo. Ela consulta o endpoint de listagem. [API de modelos do Ollama](https://docs.ollama.com/api/tags)

## 4. Execute

```sh
.venv/bin/assistente
.venv/bin/assistente --gui
.venv/bin/python main.py --mode installed
.venv/bin/python main.py --mode installed --gui
```

O console instalado funciona a partir de qualquer diretório usando o caminho absoluto do executável do venv. Também é possível chamar `main.py` por caminho absoluto. `--mode installed` usa os diretórios XDG independentemente da configuração de checkout existente. Um checkout contendo ajustes de desenvolvimento em `config/settings.json` mantém o modo de desenvolvimento como padrão de `main.py`. O comando instalado sempre usa XDG por padrão.

| Área | Modo instalado | Desenvolvimento explícito |
| --- | --- | --- |
| Configuração | `${XDG_CONFIG_HOME:-~/.config}/assistente-ia` | `config/` |
| Dados, sessões e pesos locais | `${XDG_DATA_HOME:-~/.local/share}/assistente-ia` | `data/` |
| Estado, logs e backups de configuração | `${XDG_STATE_HOME:-~/.local/state}/assistente-ia` | `logs/` |
| Cache e binários Playwright | `${XDG_CACHE_HOME:-~/.cache}/assistente-ia` | `data/` |

As opções `--config-dir`, `--data-dir`, `--state-dir` e `--cache-dir` aceitam caminhos absolutos dedicados. Use diretórios próprios, graváveis, fora de links simbólicos para áreas do runtime. Os diretórios de execução são criados conforme a necessidade. Os templates da instalação ficam em `config/distribution/` no código-fonte e no pacote `assistente_defaults` no wheel. A instalação via pip não sobrescreve JSONs do operador.

### Áudio e modelos externos

`.venv/bin/assistente voice status` verifica o PortAudio, entradas, runtime ONNX e arquivos do Whisper e do Matuto. O extra `voice` instala bibliotecas Python. Os modelos de conversa ficam no provedor. Os pesos de transcrição e de detecção precisam vir de fonte autorizada e ficam nos dados do usuário, fora do venv. Para instalar pesos, testar um WAV e habilitar Matuto, consulte o [guia de voz](VOICE.md).

## 5. Empacote, atualize ou desinstale

Com o extra `dev` instalado, gere os artefatos com `.venv/bin/python -m build`. Para validar a instalação do wheel em outro venv, use:

```sh
python3 -m venv .venv-wheel
.venv-wheel/bin/python -m pip install "dist/assistente_ia-0.8.0-py3-none-any.whl[full]"
.venv-wheel/bin/python -m pip check
.venv-wheel/bin/assistente --version
```

Para atualizar a partir de um checkout revisado, faça primeiro um backup e execute `.venv/bin/python -m pip install --upgrade ".[full]"`. Confira com `.venv/bin/assistente config validate` e `.venv/bin/assistente doctor`. Consulte o [guia de backup e migração](BACKUP.md) antes de trocar de esquema ou migrar configurações preexistentes.

Para desinstalar apenas o Harness do venv, execute `.venv/bin/python -m pip uninstall assistente-ia`. O ambiente dedicado pode ser removido separadamente quando o operador decidir. Dados XDG, pesos externos, backups, o Ollama e caches do navegador exigem decisões separadas.

## Solução de problemas

| Sintoma | Verificação |
| --- | --- |
| O pip recusa a versão do Python ou compila uma biblioteca | Confira `python3 --version` e a arquitetura. Recrie o venv com Python 3.14 e uma combinação com wheels disponíveis. |
| A GUI falha ao carregar o Qt | Execute `.venv/bin/assistente doctor`. Confira o extra `gui`, a sessão Wayland/X11 e as bibliotecas apontadas na tentativa do plugin. |
| PortAudio ausente ou sem entradas | Confira a biblioteca nativa, o dispositivo padrão e a sessão de áudio em `.venv/bin/assistente voice status`. Use a captura WAV para verificar o STT separadamente. |
| Ollama indisponível, sem modelos ou com modelo removido | Confira porta e serviço com `doctor --providers`. Use `ollama list` e atualize o catálogo após disponibilizar ou selecionar um modelo. |
| Playwright está instalado e o binário aparece como ausente | Confira o valor de `PLAYWRIGHT_BROWSERS_PATH` usado na instalação, a revisão do navegador e as bibliotecas do sistema. |
| Setup recusa o diretório ou a escrita | Use o caminho informado em `.venv/bin/assistente config path`. Valide propriedade, permissão, XDG e ausência de links simbólicos. Use o setup interativo para preservar preferências. |
