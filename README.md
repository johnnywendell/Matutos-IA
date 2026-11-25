# Assistente IA 0.1

Motor local e reutilizável para agentes Python. O primeiro perfil oferece conversa por terminal, consulta ao sistema, abertura de aplicativos, pastas e sites, e execução confirmada de diagnósticos. A inferência usa a API nativa do Ollama no computador.

## Requisitos e início

Use Linux, Python 3.11 ou superior e um servidor Ollama local com pelo menos um dos modelos configurados. Aberturas gráficas exigem uma sessão de desktop e os aplicativos correspondentes. O projeto usa a biblioteca padrão.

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
- `config/opencode.json` pertence à configuração anterior e fica fora do carregamento do Harness.

Use `/models` para listar configurações e modelos instalados, `/model 9b` ou `/model 14b` para alternar, `/tools` para consultar ferramentas, `/clear` para limpar o contexto e `/exit` para sair. Ctrl+C interrompe a entrada ou o turno atual. Ao trocar de modelo, o Harness solicita a descarga do modelo anterior.

## Exemplos

- Qual é meu sistema operacional?
- Informe meu processador, placa de vídeo e a memória RAM disponível.
- Abra o Dolphin na minha pasta pessoal.
- Abra o navegador na página https://www.google.com.
- Execute `uname -a` na minha pasta pessoal.
- Abra o Dolphin na minha pasta pessoal e informe a quantidade de RAM do computador.

Aberturas gráficas informam o estado do pedido ao sistema. Websites e comandos de terminal pedem confirmação. O terminal aceita as combinações de diagnóstico exibidas em `/tools`.

## Testes

```sh
venv/bin/python -m unittest discover -s tests -v
OLLAMA_INTEGRATION=1 venv/bin/python -m unittest discover -s tests -p test_integration.py -v
```

A integração opcional usa o modelo instalado `qwen3.5:9b` e verifica uma chamada simples e o perfil pessoal com leitura real de RAM e abertura gráfica simulada. Defina `OLLAMA_TEST_MODEL=qwen3:14b` para testar o outro modelo. A suíte evita abrir aplicativos.

## Extensão

Implemente uma função Python que retorne um dicionário serializável e declare uma instância de `Tool` com nome, descrição, schema, categoria, risco e política. Se a função suporta timeout, declare o valor e receba o argumento `timeout`. Use `prepare` para validar e normalizar valores que devem aparecer na confirmação, como caminhos e executáveis. Registre a ferramenta no ponto de composição em `main.py` e habilite-a no perfil desejado. O validador do MVP cobre objetos, arrays, strings, números e booleanos, com as restrições usadas pelas ferramentas iniciais.

Consulte [arquitetura](docs/ARCHITECTURE.md), [segurança](docs/SECURITY.md), [roadmap](docs/ROADMAP.md) e [changelog](docs/CHANGELOG.md).
