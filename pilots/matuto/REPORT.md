# Piloto Matuto 0.2.0 · 2 de dezembro de 2026

O classificador ONNX reconheceu as três variantes sintetizadas em português brasileiro. O número de falsos disparos em palavras semelhantes e o consumo incremental de memória ficaram acima das metas. A versão é experimental e permanece fora do Harness.

## Configuração executada

- Síntese local com Piper 1.4.2 e a voz brasileira Faber retreinada, fixada por revisão e SHA-256. O teste de fonemização confirmou as terminações `o`, `u` e `ʊ` com a mesma sílaba tônica. Um ensaio anterior com grafias livres revelou que o sintetizador movia a tônica de “Matutu” para a última sílaba. Esse ensaio inicial reconheceu 113/120 positivos e disparou 40 vezes em 334,5 s de negativos. As duas receitas usaram conjuntos distintos. As tabelas abaixo mostram somente a versão com fonemas explícitos.
- Foram gerados 600 WAVs originais, metade positivos. A divisão foi de 360 para treino, 120 para calibração e 120 para teste. Cada original do treino recebeu duas perturbações antes da extração de características. O treino usou 7.614 janelas, sendo 2.160 positivas. O classificador exportado tem 6.361 bytes. Os extratores compartilhados somam aproximadamente 2,3 MiB em disco.
- Treino local em CPU no Python 3.11.18. A checagem com `nvidia-smi` não teve acesso ao driver NVIDIA. O treino da regressão logística foi executado sem CUDA.
- Avaliação com CPython 3.14.10 do Harness, dependências do piloto em um diretório de imports isolado e ONNX Runtime 1.32.0 em `CPUExecutionProvider`. A cadeia de inferência usa CPU exclusivamente. Não houve leitura independente de VRAM.
- Limiar 0,98, fixado pela calibração e associado ao hash do arquivo ONNX. A calibração reconheceu 60/60 positivos, com 15 disparos em 167,5 s de negativos. O teste reservou outros WAVs sintéticos e usou o mesmo limiar.

## Medições

| Medida | Limpo | Com perturbações |
|---|---:|---:|
| Positivos reconhecidos | 60/60 (100%) | 58/60 (96,7%) |
| Reconhecidos com final O / U / intermediário | 20/20 · 20/20 · 20/20 | 19/20 · 20/20 · 19/20 |
| Duração total dos 120 clipes | 315,7 s | 316,1 s |
| Duração dos 60 clipes negativos | 166,8 s | 166,9 s |
| Falsos disparos em negativos | 22 | 27 |
| Taxa observada por hora de clipes negativos | 474,7 | 582,5 |
| Eventos extras em clipes positivos | 0 | 2 |
| Latência do evento p50 / p95 relativa ao fim estimado da palavra | −87,9 / −37,8 ms | −104,0 / −56,0 ms |

Os clipes são curtos e concentram negativos difíceis. A coluna de taxa por hora é uma normalização da exposição observada. Ela não estima a frequência em uma hora típica de uso. Entre os falsos positivos limpos estão “matou”, “mutum” e “matuta”, com quatro ocorrências cada. A avaliação com perturbações deriva dos mesmos WAVs reservados. Os clipes compartilham um sintetizador e um vocabulário limitado. A porcentagem de acertos observada não estabelece a taxa no áudio do operador.

A posição do fim da palavra foi aproximada a partir do recorte sintético. A janela de acerto aceita um disparo de 200 ms antes a 1 s depois dessa posição. Valores negativos indicam que o detector disparou antes do fim estimado no áudio. O cálculo usa a posição do bloco no WAV, sem atraso de microfone, agendamento ou reprodução. A meta de p95 de 500 ms ainda requer medição física e fala contínua sem pausa.

Em **30,00 s de silêncio sintético em tempo real**, o teste processou 375 blocos e apresentou **zero disparos, 2,14% de um núcleo e 183,9 MiB de RSS incremental**. O RSS inclui as importações e bibliotecas nativas acionadas pelo pacote openWakeWord. Nesse cenário, o uso de CPU ficou abaixo da meta de 5% e a memória ficou acima dos 150 MB propostos. Trinta segundos sem disparos são insuficientes para confirmar 0,1/h. Como referência, cerca de 30 horas sem eventos seriam necessárias para um limite superior unilateral de 95% próximo de 0,1/h sob uma hipótese de Poisson.

O artefato, os hashes, a decisão do limiar e os relatórios JSON ficam em `work/phonetic/models/0.2.0/`, ignorado pelo Git. Os pesos de extração importados da release ainda têm pendência de licença para redistribuição. O estado da investigação está no [guia do piloto](README.md#licenças-e-distribuição).

## Validação da coleta

A suíte do piloto passou em quatro testes Qt offscreen e de métricas, com streams simulados. Ela cobre gravação, reprodução, descarte, repetição, WAV e metadados, retomada, exemplos negativos, captura curta ou interrompida, liberação de recursos e a política de disparos. A regressão principal rodou 180 testes, com 157 aprovações e 23 pulados. A validação física do coletor e do utilitário de microfone, a coleta do operador e as medições em áudio real seguem pendentes.
