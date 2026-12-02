# Instalação do Harness no Linux

Use Python 3.11 ou superior. A instalação padrão inclui Qt Widgets e reconhecimento de voz. O terminal funciona em ambiente headless e inicializa os componentes de voz quando solicitado. Para conversar, configure um endpoint Ollama ou OpenAI-compatible acessível e um modelo já oferecido pelo serviço.

## Instalação por usuário

Dentro de um checkout, com pipx disponível:

```sh
pipx install .
assistente --version
assistente setup
assistente doctor --details
```

Com os módulos opcionais, use `pipx install '.[full]'`. Em um ambiente virtual dedicado:

```sh
python3 -m venv ~/.local/share/assistente-venv
~/.local/share/assistente-venv/bin/python -m pip install .
~/.local/share/assistente-venv/bin/assistente setup
```

O mesmo instalador aceita o arquivo `assistente_ia-0.7.0-py3-none-any.whl` no lugar de `.`. Com o módulo de desenvolvimento `build` disponível, use `python -m build` para gerar wheel e sdist. Para validar a independência do checkout, instale o wheel em um ambiente virtual novo e rode seu comando a partir de outro diretório.

Confira o destino de `command -v assistente` antes de instalar com pipx. Se o comando já estiver ocupado, use o caminho completo do ambiente virtual dedicado. Se escolher trocar o atalho, preserve o anterior sob outro nome antes de expor o console novo. O pipx informa o diretório de exposição e o ajuste de PATH necessário. Confirme que o terminal encontra o console esperado com `command -v assistente` e `assistente doctor`.

## Modos e caminhos

| Área | Desenvolvimento | Instalado |
| --- | --- | --- |
| Entrada padrão | `venv/bin/python main.py` ou `scripts/assistente` | Console `assistente` do pacote |
| Configuração | `config/` | `${XDG_CONFIG_HOME:-~/.config}/assistente-ia/` |
| Dados | `data/` | `${XDG_DATA_HOME:-~/.local/share}/assistente-ia/` |
| Estado | `logs/` | `${XDG_STATE_HOME:-~/.local/state}/assistente-ia/` |
| Cache | `data/` | `${XDG_CACHE_HOME:-~/.cache}/assistente-ia/` |

As opções `--mode development` e `--mode installed` selecionam explicitamente o modo. Use o checkout para executar em desenvolvimento. Opções como `--config-dir /caminho/absoluto` prevalecem sobre o modo e as variáveis XDG. As outras opções são `--data-dir`, `--state-dir` e `--cache-dir`. XDG vazio ou relativo usa o padrão Linux. Use diretórios dedicados e distintos na instalação. O diretório atual serve para interpretar argumentos de origem explícitos como `restore ./backup`.

O diretório de dados contém SQLite, downloads, relatórios e perfis dedicados. O estado instalado usa `logs/` para o log operacional e `backups/` para snapshots. Binários Playwright gerenciados ficam no cache, a menos que o operador configure outro caminho. As pesquisas e sondagens estáticas atuais usam caches em memória. Os diretórios são criados conforme o uso. Sessões temporárias evitam persistir histórico, memória e log de execução. Artefatos explicitamente solicitados e autorizados seguem a política de suas operações.

Em modo instalado, uma instalação normal tem código próprio. `pip install -e .` é uma escolha de desenvolvimento que carrega código do checkout. A entrada de console de uma instalação editável continua adotando XDG por padrão. Para experimentar o checkout com configuração própria, prefira chamar `main.py`.

## Setup e operação

O setup permite cadastrar provedor, escolher modelo por responsabilidade, selecionar perfil, revisar módulos, definir navegador e revisar políticas. A descoberta consulta a instância selecionada somente após confirmação. Novas instalações começam com configuração segura e sem modelo ativo. Use `assistente setup --non-interactive` para aplicar esse ponto de partida ou acrescente `--from-config /caminho/absoluto` para arquivos preparados. Inclua os JSONs centrais e os prompts referenciados. Preferências opcionais de voz e GUI assumem seus padrões quando ausentes. Autorizações de provedor remoto e navegador nativo devem estar declaradas explicitamente nos arquivos preparados.

