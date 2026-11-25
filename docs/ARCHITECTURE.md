# Arquitetura

`main.py` lê os arquivos locais e compõe o perfil, o modelo, o contexto, o registro e a CLI. A CLI interpreta comandos internos, apresenta resultados resumidos e fornece a função de confirmação. Cada instância de `Agent` pode receber seu próprio perfil, contexto, política e função de interação. A primeira CLI instancia apenas o perfil pessoal.

`OllamaClient` usa HTTP de loopback para consultar `/api/version`, `/api/tags` e `/api/chat`. O cliente valida a estrutura das respostas, limita seu tamanho e coleta métricas quando presentes. O chat usa `stream: false`. As definições são funções com parâmetros em JSON Schema. As mensagens de resultado usam `role: tool`, `tool_name` e `content` serializado como texto. [Documentação de chat](https://docs.ollama.com/api/chat) e [protocolo de ferramentas](https://docs.ollama.com/capabilities/tool-calling).

1. O agente inclui o texto do usuário e as ferramentas do perfil na requisição.
2. Recebidas chamadas, preserva a mensagem original do assistente e reserva um resultado para cada chamada.
3. O registro valida o schema, prepara os argumentos e consulta a autorização independente antes de executar.
4. A execução sequencial retorna dados ou falhas à API, inclusive quando chamadas vêm no mesmo lote.
5. O agente encerra com a resposta final ou apresenta uma falha local ao atingir um limite. Chamadas idênticas no mesmo turno recebem uma rejeição. Há um limite adicional de oito chamadas por rodada.

`Context` preserva o prompt de sistema e turnos completos em memória. O orçamento usa o tamanho serializado em bytes como aproximação conservadora dos tokens e reserva a geração e margem para o template. O turno corrente tem prioridade. O histórico mais antigo sai em blocos completos quando necessário. Uma entrada grande demais falha antes da primeira chamada. Um resultado que excede o orçamento vira um resumo e continua visível na CLI. O raciocínio associado a chamadas pode ser reenviado no mesmo turno e é descartado do histórico depois dele.

`ToolRegistry` mantém a lista segura de funções Python e valida argumentos. `Permissions` combina política padrão, risco e restrições do perfil. `tools/` implementa as funções do sistema, desktop e terminal. `core/logger.py` grava eventos com rotação em `logs/runtime.log`. No modo de diagnóstico, as rodadas, contagens e tipos de erros ficam disponíveis sem gravar conteúdo.
