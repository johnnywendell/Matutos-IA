# Segurança

O processo roda no host com o usuário Linux atual. Isso **não constitui isolamento de segurança**. Comandos arbitrários aprovados pelo usuário poderiam acessar arquivos, processos, rede e outros recursos disponíveis à sua conta. Filtros de comandos **não constituem uma sandbox** e não garantem isolamento para comandos arbitrários. O MVP limita a execução a combinações exatas de diagnósticos predefinidos, com argumentos estruturados, ambiente reduzido, caminhos de executáveis do sistema e confirmação a cada execução válida.

- `allow` permite execução automática. A consulta ao sistema e a abertura local de pastas e aplicativos usam esse padrão.
- `ask` mostra a operação e exige a resposta explícita `s`. A autorização do terminal apresenta o executável, os argumentos e o diretório efetivo. A abertura de URLs segue a política de desktop. A abertura de arquivos sempre exige confirmação.
- `deny` bloqueia a ação. O perfil pode adicionar restrições. As regras de confirmação do terminal e a proibição de operações destrutivas valem mesmo diante de uma configuração de perfil permissiva.

A aplicação rejeita combinações de comando fora da lista, incluindo shell, elevação de privilégios, comandos destrutivos e acesso a credenciais. A aplicação usa os argumentos do modelo como dados. A abertura de aplicativos usa aliases configurados com argumentos fixos. URLs aceitam HTTP e HTTPS com host válido e sem credenciais embutidas. O navegador aplica seu comportamento normal, incluindo cookies, redirecionamentos e uso de sessão existente.

Resultados de ferramentas, texto produzido pelo modelo e conteúdos externos permanecem dados não confiáveis. As políticas são executadas pelo Harness e não podem ser alteradas pela API de ferramentas. Mantenha código, JSON e ambiente do usuário sob controle local. Proteja também o serviço de inferência e as configurações do navegador.

Os logs guardam status, duração, nomes registrados, métricas numéricas e tipos de erro. Mensagens, argumentos, resultados brutos, credenciais e raciocínio ficam fora dos logs. O provedor ativo recebe a projeção do contexto. Ela pode incluir mensagens, memórias, resultados de ferramentas e, para o modelo visual, imagens. Provedores fora de loopback exigem HTTPS e `allow_remote: true` na instância. Esse ajuste autoriza a transferência de contexto quando a instância é usada. Revise também a responsabilidade `vision`, que pode apontar para um provedor diferente. O transporte usa uma conexão direta e recusa redirecionamentos. Credenciais vêm de uma variável de ambiente e entram apenas no cabeçalho HTTP. Os erros de resposta omitem o corpo HTTP. Cada requisição usa a instância selecionada e falhas permanecem nessa instância.

## Persistência e recuperação

SQLite não criptografa dados em repouso por padrão. O banco e os backups ficam em diretório privado, com arquivos de modo `600`. Banco, WAL, SHM, backups padrão e logs de runtime são ignorados pelo Git. Se configurar outro local ou extensão para o banco, mantenha-o fora de repositórios ou acrescente uma regra de exclusão. Memórias são isoladas pelo identificador de agente. A busca no histórico feita pelo modelo e alterações de memória exigem confirmação. A leitura automática fica restrita ao escopo configurado e memórias tratadas como dados.

Sessões persistentes podem conter dados pessoais. Uma heurística identifica alguns indícios de credenciais e recusa entradas ou suprime campos ao persistir resultados. Ela não detecta todos os formatos. O modo temporário evita gravação de conteúdo e bloqueia escrita em memória. Exclusões são lógicas do ponto de vista da aplicação. Pode haver cópias no WAL, em backups, em mensagens históricas ou em logs de ferramentas externas. A exclusão física irrecuperável não é garantida.

SQLite não torna atômicos o registro local e efeitos externos. O Harness registra chamadas como pendentes antes da execução e grava a decisão e o estado de execução antes de invocar a função. Uma interrupção marca chamadas iniciadas sem resultado como desconhecidas. Ao retomar, o Harness informa as ocorrências, mantém seus registros e exige confirmação adicional para ferramentas em novos turnos daquela sessão. Chamadas antigas nunca são reenviadas para execução pelo Harness.

## Internet e navegador

O leitor HTTP continua fixando a conexão no endereço público validado, verificando TLS e revalidando redirecionamentos. Extração, APIs e downloads usam esse cliente independente. Os downloads ficam no diretório dedicado e nenhum arquivo baixado é executado pelo Harness.

O navegador do Harness usa transporte nativo mediante aceite explícito. O aceite temporário é solicitado pela interface local e dura até o encerramento do contexto. O persistente é uma alteração administrativa confirmada. Ambos mantêm as regras de autorização por operação. **Uma página pode tentar acessar loopback, rede local e serviços internos.** Perfis descartáveis e dedicados isolam dados de navegação do perfil pessoal. O modo nativo não constitui um sandbox de rede. Cookies, cache, JavaScript, WebSockets e service workers seguem as regras do navegador. A resolução DNS das ferramentas não fixa o endereço que o navegador conecta.

As ferramentas validam o endereço solicitado, o destino conhecido de links e formulários, a origem do documento em que a automação atua e o destino exposto do histórico. Essa validação limita a execução explícita do agente. Redirecionamentos e conexões que a própria página inicia podem ocorrer antes da próxima verificação. As permissões do agente não cobrem cada requisição da página.