Uma configuração existente é revisada em modo interativo. O resumo precede a gravação e a aplicação preserva os arquivos existentes em um backup privado. O arquivo `settings.json` indica o esquema. Configurações incompatíveis exigem correção manual antes da reconfiguração.

```sh
assistente config path
assistente config validate
assistente providers
assistente models
assistente models refresh
assistente doctor --details
```

A consulta `models refresh` usa somente as instâncias com descoberta habilitada. Revise `providers.json` e `models.json` antes de consultar endpoints remotos. Veja [configuração manual](CONFIGURATION.md) e [políticas de operação](PERMISSIONS.md).

## Extras

| Extra | Dependências diretas | Capacidade |
| --- | --- | --- |
| `internet` | DDGS, Beautiful Soup, Trafilatura | Pesquisa DDGS e extração HTML |
| `browser` | Playwright | Navegador controlado |
| `pdf` | PyMuPDF | Leitura e renderização de PDF |
| `voice` | SoundDevice, Faster Whisper, CTranslate2, PyAV e NumPy | Captura e STT local |
| `full` | Agrega os quatro extras | Conjunto completo |

Wikimedia, GitHub e o cliente HTTP têm implementação com a biblioteca padrão. Desktop e terminal usam aplicativos e utilitários Linux detectados sob demanda. Visão usa um modelo compatível e a fonte da imagem disponível. Navegador gerenciado exige instalação explícita dos binários no caminho configurado em `browser_binaries`. Consulte [navegador](BROWSER.md) e [internet](INTERNET.md).

## Atualização e recuperação

Guarde um snapshot antes de atualizar. Use `pipx upgrade assistente-ia` se o pipx conservar acesso à origem registrada. Para outro wheel local, instale a nova versão com o ambiente Python dedicado usando `python -m pip install --upgrade /caminho/novo.whl`. Para o checkout, atualize o código pelo seu fluxo Git e reinstale os extras apenas quando as dependências mudarem. Use `doctor` e `config validate` após a troca. Se o diagnóstico indicar evolução do esquema, revise com `setup`. Preserve um wheel anterior para recuperação e use o snapshot se a versão anterior exigir outro esquema.

Use `pipx uninstall assistente-ia` ou `/caminho/venv/bin/python -m pip uninstall assistente-ia` para desinstalar o pacote. Configuração, banco, logs, cache e demais dados do Harness ficam fora do ambiente Python.

A instalação de desenvolvimento pode ser copiada para destinos novos com `assistente migrate ~/assistente-ia --dry-run`. Veja o [guia de dados](BACKUP.md) para conferir arquivos, conflitos e as opções de cópia.

## Reproduzir a validação

Execute `venv/bin/python -m unittest discover -s tests -v`, `python -m pip check` no ambiente instalado e `git diff --check` no checkout. Para testar a primeira execução, aponte as quatro variáveis XDG para diretórios absolutos novos, entre em uma pasta fora do checkout e execute `setup --non-interactive`, `doctor --details` e `config validate` pelo console do ambiente de teste.

As integrações opcionais usam `OLLAMA_INTEGRATION=1` para um Ollama local com modelo já disponível, `BROWSER_INTEGRATION=1` para Chromium gerenciado e fixtures em loopback, e `WEB_INTEGRATION=1` para serviços e arquivos públicos. Confira os roteiros do [README](../README.md) antes de ativá-las. Um ambiente com variáveis gráficas removidas verifica o fluxo headless no Linux em uso. Repita separadamente nas distribuições e arquiteturas que pretende suportar.

Use `assistente skills` após o setup para conferir a instalação padrão e as limitações locais de cada capacidade. Consulte [Skills](SKILLS.md).

## Extra de voz

A instalação padrão declara `PySide6-Essentials`, `sounddevice`, `faster-whisper` e `numpy`. O primeiro disponibiliza `PySide6.QtWidgets` com Shiboken, e Faster Whisper resolve CTranslate2, PyAV e ONNX Runtime. `voice` permanece como alias de compatibilidade e `full` adiciona as capacidades opcionais de internet, navegador e PDF. PortAudio e as bibliotecas da plataforma gráfica são dependências nativas. O wheel inclui os templates `voice.json` e `gui.json`. Os pesos do STT são gerenciados à parte. Consulte [interface gráfica](GUI.md) e [voz](VOICE.md).
