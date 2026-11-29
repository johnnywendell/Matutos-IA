# Assistente IA 0.3.6

Motor local e reutilizável para agentes Python. O primeiro perfil oferece conversa por terminal, consulta ao sistema, abertura de aplicativos, pastas e sites, e execução confirmada de diagnósticos. A inferência usa a API nativa do Ollama no computador.

## Requisitos e início

Use Linux, Python 3.11 ou superior e um servidor Ollama local com pelo menos um dos modelos configurados. Aberturas gráficas exigem uma sessão de desktop e os aplicativos correspondentes. O núcleo usa a biblioteca padrão. O módulo web usa dependências opcionais.

```sh
cd ~/assistente-ia
venv/bin/python main.py
```

Em uma cópia sem ambiente virtual, crie um ambiente com `python -m venv .venv` e execute `.venv/bin/python main.py`. O servidor Ollama precisa estar disponível em `http://127.0.0.1:11434` antes da primeira conversa. Use `/status` para verificar a API.

## Configuração

- `config/settings.json` define URL local, timeouts, tamanho de saída, iterações, orçamento de contexto, aplicativos e diagnóstico.
- `config/models.json` define modelo padrão, aliases, temperatura, janela, geração, thinking e tempo de retenção do modelo.
- `agents/personal/config.json` define as ferramentas expostas e restrições adicionais de autorização. As políticas são `allow`, `ask` e `deny`.
- `agents/personal/system_prompt.md` contém as instruções do perfil.
- `config/permissions.json` define autonomia por operação. Use `/permissions reload` após editar. [Guia de permissões](docs/PERMISSIONS.md).
- `config/internet.json` define navegador, pesquisa pública e leitura HTTP. Consulte as opções de [motor, canal e perfil](docs/BROWSER.md).

`num_ctx` e `num_predict` configuram o Ollama. `context_budget` é o teto estimado do Harness em bytes. Os ajustes globais em `config/models.json` entram em vigor ao reiniciar a CLI. Sessões retomadas usam o modelo e os overrides registrados. Execute `/model defaults` para limpar os overrides da sessão atual. Use `/context stats` para verificar a janela, a reserva e o orçamento efetivo.

Use `/models` para listar configurações e modelos instalados, `/model 9b` ou `/model 14b` para alternar, `/tools` para consultar ferramentas, `/clear` para limpar o contexto e `/exit` para sair. Ctrl+C interrompe a entrada ou o turno atual. Ao trocar de modelo, o Harness solicita a descarga do modelo anterior.


## Sessões e memória

Por padrão, cada início cria uma sessão no SQLite local. Use `/session` para ver o ID, `/sessions` para listar, `/resume ID` para retomar, `/new` para criar outra e `/rename TÍTULO` para identificar a conversa. `/archive ID` retira a sessão do uso corrente e `/unarchive ID` permite retomá-la. `/delete ID` solicita confirmação. `/history` exibe o histórico e `/search TERMO` pesquisa mensagens. `/clear` reinicia o contexto a partir dali e preserva o histórico no banco.

Experimente “Lembre que prefiro Firefox como navegador”, confira os argumentos e confirme a gravação. Abra outra sessão e pergunte “Qual navegador eu prefiro?”. Use `/memories`, `/memory search TERMO`, `/memory show ID`, `/memory archive ID`, `/memory delete ID` e `/memory stats` para administrar memórias. Excluir memória não altera o histórico de conversas.

`/think on`, `/think off` e `/temperature VALOR` ajustam a sessão. `/context` distingue estimativas de tokens medidos. `/metrics` mostra a sessão com requisições recentes e `/stats` agrupa as medidas por modelo no agente. Tempos do Ollama e do Harness aparecem separadamente.

```sh
~/assistente-ia/scripts/assistente --model 14b
~/assistente-ia/scripts/assistente --resume ID
~/assistente-ia/scripts/assistente --temporary
~/assistente-ia/scripts/assistente --temporary --read-memories
```