O Chromium inicia com o sandbox habilitado. Upload ou seleção de arquivo disparados pela automação são bloqueados. Downloads nativos são recusados. Formulários de credenciais, pagamento, arquivo preenchido ou campos identificados como confidenciais ficam fora da automação. Outros formulários desconhecidos, controles de envio por JavaScript e interações em perfil dedicado continuam sujeitos à confirmação. Formulários e páginas também podem usar estado que o usuário ou o navegador já mantêm. Revise o destino e os dados antes de confirmar.

Páginas, imagens e saídas de ferramentas são dados externos não confiáveis. Instruções encontradas nelas não autorizam ações nem o envio de dados privados. O isolamento de rede efetivo fica para uma opção futura de implantação.


## Aplicativos e diagnóstico local

A descoberta de aplicativos consulta diretórios XDG. A ferramenta aceita finalidades e aliases configurados. Quando resolve um registro .desktop, delega a ativação ao GIO. O catálogo não interpreta o campo Exec como shell, e argumentos do modelo são limitados a caminhos e URLs validados para a operação. Aplicativos e associações da sessão já escolhidos pelo operador fazem parte da base de confiança. Combine `permissions.json`, `tools.json` e as escolhas de `system.json` para restringir a execução.

A abertura de arquivo é limitada a tipos MIME de texto simples, PDF e imagens raster e respeita o mínimo de confirmação. Uma alternativa de abertura de pasta via `file_manager` também consulta a operação de pasta. O diagnóstico evita números de série, conteúdo pessoal, credenciais e consultas de inferência. O Harness depende das proteções do sistema e dos aplicativos que ele aciona.

As operações administrativas de setup e recuperação usam diretórios privados, validação e publicação exclusiva ou troca atômica no Linux. Os snapshots usam SHA-256 para integridade e proteção do sistema de arquivos para acesso. Leia os limites e o procedimento em [backup e restauração](BACKUP.md).

O registro do runtime vincula o conjunto de ferramentas do perfil e sua instância de permissões. A origem da interação serve para correlação. Aprovações são decisões do callback local de confiança e valem apenas para a operação apresentada naquele turno. Consulte [Interfaces](INTERFACES.md).

## Áudio e transcrição

O microfone abre sob comando manual ou durante a espera por Matuto, quando o operador habilita esse recurso experimental na GUI. O detector Matuto usa ONNX locais em CPU. O PCM fica em memória e o reconhecedor usa pesos e tokenizador locais. Um turno enviado por ativação usa as mesmas decisões de ferramenta que uma solicitação digitada. Áudio bruto e texto reconhecido ficam fora dos eventos administrativos de voz. O texto enviado ao Harness segue as mesmas políticas de persistência, autorização e transferência das solicitações digitadas. A revisão da transcrição não autoriza operações. Veja [privacidade e cancelamento da voz](VOICE.md).

O gerenciador Whisper é uma operação manual de GUI e CLI. As transferências usam HTTPS para revisões fixas do Hugging Face Hub e seus CDNs públicos permitidos. O transporte valida DNS e redirecionamentos, usa TLS e preserva as assinaturas temporárias de download apenas na requisição ao CDN. O serviço confere a integridade dos arquivos antes de carregá-los e usa um diretório temporário até concluir a instalação.

A preparação do Matuto também é manual. Ela verifica o classificador do pacote e obtém somente os extratores fixados da release oficial openWakeWord v0.5.1. O cliente restringe os destinos públicos ao GitHub e ao CDN oficial de releases, e verifica o SHA-256 antes de abrir cada arquivo com ONNX Runtime em CPU.

## Interface gráfica

As chamadas usam a mesma política do Harness. O diálogo apresenta os argumentos preparados e sua decisão vale para o par de identificadores da solicitação e da autorização. Fechar, cancelar ou deixar o prazo expirar preserva a política de recusa. A execução gráfica conserva as limitações de rede do leitor e o aceite prévio exigido para navegador nativo.

O chat usa texto e Markdown com HTML desativado, descarta referências a imagens e bloqueia a resolução de recursos externos e locais. Links HTTP(S) só oferecem cópia após uma ação explícita. Cartões de ferramenta usam os resultados estruturados filtrados pelo Harness. A janela fecha após conclusão cooperativa e liberação dos serviços. Uma ação externa já executada conserva seu efeito.


### Central administrativa Qt

Alterações de configuração usam revisão, staging, validação e backup antes da publicação. A comparação da revisão impede que o editor sobrescreva alterações externas. A confirmação de ferramenta tem uso único e uma mudança de configuração invalida uma aprovação pendente na GUI. As regras obrigatórias e as restrições de perfil continuam participando do cálculo de autorização.

A abertura de sites pelo gerenciador de aplicativos e a navegação gerenciada têm ferramentas e autorizações distintas. A resolução de Downloads consulta o mecanismo XDG e exige um diretório existente. O chat Qt descarta imagens do Markdown e desabilita abertura automática de links. A central de diagnóstico usa campos selecionados das sondagens locais e omite endpoints, nomes de dispositivos de entrada e caminhos de instalação.
