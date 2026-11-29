# Segurança

O processo roda no host com o usuário Linux atual. Isso **não constitui isolamento de segurança**. Comandos arbitrários aprovados pelo usuário poderiam acessar arquivos, processos, rede e outros recursos disponíveis à sua conta. Filtros de comandos **não constituem uma sandbox** e não garantem isolamento para comandos arbitrários. O MVP limita a execução a combinações exatas de diagnósticos predefinidos, com argumentos estruturados, ambiente reduzido, caminhos de executáveis do sistema e confirmação a cada execução válida.

- `allow` permite execução automática. A consulta ao sistema e a abertura local de pastas e aplicativos usam esse padrão.
- `ask` mostra a operação e exige a resposta explícita `s`. A autorização do terminal apresenta o executável, os argumentos e o diretório efetivo. A abertura de sites também pede confirmação, pois o navegador pode contatar um serviço externo.
- `deny` bloqueia a ação. O perfil pode adicionar restrições. As regras de confirmação do terminal e a proibição de operações destrutivas valem mesmo diante de uma configuração de perfil permissiva.

A aplicação rejeita combinações de comando fora da lista, incluindo shell, elevação de privilégios, comandos destrutivos e acesso a credenciais. A aplicação usa os argumentos do modelo como dados. A abertura de aplicativos usa aliases configurados com argumentos fixos. URLs aceitam HTTP e HTTPS com host válido e sem credenciais embutidas. O navegador aplica seu comportamento normal, incluindo cookies, redirecionamentos e uso de sessão existente.

Resultados de ferramentas, texto produzido pelo modelo e conteúdos externos permanecem dados não confiáveis. As políticas são executadas pelo Harness e não podem ser alteradas pela API de ferramentas. Mantenha código, JSON e ambiente do usuário sob controle local. Proteja também o serviço Ollama e as configurações do navegador.

Os logs guardam status, duração, nomes registrados, métricas numéricas e tipos de erro. Mensagens, argumentos, resultados brutos, credenciais e raciocínio ficam fora dos logs. Ao interagir, texto e resultados são transmitidos somente ao Ollama em loopback pelo cliente, podem aparecer no terminal e são registrados no histórico no modo persistente. Evite inserir dados sensíveis no chat.

## Persistência e recuperação

SQLite não criptografa dados em repouso por padrão. O banco e os backups ficam em diretório privado, com arquivos de modo `600`. Banco, WAL, SHM, backups padrão e logs de runtime são ignorados pelo Git. Se configurar outro local ou extensão para o banco, mantenha-o fora de repositórios ou acrescente uma regra de exclusão. Memórias são isoladas pelo identificador de agente. A busca no histórico feita pelo modelo e alterações de memória exigem confirmação. A leitura automática fica restrita ao escopo configurado e memórias tratadas como dados.

Sessões persistentes podem conter dados pessoais. Uma heurística identifica alguns indícios de credenciais e recusa entradas ou suprime campos ao persistir resultados. Ela não detecta todos os formatos. O modo temporário evita gravação de conteúdo e bloqueia escrita em memória. Exclusões são lógicas do ponto de vista da aplicação. Pode haver cópias no WAL, em backups, em mensagens históricas ou em logs de ferramentas externas. A exclusão física irrecuperável não é garantida.

SQLite não torna atômicos o registro local e efeitos externos. O Harness registra chamadas como pendentes antes da execução e grava a decisão e o estado de execução antes de invocar a função. Uma interrupção marca chamadas iniciadas sem resultado como desconhecidas. Ao retomar, o Harness informa as ocorrências, mantém seus registros e exige confirmação adicional para ferramentas em novos turnos daquela sessão. Chamadas antigas nunca são reenviadas para execução pelo Harness.

## Internet e navegador

As ferramentas web bloqueiam esquemas especiais, credenciais embutidas, hosts internos e IPs locais, reservados e link-local. O leitor e o tráfego HTTP interceptado pelo navegador fixam a conexão no endereço resolvido e validado, verificam TLS pelo nome original e revalidam os redirecionamentos. Cada operação usa limites de quantidade e duração. A lista local de origens para testes é configuração do operador e fica vazia por padrão. A porta do Ollama fica fora dessa lista.

O navegador inicia com sandbox Chromium habilitado, sem reutilizar o perfil pessoal. Cada interação ambígua pede confirmação com controle, domínio, destino e valores disponíveis. O transporte encaminha GET sem cookies ou cabeçalhos de autenticação, bloqueia uploads, métodos de escrita, WebSockets e service workers no contexto do Playwright. Tráfego de fundo e mecanismos externos ao roteamento exigem isolamento adicional em cenários de maior risco. A biblioteca DDGS opera com seus próprios backends e transporte, que são distintos do leitor de URLs.

O modelo usa URLs explícitas da solicitação ou fontes já descobertas pelo Harness. Termos que extrapolam o escopo público autorizado precisam de confirmação antes de sair para um provedor. Conteúdo externo pode tentar induzir ações e continua sujeito à validação de URLs, autorização de ferramentas, restrição de caminhos e política de persistência. O texto público retornado como resultado pode aparecer no histórico persistente. Metadados de referências são armazenados separadamente, com redução de URLs. Capturas não entram no histórico. Resultados de pesquisa, imagens e textos públicos nunca autorizam divulgação de dados privados.

A partir de 0.3.1, `config/permissions.json` centraliza a autonomia. A revisão de uma pesquisa composta ocorre antes de consultas externas. Turnos reconhecidos como pesquisa estritamente pública omitem dados históricos e memórias. Quando há mistura de trabalho local e web, termos adicionados ficam sujeitos à revisão. O cache persistente guarda apenas trechos delimitados de URLs públicas sem query, fora do modo temporário. Consulte [permissões](PERMISSIONS.md).

Em 0.3.2, buscas no navegador usam referências verificáveis e parâmetros delimitados. O formulário reconhecido fica sujeito ao destino, método, campo, parâmetros estáticos permitidos e termo ligado ao pedido. Durante o envio guardado, o navegador intercepta requisições e limita a navegação à consulta validada. Perfis persistentes, controles ambíguos e operações de efeito desconhecido permanecem fora das permissões automáticas. O isolamento e o tratamento de conteúdo externo continuam conforme as regras acima.