O modo temporário conserva a conversa em RAM e não grava conversas, métricas, memória ou logs de execução. A última opção autoriza leitura de memórias existentes sem registrar acesso. Sem essa opção, o programa temporário não abre o banco.

## Banco e backup

O caminho padrão é `data/assistant.db`. Configure `database_path` em `config/settings.json`. Use um diretório dedicado com modo `700`; o arquivo é restrito ao proprietário. `summary_threshold_bytes` controla quando o Harness tenta resumir. O orçamento depende de `max_context_bytes`, `context_bytes_per_token` e `context_budget` no perfil de cada modelo.

Use `/backup` para criar uma cópia consistente em `backups/` ao lado do banco. Faça um backup antes de atualizar para uma versão que introduza migrações. Para restaurar manualmente, feche todas as instâncias que usam esse banco, mova **o diretório de dados inteiro**, com WAL, SHM e backups, para um nome novo e crie um diretório vazio com modo `700` no caminho original. Copie para lá o backup escolhido como `assistant.db`, com modo `600`. Mantenha o diretório anterior até verificar `/sessions` e `/resume ID`. O backup contém informações privadas, como o original.

## Instalar o launcher no PATH

O launcher no projeto funciona de qualquer diretório. Para habilitar o atalho `assistente` em `~/.local/bin`, preserve primeiro o launcher anterior. A instalação abaixo é manual.

```sh
mkdir -p "$HOME/.local/bin"
if [ -e "$HOME/.local/bin/assistente" ] || [ -L "$HOME/.local/bin/assistente" ]; then
    mv -- "$HOME/.local/bin/assistente" "$HOME/.local/bin/assistente.anterior.$(date +%Y%m%d-%H%M%S-%N)"
fi
ln -s -- "$HOME/assistente-ia/scripts/assistente" "$HOME/.local/bin/assistente"
```

## Exemplos

- Qual é meu sistema operacional?
- Informe meu processador, placa de vídeo e a memória RAM disponível.
- Abra o Dolphin na minha pasta pessoal.
- Abra o navegador na página https://www.google.com.
- Execute `uname -a` na minha pasta pessoal.
- Abra o Dolphin na minha pasta pessoal e informe a quantidade de RAM do computador.

Aberturas gráficas informam o estado do pedido ao sistema. Websites e comandos de terminal pedem confirmação. O terminal aceita as combinações de diagnóstico exibidas em `/tools`.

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

Implemente uma função Python que retorne um dicionário serializável e declare uma instância de `Tool` com nome, descrição, schema, categoria, risco e política. Se a função suporta timeout, declare o valor e receba o argumento `timeout`. Use `prepare` para validar e normalizar valores que devem aparecer na confirmação, como caminhos e executáveis. Registre a ferramenta no ponto de composição em `main.py` e habilite-a no perfil desejado. O validador do MVP cobre objetos, arrays, strings, números e booleanos, com as restrições usadas pelas ferramentas iniciais.

Consulte [arquitetura](docs/ARCHITECTURE.md), [segurança](docs/SECURITY.md), [roadmap](docs/ROADMAP.md) e [changelog](docs/CHANGELOG.md).

Abra o navegador controlado com “Abra o navegador controlado do assistente no Python.org”. Em mensagens seguintes, use “Encontre a barra de pesquisa”, “Escreva Django nela” e “Agora pesquise”. Use `/browser state` para conferir a aba e `/task status` para acompanhar as etapas. Consulte o [contexto operacional](docs/OPERATIONAL_CONTEXT.md).

No navegador controlado, use `/browser diagnostics` para conferir o estado de renderização e as contagens de falhas. Endereços públicos como `pypi.org` podem ser usados diretamente. A busca por formulário mantém a mesma aba entre turnos e verifica o controle, a consulta e os resultados. Veja as [opções e o roteiro de validação](docs/BROWSER.md).

A navegação controlada usa Chrome ou outro motor compatível com Playwright, com rede nativa e contexto separado. Instalações novas exigem aceite do operador antes da automação. Consulte o [guia do navegador](docs/BROWSER.md) e os [limites da rede nativa](docs/SECURITY.md).
