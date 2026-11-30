# Configuração do Harness

| Arquivo | Responsabilidade |
| --- | --- |
| `settings.json` | Banco, aplicativos, diagnóstico e limites operacionais |
| `providers.json` | Instâncias, adaptadores, endpoints, autenticação e timeouts |
| `models.json` | Defaults, perfis, aliases, responsabilidades e capacidades |
| `agents.json` e `prompts/` | Instruções, modelo, ferramentas e restrições por agente |
| `tools.json` | Disponibilidade global por grupo e nome |
| `permissions.json` | Política de autorização por operação |
| `internet.json` e `sites.json` | Pesquisa, HTTP, navegador e regras para sites conhecidos |

Os caminhos relativos partem da raiz do projeto. Banco, cache, downloads e artefatos operacionais ficam em `data/` por padrão. O Harness lê a configuração sem gravá-la. Use `/config validate` para validar os arquivos e `/config reload` para aplicar alterações à CLI. A recarga recria os serviços e fecha o navegador ativo. Execute `/models refresh` para atualizar o catálogo após alterar provedores. Os perfis de navegador mantêm suas regras e armazenamento próprios.

## Provedores

O arquivo entregue tem `ollama_local` ativo e `compatible_local` configurado com o endpoint `http://127.0.0.1:11434/v1`, desabilitado inicialmente. Este exemplo cadastra uma instância remota. O operador deve configurar e usar somente destinos autorizados, considerando conteúdo de sessão, imagens, resultados e tarifas.

```json
{
  "type": "openai_compatible",
  "enabled": true,
  "endpoint": "https://inferencia.example/v1",
  "timeout_seconds": 120,
  "auto_discover": false,
  "allow_remote": true,
  "api_key_env": "HARNESS_INFERENCE_KEY"
}
```

Inclua esse objeto em `providers`, sob um identificador único. Defina o valor da chave no ambiente que inicia o Harness. Para loopback, use `http://127.0.0.1:PORTA/v1` no adaptador compatível ou a raiz do servidor no adaptador nativo. Uma instância remota exige HTTPS. `/provider health ID` usa a versão do Ollama ou a listagem de modelos no protocolo compatível. Um servidor pode aceitar chat e omitir a listagem. Nesse caso, configure o perfil manualmente e use `/model benchmark ID/MODELO`. `/provider loaded ID` e `/model unload` estão disponíveis no Ollama.

A validação real de Chat Completions usou o endpoint `/v1` do Ollama local. Isso demonstra os dois protocolos no mesmo servidor de inferência. Fixtures cobrem casos em que o servidor fornece IDs, chamadas múltiplas, imagem, autenticação e métricas. Outros servidores devem ser validados na instalação.

## Modelos e capacidades

Execute `/models refresh`. Use `/model gemma3:4b` se esse nome estiver disponível em uma só instância. Se houver ambiguidade, use `/model ollama_local/gemma3:4b`. O modelo precisa estar instalado no servidor. Consultas e descoberta operam em memória e nenhum modelo é baixado pelo Harness.

Para cadastrar manualmente, inclua uma entrada sob `profiles`. O exemplo habilita ferramentas por declaração do operador para um servidor compatível que as suporte.

```json
{
  "compatible_local/modelo-exemplo": {
    "temperature": 0.2,
    "context_size": 8192,
    "max_output_tokens": 2048,
    "tool_strategy": "auto",
    "capabilities": {"chat": true, "tools": true, "vision": false}
  }
}
```

Cada responsabilidade aceita uma identidade qualificada em `roles`. Use `/model roles` e `/model role reasoning` para consultar e selecionar. `/model role reasoning ID/MODELO` altera o mapa em memória até reiniciar ou recarregar. Use `roles.vision` para escolher o modelo de imagem. `embedding` fica reservado com valor `null`.

`/model info` mostra a configuração manual, as informações fornecidas pelo servidor e o comportamento observado na execução. Um valor ausente é desconhecido. Uma capacidade configurada precisa ser validada no servidor. `auto` usa ferramentas quando há declaração de suporte. `native` exige suporte declarado ou configurado. `chat_only` oferece conversa textual. O Harness interpreta chamadas do protocolo e valida argumentos antes de executar qualquer ferramenta. Texto semelhante a JSON permanece texto. A estratégia experimental de ferramentas estruturadas fica para uma fase posterior.

A precedência de geração é defaults internos, `models.json`, perfil de modelo, `generation` do agente e ajustes da sessão. `context_size` limita o orçamento de contexto e reserva `max_output_tokens` para geração. Quando há limite declarado menor, o turno reduz a janela e a reserva. O teto em bytes também respeita os limites do Harness, do agente e do perfil. O Ollama recebe a janela efetiva na requisição nativa. Chat Completions recebe o limite de saída e o servidor controla sua janela. `/context stats` mostra estimativas e tokens reportados. Uma troca de modelo limpa os ajustes da sessão e preserva seu histórico. `/model defaults` restaura a geração configurada.

A versão migra os perfis iniciais preservando temperatura, tamanho de contexto, limite de geração, keep-alive, thinking e orçamento. A leitura aceita o formato anterior de modelos, `num_ctx`, `num_predict` e `thinking` como nomes de migração. Se estiver migrando configurações próprias, mova `ollama_url` e `request_timeout` de `settings.json` para a instância de provedor. A retomada aceita identificadores históricos simples e associa mensagens antigas ao catálogo atual. O banco conserva os registros originais.

## Agentes, ferramentas e permissões

Inclua um perfil em `agents` e crie o arquivo Markdown indicado por `prompt_file`. O exemplo abaixo configura um perfil com acesso a informações do sistema.

```json
{
  "name": "Assistente Linux",
  "prompt_file": "config/prompts/linux.md",
  "model_role": "reasoning",
  "tool_groups": ["sistema"],
  "permissions": {"obter_informacoes_sistema": "ask"},
  "retrieve_memory": false,
  "context_bytes": 8192
}
```

Use `/agent linux` para iniciar uma sessão desse perfil. Use `/agent info` para conferir o perfil. A memória persistente e as sessões são isoladas pelo identificador. Use `model` para uma identidade explícita ou `model_role` para uma responsabilidade. O perfil pode restringir as ferramentas por grupos ou listas por módulo. Para remover disponibilidade global, desative o grupo ou inclua o identificador em `disabled_tools`. Use `/tools` para conferir o registro disponível. Edite `permissions.json` e execute `/permissions reload` para mudar a autorização. O perfil pode aplicar restrições adicionais. [Permissões](PERMISSIONS.md).

## Extensão e diagnóstico

Um adaptador implementa o contrato de `core/inference.py` e converte mensagens, descrições, chamadas, resultados e métricas. Registre o tipo em `providers/registry.py`. Saúde, listagem e operações de recursos são capacidades do adaptador. Preserve erros sem corpo de resposta ou credenciais. Uma ferramenta é uma função com descrição, esquema de argumentos, executor e política declarados em `Tool`. Registre-a na composição do aplicativo e habilite-a no perfil. O registro valida e autoriza a execução independentemente do provedor.

Use `/model benchmark ID/MODELO` para um único teste textual. Ele mostra duração local, métricas disponíveis e taxa de geração quando o servidor oferece tokens e duração de geração. O diagnóstico é por solicitação. Streaming, cancelamento via API, benchmark multimodal automatizado e embeddings ficam fora desta etapa.
