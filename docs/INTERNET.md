# Pesquisa e leitura web

Instale o extra Python no ambiente virtual existente.

```sh
cd ~/assistente-ia
venv/bin/python -m pip install '.[full]'
```

A CLI funciona com o módulo web desligado. Use `/web status`, `/web on`, `/web off`, `/web stats`, `/sources`, `/downloads` e `/research`. `/tools` lista as ferramentas do perfil. As definições enviadas ao modelo são escolhidas por turno, e `capacidades_web` expõe um grupo por vez sem alterar permissões.

## Pesquisa e extração

DDGS é o provedor inicial, com modos web, notícias, imagens e vídeos. A busca web pode recorrer à Wikimedia e à busca pública de repositórios do GitHub. Esses provedores têm cobertura temática e limites próprios. Use aspas para termos exatos, região e idioma combinados em `br-pt` por padrão e `domain` para solicitar restrição. Recorte temporal depende do motor. Tente “Pesquise Playwright, leia a documentação e cite as fontes consultadas”. Use uma URL pública conhecida se os motores estiverem indisponíveis. A busca recebe os termos da consulta. Termos adicionais fora do escopo público reconhecido exigem revisão explícita, inclusive quando derivados de memórias ou histórico.

O leitor usa GET com a biblioteca padrão para fixar a conexão no IP validado e preservar SNI e verificação TLS. Ele limita redirecionamentos, tempo, tamanho e tipos de conteúdo e trata HTML com BeautifulSoup e Trafilatura. A versão estruturada preserva seções, listas e código. O modelo pode paginar o texto, procurar termos, obter links ou extrair uma tabela. Use Playwright para texto que depende de scripts compatíveis com a política do navegador.

`pesquisar_aprofundado` busca até quatro consultas, agrupa por domínio e lê fontes distintas. O modelo principal compara os trechos e explicita lacunas, conflitos e inferências. As métricas contam operações e tempos medidos durante o processo. O SQLite armazena referências públicas sem query ou fragmento, registros de downloads e contagens recentes. O Harness valida identificadores citados e distingue fontes encontradas de fontes efetivamente extraídas.

Para acrescentar um provedor, implemente a interface `SearchProvider` em `internet/search.py`. Retorne dicionários com título, URL, descrição e data somente quando disponíveis. Registre o adaptador na composição de `WebService` e inclua o nome em `config/internet.json`. O gerenciador aplica limite, normalização, deduplicação, intervalo e novas tentativas limitadas. Ele passa ao próximo provedor configurado quando a pesquisa falha.

## Arquivos e relatórios

`baixar_arquivo` grava no diretório dedicado. Um pedido explícito em sessão persistente pode autorizar automaticamente essa gravação conforme a política central. Cada arquivo tem identificador, nome exclusivo, tamanho, MIME, data e SHA-256. O leitor de PDF aceita URL pública autorizada ou ID de download da sessão, e devolve até cinco páginas com referência. Um PDF digitalizado sem camada de texto pode ser renderizado uma página por vez para análise visual. OCR dedicado permanece futuro. O Harness apenas extrai texto e metadados; os arquivos permanecem dados não confiáveis.

Peça explicitamente a exportação para Markdown, texto ou JSON. `exportar_relatorio_pesquisa` pede confirmação e grava um arquivo novo em `data/reports/`. Em modo temporário, baixar ou exportar exige confirmação e produz apenas o artefato autorizado.

A configuração fica em `config/internet.json`. Ela define navegador, diretórios, provedor, região, cache em memória, tempos e limites por tarefa. A responsabilidade `vision` em `config/models.json` seleciona o modelo visual. Uma sessão temporária não anonimiza o acesso. Os serviços externos podem registrar IP, consultas e metadados da conexão. Consulte também [segurança](SECURITY.md) e [navegador](BROWSER.md).

## Pesquisa e contexto em 0.3.1

Use `/research mode fast`, `/research mode normal` ou `/research mode deep`. Os tetos por modo são, respectivamente, 2 consultas e 3 páginas em 45 s, 6 e 8 em 120 s, e 10 e 12 em até 180 s. O teto global de 150 s pode reduzir o último valor. Acesso ao cache não consome nova consulta de rede. O modo padrão é normal.

O tempo HTTP e o do navegador são de 20 s. O cache em memória dura até 180 s. A retenção de conteúdo público usa até 24 fontes por sessão, 18 mil caracteres de texto por fonte, tabelas limitadas e validade de 300 s. Defina `source_retention_seconds` como zero para desabilitar. O tamanho máximo de resposta HTTP e download continua em 2 MB e 16 MB, respectivamente. O Harness reutiliza fontes por ID e pode localizar termos, paginar trechos e consultar tabelas sem nova rede quando o conteúdo está disponível. O modo temporário conserva o cache durante a tarefa e evita gravar conteúdo em SQLite.

`/context stats` mostra a projeção estimada, a reserva de geração, as recuperações e os tokens efetivamente informados pelo provedor. `/web stats` mostra tempos e operações web. `/verbose on` apresenta resultados detalhados sem raciocínio interno. Para mudar autonomia, consulte [permissões](PERMISSIONS.md).

Para repetir as pesquisas de aceitação com Ollama e fontes públicas, use uma execução por modelo.

```sh
RESEARCH_REAL=1 RESEARCH_ALIAS=9b venv/bin/python -m unittest discover -s tests -p test_research_real.py -v
RESEARCH_REAL=1 RESEARCH_ALIAS=14b venv/bin/python -m unittest discover -s tests -p test_research_real.py -v
POLICY_REAL=1 venv/bin/python -m unittest discover -s tests -p test_research_real.py -k PolicyReal -v
```

## Pesquisa em um site

Pedidos de pesquisa numa página usam o controle real do Playwright. Aliases em `config/sites.json` resolvem endereços e os campos configurados delimitam a autorização automática. Para sites fora do catálogo, a descoberta pode usar os provedores e recuperar a URL a partir de uma fonte. URLs seguem a política de rede existente. [Contexto operacional](OPERATIONAL_CONTEXT.md)

A abertura no navegador aceita aliases, domínios explícitos sem esquema, URLs HTTP(S) e IDs de fonte. HTTPS é acrescentado aos domínios. A ferramenta valida DNS, endereço e porta dos destinos explicitamente solicitados.

A navegação usa conexões nativas do navegador. O leitor HTTP e os downloads continuam usando o cliente com fixação de IP e validação de redirecionamentos. [Política e aceite](BROWSER.md)


Uma aba ativa fornece contexto para continuar uma interação com o site. A pesquisa pública genérica segue as ferramentas de pesquisa pública. Na busca explícita por site, use em `term` apenas a consulta que será transmitida e leia os resultados efetivamente disponíveis antes de descrevê-los.

Use apenas `reference` ou `element` em `baixar_arquivo`. Um PDF baixado pode ser lido pelo seu `id` na mesma sessão. A leitura abre o arquivo dedicado e verifica tamanho e SHA-256 antes de extrair texto. O padrão lê a primeira página. Um limite final acima do total é limitado à última página e fica indicado em `ultima_pagina_solicitada`. O intervalo efetivo continua limitado a cinco páginas. O comprovante do download e o resultado da extração correspondem a etapas distintas.
