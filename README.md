# Assistente IA 0.7.0

Infraestrutura Python para conectar modelos de IA às capacidades de computadores Linux. O Harness gerencia sessões, contexto, memória e políticas. O perfil pessoal acompanha a instalação e os adaptadores aceitam a API nativa do Ollama e APIs OpenAI Chat Completions compatíveis.

## Requisitos e início

Use Linux e Python 3.11 ou superior. Para uma instalação por usuário com pipx disponível, execute na raiz do checkout:

```sh
pipx install .
assistente setup
assistente doctor
assistente skills
assistente --gui
assistente
```

Em uma instalação existente, verifique primeiro `command -v assistente`. Para instalar em um ambiente virtual dedicado ou habilitar extras, consulte o [guia de instalação](docs/INSTALLATION.md).

Para desenvolver com os arquivos do próprio checkout:

```sh
cd ~/assistente-ia
venv/bin/python -m pip install .
venv/bin/python main.py --gui --model 9b
venv/bin/python main.py
venv/bin/python main.py --temporary --model 14b
```

O setup pode terminar antes da escolha do provedor e do modelo. Use `assistente models refresh` para consultar explicitamente os provedores configurados. O diagnóstico funciona sem consultas de inferência.

## Interface gráfica

Use `assistente --gui` para abrir a janela ou `assistente` para conversar no terminal. A janela inclui histórico, seleção de modelo e agente, revisão de voz e os próprios diálogos de autorização do Harness. Enter envia e Shift+Enter insere uma quebra de linha. Consulte [interface gráfica](docs/GUI.md) para dependências nativas e validação manual.

## Voz local

A instalação padrão inclui as bibliotecas de voz. Coloque os pesos autorizados no diretório de modelos local. Use `voice models` para conferir os pesos, `voice devices` para listar entradas, `--voice` para habilitar a interface e `/voice listen` para iniciar cada gravação. `/voice model NOME` troca o STT da sessão e `voice benchmark` compara modelos com os mesmos WAVs. Veja [instalação de voz, configuração e teste manual](docs/VOICE.md).

## Configuração e seleção

- Edite `config/providers.json` para configurar endpoints e `config/models.json` para ajustar aliases, responsabilidades, capacidades e geração.
- Edite `config/agents.json` e `config/prompts/` para definir perfis. Use `/agents`, `/agent ID` ou `--agent ID` para selecionar.
- Edite `config/tools.json` e `config/permissions.json` para controlar disponibilidade e autorização. [Configuração](docs/CONFIGURATION.md) · [Permissões](docs/PERMISSIONS.md).
- Edite `config/settings.json` para ajustar limites, diagnóstico e caminho do banco. Use `config/internet.json` para ajustar pesquisa, leitura HTTP e navegador. [Navegador](docs/BROWSER.md).
- Use `config/system.json` para detecção local e preferências de aplicativos. Execute `/doctor` para verificar dependências, hardware e sessão gráfica. [Guia Linux](docs/LINUX.md).

Use `/models refresh` para descobrir modelos e `/model MODELO` para selecionar por identidade ou alias. Os aliases `9b` e `14b` fazem parte da configuração inicial. Use `/model role reasoning` para selecionar pela responsabilidade, `/model info` para conferir capacidades e `/model benchmark MODELO` para um teste textual com dados sintéticos. A troca preserva o histórico da sessão e limpa ajustes temporários. Ctrl+C interrompe o turno. Use `/exit` para sair.

## Sessões e memória

Por padrão, cada início cria uma sessão no SQLite local. Use `/session` para ver o ID, `/sessions` para listar, `/resume ID` para retomar, `/new` para criar outra e `/rename TÍTULO` para identificar a conversa. `/archive ID` retira a sessão do uso corrente e `/unarchive ID` permite retomá-la. `/delete ID` solicita confirmação. `/history` exibe o histórico e `/search TERMO` pesquisa mensagens. `/clear` reinicia o contexto a partir dali e preserva o histórico no banco.

Experimente “Lembre que prefiro Firefox como navegador”, confira os argumentos e confirme a gravação. Abra outra sessão e pergunte “Qual navegador eu prefiro?”. Use `/memories`, `/memory search TERMO`, `/memory show ID`, `/memory archive ID`, `/memory delete ID` e `/memory stats` para administrar memórias. Excluir memória não altera o histórico de conversas.

