# Matuto 0.3.0 — segundo treinamento

A versão 0.3.0 reduziu os falsos disparos de 22 e 27 para zero nos testes sintéticos limpo e perturbado. Na sessão real reservada, detectou os três clipes, ante dois da versão 0.2.0. O custo foi maior latência e três perdas a mais no sintético limpo. A coleta sustentou o experimento. A amostra reservada real tem somente três positivos.

## Coleta local

| Sessão | O | U | Natural | Comando na categoria planejada | Palavra semelhante | Clipes rotulados fala contínua | Duração total |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 · treino | 8 | 0 | 0 | 0 | 0 | 5 · 24,44 s | 48,44 s |
| 2 · teste | 3 | 0 | 0 | 0 | 0 | 0 · 0 s | 8,66 s |

Os 16 WAVs correspondem a 16 metadados e somam 57,10 s. Todos são PCM mono de 16 bits a 16 kHz, com contagem de quadros e duração coerentes, sem amostras saturadas. A sessão 1 teve picos de −33,1 a −19,9 dBFS e RMS de −50,9 a −40,3 dBFS. A sessão 2 teve picos de −5,1 a −3,2 dBFS e RMS de −20,7 a −18,5 dBFS. A mudança de nível é grande e a causa ficou indeterminada. Dois positivos da sessão 2 acabaram antes dos 3 s previstos, com 2,80 e 2,86 s. Em blocos de 20 ms, no máximo 6% ficaram abaixo de −60 dBFS. Essa checagem detecta sinal quase nulo, mas não distingue fala de ruído, pausas ou final cortado.

A transcrição local com Faster Whisper em CPU indicou uma ativação provável seguida de um comando completo em cada um dos cinco clipes classificados como fala contínua. Houve grafias aproximadas da ativação, e os limites de palavra foram estimados com transcrição e envelope. O original disparou em quatro clipes próximos à primeira palavra, uma vez em cada. Os trechos foram tratados como positivos prováveis no desenvolvimento. Os 16,09 s posteriores à ativação estimada foram recortados em memória como negativos. O corpus real não contém fala contínua confirmada sem a ativação além desses recortes. A referência bruta foi executada a 0,98 antes do treino e registra por clipe duração, hash, níveis, escore máximo e eventos em `work/phonetic/operator-baseline-0.2.0.json`.

## Treinamento e calibração

- Treino com 360 WAVs sintéticos preexistentes, 180 por classe, e os 13 WAVs da sessão real 1. Oito positivos isolados e cinco comandos prováveis, mais os recortes de fala posterior. Cada exemplo teve duas variações em memória. No real, foram aplicados velocidade, ganho e ruído leve. Conferi os 616 hashes de origem entre as partições, sem duplicatas.
- Mineração apenas no treino. O classificador 0.2.0 selecionou até cinco janelas por réplica, escores de pelo menos 0,35 e espaçamento de pelo menos 150 ms. As mais frequentes foram “matuta” (72), “matou” (57), “matu” (51), “mutum” e “matutoide” (36 cada), e “quero uma fruta madura” (32). Houve uma janela difícil em fala real posterior à provável ativação. Os termos compartilham segmentos, ritmo ou prefixos com “Matuto”. A presença de palavras truncadas e estendidas indica respostas a partes da palavra. A frase com “madura” indica que a confusão também ocorre em contexto. As perturbações acrescentaram disparos em “tatu” e “o mato está alto”. Atribuição fonética fina exigiria alinhamento verificado e ablação.
- Classificador com 48 unidades ReLU, 11.416 janelas ponderadas e fit em CPU no Python 3.11. O otimizador chegou ao limite de 70 iterações com aviso de convergência. O ambiente não conseguiu comunicar com o driver NVIDIA. O ONNX validado usa opset 13 e os mesmos extratores do original.
- Calibração em 120 WAVs sintéticos separados, 60 por classe, com uma avaliação limpa e uma perturbada. Comparei limiares de 0,10 a 0,999 e um, dois ou três blocos consecutivos. Entre candidatos com pelo menos 95% de reconhecimento em cada condição, o melhor de cada grupo registrou 22, 9 e 4 falsos disparos somados, respectivamente. O candidato escolhido teve limiar de 0,975, confirmação em três blocos de 80 ms, cooldown de 1 s e pelo menos 96,7% de reconhecimento na calibração. Dois blocos adicionais acima do limiar representam 160 ms até confirmar uma sequência estável. O JSON de calibração registra também p50 e p95 para cada condição.
- A configuração foi congelada junto ao hash do ONNX antes da comparação final. A sessão 2 ficou fora do treino, da mineração e da escolha dos parâmetros. A calibração foi exclusivamente sintética. O openWakeWord inicializa seu histórico com ruído aleatório em cada reset. O início de clipes curtos pode variar entre execuções. Em cinco repetições da sessão 2 com sementes fixadas de 0 a 4, o original manteve 2/3 e o novo 3/3.

## Comparação final em Python 3.14 e CPU

