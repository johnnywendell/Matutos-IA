# Configuração do Harness

| Arquivo | Responsabilidade |
| --- | --- |
| `settings.json` | Banco, diagnóstico de execução e limites operacionais |
| `system.json` | Detecção Linux e aplicativos por finalidade |
| `providers.json` | Instâncias, adaptadores, endpoints, autenticação e timeouts |
| `models.json` | Defaults, perfis, aliases, responsabilidades e capacidades |
| `agents.json` e `prompts/` | Instruções, modelo, ferramentas e restrições por agente |
| `tools.json` | Habilitação por Skill e filtros por categoria ou operação |
| `permissions.json` | Política de autorização por operação |
| `internet.json` e `sites.json` | Pesquisa, HTTP, navegador e regras para sites conhecidos |

A configuração do checkout fica em `config/`. Os templates de distribuição ficam em `config/distribution/` e são recursos do pacote. O setup cria arquivos pessoais editáveis separados. Veja a [resolução de diretórios](INSTALLATION.md).

O campo `schema_version` em `settings.json` começa em 1. Arquivos anteriores sem marcador são lidos como esquema 0. Um setup confirmado valida a configuração anterior, guarda uma cópia privada no estado e grava o marcador. Versões desconhecidas são rejeitadas. A versão do software vem do pacote e da CLI.

`assistente config path` localiza a pasta. `assistente config validate` valida os arquivos e indica preferências de aplicativos indisponíveis. Durante a conversa, use `/config reload` para aplicar alterações. A recarga recria os serviços e fecha o navegador ativo. Execute `/models refresh` para descobrir modelos após alterar provedores.

Os caminhos relativos de banco, downloads, perfis e relatórios partem do diretório de dados. O caminho de binários do Playwright parte do cache. O prefixo anterior `data/` continua aceito nesses campos. Prefira caminhos relativos portáveis. Os prompts usam caminhos relativos à configuração, como `prompts/personal.md`. O desenvolvimento também reconhece referências anteriores a `config/` e a `agents/`.

## Ambiente Linux

Em `system.json`, `detection` controla `hardware`, `desktop`, `applications`, `package_managers` e `audio`. `cache_seconds` define a validade das informações estáticas. `command_timeout_seconds` limita cada consulta auxiliar. O objeto `applications` aceita `auto`, `disabled`, um identificador .desktop, um executável no PATH ou um caminho absoluto de executável. Nomes adicionais criam aliases explícitos. Grupos e restrições continuam em `tools.json`, `agents.json` e `permissions.json`.

Preferências antigas em `settings.json` são lidas como aliases e opções de migração. O valor do mesmo identificador em `system.json` tem prioridade. Para migrar, copie preferências personalizadas para `system.json`, associe-as às finalidades desejadas e confira `/config validate` e `/apps defaults`. Remova o campo antigo após verificar o resultado. Veja exemplos e os limites de disponibilidade no [guia Linux](LINUX.md).

## Provedores

O template de distribuição começa com `default: null` e `providers: {}`. Na configuração de desenvolvimento, o arquivo pode ter `ollama_local` ativo e `compatible_local` configurado com o endpoint `http://127.0.0.1:11434/v1`, desabilitado inicialmente. Este exemplo cadastra uma instância remota. O operador deve configurar e usar somente destinos autorizados, considerando conteúdo de sessão, imagens, resultados e tarifas.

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

Cada responsabilidade aceita uma identidade qualificada em `roles` ou `null`. O chat exige a responsabilidade principal ou uma seleção explícita válida. Use `/model roles` e `/model role reasoning` para consultar e selecionar. `/model role reasoning ID/MODELO` altera o mapa em memória até reiniciar ou recarregar. Use `roles.vision` para escolher o modelo de imagem. `embedding` fica reservado com valor `null`.

`/model info` mostra a configuração manual, as informações fornecidas pelo servidor e o comportamento observado na execução. Um valor ausente é desconhecido. Uma capacidade configurada precisa ser validada no servidor. `auto` usa ferramentas quando há declaração de suporte. `native` exige suporte declarado ou configurado. `chat_only` oferece conversa textual. O Harness interpreta chamadas do protocolo e valida argumentos antes de executar qualquer ferramenta. Texto semelhante a JSON permanece texto. A estratégia experimental de ferramentas estruturadas fica para uma fase posterior.

A precedência de geração é defaults internos, `models.json`, perfil de modelo, `generation` do agente e ajustes da sessão. `context_size` limita o orçamento de contexto e reserva `max_output_tokens` para geração. Quando há limite declarado menor, o turno reduz a janela e a reserva. O teto em bytes também respeita os limites do Harness, do agente e do perfil. O Ollama recebe a janela efetiva na requisição nativa. Chat Completions recebe o limite de saída e o servidor controla sua janela. `/context stats` mostra estimativas e tokens reportados. Uma troca de modelo limpa os ajustes da sessão e preserva seu histórico. `/model defaults` restaura a geração configurada.