`/think on`, `/think off` e `/temperature VALOR` ajustam a sessão. `/context` distingue estimativas de tokens medidos. `/metrics` mostra a sessão com requisições recentes e `/stats` agrupa as medidas por modelo no agente. Tempos reportados pelo provedor e medidos pelo Harness aparecem separadamente.

```sh
~/assistente-ia/scripts/assistente --model 14b
~/assistente-ia/scripts/assistente --resume ID
~/assistente-ia/scripts/assistente --temporary
~/assistente-ia/scripts/assistente --temporary --read-memories
```

O modo temporário conserva a conversa em RAM e não grava conversas, métricas, memória ou logs de execução. A última opção autoriza leitura de memórias existentes sem registrar acesso. Sem essa opção, o programa temporário não abre o banco.

## Banco e backup

O SQLite fica em `data/assistant.db` no desenvolvimento e em `$XDG_DATA_HOME/assistente-ia/assistant.db` na instalação. Use `assistente backup` para gerar uma cópia consistente com configuração, prompts e banco. O comando interno `/backup` continua criando um snapshot do banco. Consulte [backup, restauração e migração](docs/BACKUP.md).

## Exemplos

- Qual é meu sistema operacional?
- Informe meu processador, placa de vídeo e a memória RAM disponível.
- Abra minha pasta pessoal no gerenciador de arquivos.
- Abra o navegador na página https://www.google.com.
- Execute `uname -a` na minha pasta pessoal.
- Abra a pasta de teste e informe a quantidade de RAM do computador.

Aberturas gráficas informam o estado do pedido ao sistema. Arquivos e comandos de terminal exigem confirmação. A abertura de URLs segue a política de `desktop.open_website`. O terminal aceita as combinações de diagnóstico exibidas em `/tools`.

## Internet

O módulo web oferece pesquisa, leitura estruturada, navegação com Playwright, documentos e visão local. Use `/web status` e consulte os guias de [internet](docs/INTERNET.md) e [navegador](docs/BROWSER.md) para instalar os componentes e conhecer os limites.

```sh
WEB_INTEGRATION=1 BROWSER_INTEGRATION=1 VISION_INTEGRATION=1 WEB_OLLAMA_INTEGRATION=1 venv/bin/python -m unittest discover -s tests -p 'test_web_integration.py' -v
```

## Testes

```sh
venv/bin/python -m unittest discover -s tests -v
OLLAMA_INTEGRATION=1 venv/bin/python -m unittest discover -s tests -p test_integration.py -v
```

A integração opcional usa o modelo instalado `qwen3.5:9b` e verifica uma chamada simples e o perfil pessoal com leitura real de RAM e abertura gráfica simulada, além de retomada de sessão e métricas persistidas. Defina `OLLAMA_TEST_MODEL=qwen3:14b` para testar o outro modelo. A suíte evita abrir aplicativos.

## Extensão

Use [Skills](docs/SKILLS.md) para consultar o catálogo e adicionar ferramentas. O [contrato de interação](docs/INTERFACES.md) permite executar o mesmo núcleo em uma interface local independente do terminal.

Consulte [arquitetura](docs/ARCHITECTURE.md), [segurança](docs/SECURITY.md), [roadmap](docs/ROADMAP.md) e [changelog](docs/CHANGELOG.md).

Abra o navegador controlado com “Abra o navegador controlado do assistente no Python.org”. Em mensagens seguintes, use “Encontre a barra de pesquisa”, “Escreva Django nela” e “Agora pesquise”. Use `/browser state` para conferir a aba e `/task status` para acompanhar as etapas. Consulte o [contexto operacional](docs/OPERATIONAL_CONTEXT.md).

No navegador controlado, use `/browser diagnostics` para conferir o estado de renderização e as contagens de falhas. Endereços públicos como `pypi.org` podem ser usados diretamente. A busca por formulário mantém a mesma aba entre turnos e verifica o controle, a consulta e os resultados. Veja as [opções e o roteiro de validação](docs/BROWSER.md).

A navegação controlada usa Chrome ou outro motor compatível com Playwright, com rede nativa e contexto separado. Instalações novas exigem aceite do operador antes da automação. Consulte o [guia do navegador](docs/BROWSER.md) e os [limites da rede nativa](docs/SECURITY.md).
