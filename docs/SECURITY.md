# Segurança

O processo roda no host com o usuário Linux atual. Isso **não constitui isolamento de segurança**. Comandos arbitrários aprovados pelo usuário poderiam acessar arquivos, processos, rede e outros recursos disponíveis à sua conta. Filtros de comandos **não constituem uma sandbox** e não garantem isolamento para comandos arbitrários. O MVP limita a execução a combinações exatas de diagnósticos predefinidos, com argumentos estruturados, ambiente reduzido, caminhos de executáveis do sistema e confirmação a cada execução válida.

- `allow` permite execução automática. A consulta ao sistema e a abertura local de pastas e aplicativos usam esse padrão.
- `ask` mostra a operação e exige a resposta explícita `s`. A autorização do terminal apresenta o executável, os argumentos e o diretório efetivo. A abertura de sites também pede confirmação, pois o navegador pode contatar um serviço externo.
- `deny` bloqueia a ação. O perfil pode adicionar restrições. As regras de confirmação do terminal e a proibição de operações destrutivas valem mesmo diante de uma configuração de perfil permissiva.

A aplicação rejeita combinações de comando fora da lista, incluindo shell, elevação de privilégios, comandos destrutivos e acesso a credenciais. A aplicação usa os argumentos do modelo como dados. A abertura de aplicativos usa aliases configurados com argumentos fixos. URLs aceitam HTTP e HTTPS com host válido e sem credenciais embutidas. O navegador aplica seu comportamento normal, incluindo cookies, redirecionamentos e uso de sessão existente.

Resultados de ferramentas, texto produzido pelo modelo e conteúdos externos permanecem dados não confiáveis. As políticas são executadas pelo Harness e não podem ser alteradas pela API de ferramentas. Mantenha código, JSON e ambiente do usuário sob controle local. Proteja também o serviço Ollama e as configurações do navegador.

Os logs guardam status, duração, nomes registrados, métricas numéricas e tipos de erro. Mensagens, argumentos, resultados brutos, credenciais e raciocínio ficam fora dos logs. Ao interagir, texto e resultados são transmitidos somente ao Ollama em loopback pelo cliente, ficam em memória durante a sessão e podem aparecer no terminal. Evite inserir dados sensíveis no chat.