A versão migra os perfis iniciais preservando temperatura, tamanho de contexto, limite de geração, keep-alive, thinking e orçamento. A leitura aceita o formato anterior de modelos, `num_ctx`, `num_predict` e `thinking` como nomes de migração. Se estiver migrando configurações próprias, mova `ollama_url` e `request_timeout` de `settings.json` para a instância de provedor. A retomada aceita identificadores históricos simples e associa mensagens antigas ao catálogo atual. O banco conserva os registros originais.

### Orçamento de contexto

O orçamento de entrada em bytes é o mínimo entre `max_context_bytes`, o teto do agente `context_bytes`, o teto opcional `context_budget` do perfil de modelo e a estimativa derivada dos tokens restantes. A estimativa multiplica `context_size - max_output_tokens` por `context_bytes_per_token` e pode diminuir conforme medições do provedor. A contagem estimada soma JSON, schemas, margem de mensagem e 256 bytes de margem geral. Templates de chat, texto em português e resultados numéricos têm relações diferentes entre bytes e tokens. Compare a estimativa com a contagem de entrada em `/context stats`.

O teto de 8.192 bytes dos perfis locais surgiu como limite operacional do Harness no histórico Git (`8af677c`). Ele é independente da capacidade de 16.384 ou 32.768 tokens reservada no Ollama. Para avaliar a remoção de um teto explícito, use uma cópia de `models.json` e omita apenas `context_budget`. Com os outros limites locais e razão 2, os tetos iniciais resultam em 24.576 bytes para 16.384 tokens e 32.768 bytes para 32.768 tokens, reservando 4.096 tokens em ambos. A janela solicitada ao Ollama permanece igual. A configuração do operador continua sendo aplicada.

`sumarizacao` indica `ausente` quando o sumarizador não preparou a sessão atual, `ainda_sem_resumo` quando o histórico foi carregado e ainda não há resumo, `disponível` quando um resumo anterior foi carregado, `atualizado` quando houve nova síntese e `falhou` quando essa tentativa não produziu um resumo utilizável. O limiar depende dos bytes dos turnos recentes e da janela do modelo. O resumo preserva dois turnos recentes e o banco guarda os originais.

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

Use `/agent linux` para iniciar uma sessão desse perfil. Use `/agent info` para conferir o perfil. A memória persistente e as sessões são isoladas pelo identificador. Use `model` para uma identidade explícita ou `model_role` para uma responsabilidade. O perfil pode restringir as ferramentas por grupos ou listas por módulo. Para restringir disponibilidade global, desative a Skill ou inclua o identificador em `disabled_tools`. Use `/tools` para conferir o registro disponível. Edite `permissions.json` e execute `/permissions reload` para mudar a autorização. O perfil pode aplicar restrições adicionais. [Permissões](PERMISSIONS.md).

## Extensão e diagnóstico

Um adaptador implementa o contrato de `core/inference.py` e converte mensagens, descrições, chamadas, resultados e métricas. Registre o tipo em `providers/registry.py`. Saúde, listagem e operações de recursos são capacidades do adaptador. Preserve erros sem corpo de resposta ou credenciais. Uma ferramenta é uma função com descrição, esquema de argumentos, executor e política declarados em `Tool`. Registre-a na composição do aplicativo e habilite-a no perfil. O registro valida e autoriza a execução independentemente do provedor.

Use `/model benchmark ID/MODELO` para um único teste textual. Ele mostra duração local, métricas disponíveis e taxa de geração quando o servidor oferece tokens e duração de geração. O diagnóstico é por solicitação. Streaming, cancelamento via API, benchmark multimodal automatizado e embeddings ficam fora desta etapa.


## Skills no MVP 0.5

`tools.json` aceita um objeto opcional `skills` com booleanos por ID. Uma chave ausente equivale a habilitada. `groups` continua sendo o filtro granular legado e `disabled_tools` desabilita operações específicas. Os filtros são cumulativos. O template atual usa Skills e nomes individuais. Instalações anteriores preservam seus filtros de categoria.

```json
{
  "skills": {"browser": false},
  "disabled_tools": ["executar_comando"]
}
```

Em `agents.json`, `enabled_skills` delimita a seleção do perfil. Se coexistir com `tool_groups`, `tools`, `persistent_tools` ou `web_tools`, vale a interseção com a seleção anterior. `disabled_tools` no perfil aplica uma restrição adicional. Um perfil novo pode usar somente `enabled_skills` com a lista de capacidades desejada.

```json
{
  "name": "Diagnóstico local",
  "prompt_file": "prompts/personal.md",
  "model_role": "default",
  "enabled_skills": ["system"],
  "disabled_tools": ["executar_comando"]
}
```

O esquema existente aceita os campos opcionais e mantém configurações 0 e 1 legíveis. A instalação anterior não exige migração para continuar rodando. O setup e os comandos de habilitação validam a cópia, criam backup e publicam pelo fluxo de configuração existente. Permissões continuam em `permissions.json`. Configuração do navegador continua em `internet.json`. Consulte o [catálogo e os comandos de Skills](SKILLS.md).

## Voz opcional

`voice.json` reúne entrada, captura, revisão e STT local. Instalações anteriores sem o arquivo usam os padrões desabilitados. Use `setup --configure-voice` e `voice status`. Veja o [guia de voz](VOICE.md).