| Conjunto e métrica | Original 0.2.0 | Novo 0.3.0 |
|---|---:|---:|
| Sintético limpo · reconhecidos / positivos | 60/60 | 57/60 |
| Sintético limpo · variantes O / U / intermediária, de 20 cada | 20 / 20 / 20 | 17 / 20 / 20 |
| Sintético limpo · falsos negativos | 0 | 3 |
| Sintético limpo · falsos disparos em 166,82 s negativos | 22 | 0 |
| Sintético limpo · falsos disparos por hora, extrapolação | 474,75 | 0,00 |
| Sintético limpo · latência p50 / p95 | −87,9 / −37,8 ms | +191,3 / +237,4 ms |
| Sintético limpo · CPU de um núcleo em tempo real equivalente / RSS incremental | 2,49% / 182,4 MiB | 2,50% / 185,4 MiB |
| Sintético perturbado · reconhecidos / positivos | 58/60 | 59/60 |
| Sintético perturbado · variantes O / U / intermediária, de 20 cada | 19 / 20 / 19 | 19 / 20 / 20 |
| Sintético perturbado · falsos negativos | 2 | 1 |
| Sintético perturbado · falsos disparos em 166,86 s negativos | 27 | 0 |
| Sintético perturbado · falsos disparos por hora, extrapolação | 582,51 | 0,00 |
| Sintético perturbado · latência p50 / p95 | −104,0 / −56,0 ms | +88,0 / +184,0 ms |
| Sintético perturbado · CPU de um núcleo em tempo real equivalente / RSS incremental | 2,73% / 192,3 MiB | 2,82% / 194,4 MiB |
| Real · variante O, únicos positivos reservados | 2/3 | 3/3 |
| Real · falsos negativos por clipe | 1 | 0 |
| Real · falsos disparos/h e latência relativa ao fim da palavra | Indisponíveis | Indisponíveis |
| Real · CPU de um núcleo em tempo real equivalente / RSS incremental | 2,53% / 184,8 MiB | 2,94% / 184,8 MiB |
| VRAM usada para inferência | CPU exclusiva, 0 alocado pelo modelo | CPU exclusiva, 0 alocado pelo modelo |

Cada teste sintético contém os mesmos 120 WAVs de origem, 60 positivos e 60 negativos. As durações processadas com preenchimento são 315,70 s e 316,06 s. O locutor e o vocabulário sintéticos são compartilhados com o treino. Com zero eventos em cerca de 167 s, o limite superior unilateral de Poisson a 95% é cerca de 65 disparos/h para cada condição. Os dois cenários reutilizam os mesmos clipes. O original teve dois eventos extras em clipes positivos perturbados. O novo teve zero. Latência sintética é relativa à marca de fim usada pelo corpus, com valores negativos indicando detecção antecipada. CPU é o tempo de processo dividido pela duração do áudio. RSS inclui os extratores e o runtime. A alocação exclusiva em CPU foi confirmada pelo provedor, sem medição direta de VRAM do sistema.

A sessão 2 tem três clipes e 8,66 s, sem revisão manual do fim da palavra. O resultado mede eventos em clipes positivos. Eventos do original em 1,36 s nos clipes 02 e 03. Eventos do novo em 1,60 s, 1,36 s e 1,44 s nos clipes 01 a 03. Três acertos em três correspondem a um intervalo binomial exato de 95% de aproximadamente 29% a 100% para a taxa de reconhecimento, sob independência. Os clipes vieram do mesmo operador e sessão, o que limita ainda mais a generalização.

Nos cinco comandos prováveis do treino, houve 4/5 detecções válidas no original e 5/5 no novo. O novo disparou antes do primeiro token do comando estimado pela transcrição nesses cinco clipes, que tinham uma pausa estimada de aproximadamente 0,18 a 0,44 s. É um diagnóstico de desenvolvimento com marcações aproximadas. Um comando emendado pode começar antes de a confirmação chegar. O utilitário analisa os blocos integralmente e apenas indica eventos, sem encaminhar áudio a um reconhecedor. A preservação do início do comando em um uso integrado continua por validar.

## Artefatos e pendências

- ONNX original em `work/phonetic/models/0.2.0/matuto.onnx`. Novo ONNX em `work/phonetic/models/0.3.0/matuto.onnx`, com `manifest.json`, `threshold.json`, `calibration-v2.json` e resultados `comparison-*.json` e `development-operator.json`. Os resultados também estão salvos para o original. O ensaio em espera em Python 3.14 validou o caminho de execução do utilitário para as duas versões com silêncio sintético.
- Para medir falsos disparos reais, grave fala sem “Matuto”, palavras semelhantes e ruído típico em novas sessões reservadas, com vários blocos longos. Para cobrir o que ainda falta no reconhecimento, inclua U, pronúncia espontânea e comandos emendados, com revisão e marcação do fim da ativação e do início do comando. Use sessões separadas para desenvolvimento, calibração real e teste, com diferentes distâncias e níveis de ruído.
- O teste físico fica para o operador. O utilitário tem indicação visual e contador, sem sinal sonoro, evitando realimentação acústica.
- As pendências de redistribuição dos extratores openWakeWord e de direitos sobre os pesos de voz usados na síntese continuam registradas no [README](README.md#licenças-e-distribuição). Áudios e relatórios por clipe ficam locais no diretório ignorado pelo Git.
