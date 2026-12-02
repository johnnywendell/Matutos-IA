# Piloto Matuto

Detector local de “Matuto” em português brasileiro. Usa os extratores do openWakeWord e um classificador ONNX treinado para finais com O, U e uma variante intermediária, mantendo a tonicidade. É independente do Harness. Os utilitários não acionam o agente.

## Coletar áudio

Na raiz do repositório, em um terminal do desktop:

```sh
venv/bin/python pilots/matuto/collect.py
```

1. Na sessão 1, grave em ambiente silencioso. Na sessão 2, use o ambiente habitual e varie a distância e a direção em relação ao microfone. A sessão 1 é de treino e a sessão 2 fica reservada para teste.
2. Cada sessão tem 40 positivos. Aguarde a indicação **Gravando**, diga a palavra ou frase mostrada e deixe a gravação terminar. Nos itens com comando, emende o comando sem pausa. Nos demais, use a pronúncia indicada quando soar natural. Nos itens de pronúncia espontânea, fale como falaria no cotidiano.
3. Use **Ouvir** para conferir. **Aceitar e salvar** grava o WAV e os metadados e avança. **Descartar** permite repetir. Os arquivos aceitos são reconhecidos ao reabrir o coletor no mesmo diretório.
4. Em cada sessão, grave uma volta em **Palavras semelhantes** (oito termos) e cerca de 5–8 minutos em **Fala contínua**, em blocos de até um minuto. Fale normalmente, sem dizer a palavra de ativação. Se a disser por acidente, descarte e repita. Se possível, registre a distância e o ruído no campo de notas.

O coletor usa a entrada e a saída padrão do sistema. Se necessário, selecione a entrada com `--device ID`. Os dispositivos devem aceitar áudio mono a 16 kHz. Salva WAV PCM mono, 16 bits, a 16 kHz, com metadados JSON, em `pilots/matuto/work/phonetic/operator/`. O diretório padrão é ignorado pelo Git. `--data` seleciona outro diretório local. Use um diretório fora do Git para dados pessoais. O coletor não usa rede.

## Reproduzir o experimento

Da raiz do projeto, com os comandos executados em sequência:

```sh
uv venv --python 3.11 pilots/matuto/.venv
uv pip sync --python pilots/matuto/.venv/bin/python pilots/matuto/requirements.lock
sh pilots/matuto/fetch-assets.sh
OPENBLAS_NUM_THREADS=1 pilots/matuto/.venv/bin/python pilots/matuto/pipeline.py generate
OPENBLAS_NUM_THREADS=1 pilots/matuto/.venv/bin/python pilots/matuto/pipeline.py train
pilots/matuto/.venv/bin/python pilots/matuto/pipeline.py calibrate
pilots/matuto/.venv/bin/python pilots/matuto/pipeline.py evaluate
pilots/matuto/.venv/bin/python pilots/matuto/pipeline.py evaluate --stress
pilots/matuto/.venv/bin/python pilots/matuto/pipeline.py standby --seconds 30
```

O pacote openWakeWord 0.6.0 publicado traz o TFLite como dependência no Linux. Ele fica no ambiente isolado 3.11. Os extratores e o classificador usam apenas `CPUExecutionProvider`. A versão do modelo é definida em `pilot.json`; cada uma recebe artefato, configuração, hashes, limiar congelado e relatórios próprios. Use `--work` e `--config` antes do subcomando para outros experimentos, mantendo novos conjuntos e versões em diretórios próprios.

O treinamento usa regressão logística sobre as janelas do extrator oficial, exportada para ONNX opset 13 com validação do grafo. A atribuição dos WAVs originais aos conjuntos é feita antes do aumento de dados. O treino aplica velocidade, deslocamento espectral moderado, ganho, eco simples e ruído artificial. O teste `--stress` aplica uma perturbação independente ao conjunto reservado usando o mesmo limiar. As duas avaliações reutilizam os mesmos arquivos de origem e não são amostras independentes. A semente fixa as escolhas do pipeline; a síntese neural do Piper pode variar entre regenerações. O corpus sintético tem um único locutor e vocabulário finito, compartilhados entre os conjuntos.

Para a avaliação real, marque o fim da ativação nos WAVs com um editor de áudio local e registre o tempo com `pipeline.py annotate ID SEGUNDOS`. Essa marcação é necessária para distinguir uma ativação válida de detecções anteriores ou tardias e medir a latência. O treinamento aproveita positivos reais do treino com marcação, além dos negativos reais. A calibração inicial usa apenas o conjunto sintético reservado. `evaluate --source operator` só lê a sessão reservada para teste. Escolhas de limiar após consultar esse resultado exigem um novo conjunto reservado para uma nova avaliação final.

## Microfone e Python 3.14

A validação no Python principal usa dependências em um diretório de imports separado. Instalar com `--target` preserva o ambiente principal.

```sh
uv pip install --python venv/bin/python --target pilots/matuto/work/runtime314 \
  --no-deps openwakeword==0.6.0
uv pip install --python venv/bin/python --target pilots/matuto/work/runtime314 \
  scikit-learn==1.9.1 scipy==1.18.1 numpy==2.5.5 requests==2.34.2 tqdm==4.70.1
PYTHONPATH=pilots/matuto/work/runtime314 venv/bin/python pilots/matuto/pipeline.py microphone
```

O modo padrão usa o limiar congelado. Para experimentar manualmente, rode com `microphone --threshold 0.5` e digite outro limiar durante a escuta. Esse ajuste é temporário. A tela mostra o tempo desde a abertura, escore, limiar, evento, CPU, RSS incremental e atraso aproximado da entrega do bloco à inferência. A latência após o fim da palavra requer WAV com marcação. Use Ctrl+C para sair; o stream é fechado pelo gerenciador de contexto. `--device ID` seleciona outra entrada.

## Licenças e distribuição

- O código do [openWakeWord](https://github.com/dscripka/openWakeWord) é Apache 2.0. A licença dos dois extratores ONNX distribuídos na release v0.5.1 está [em discussão](https://github.com/dscripka/openWakeWord/issues/357). O [modelo original do Google](https://www.kaggle.com/models/google/speech-embedding) tem Apache 2.0. Para redistribuição, falta esclarecer os arquivos da release ou exportar a partir de fontes e pesos com direitos explícitos e testar equivalência. O piloto usa os arquivos da release localmente.
- A revisão retreinada [Faber](https://huggingface.co/rhasspy/piper-voices/blob/2f358b6/pt/pt_BR/faber/medium/MODEL_CARD) tem corpus direto CC0 e modelo-base identificado. Está no [catálogo de cadeias de dados com uso comercial](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/COMMERCIAL_USE.md). A licença dos dados de voz e os direitos sobre os pesos são distintos. O [Piper](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/LICENSING.md) é GPL-3.0-or-later e só foi usado para gerar o corpus. O eSpeak NG, sob GPL, vem no Piper para fonemização. Nenhum deles integra a inferência.
- [ONNX Runtime](https://github.com/microsoft/onnxruntime) é MIT, [ONNX](https://github.com/onnx/onnx) é Apache 2.0 e [scikit-learn](https://github.com/scikit-learn/scikit-learn) é BSD-3-Clause. NumPy e SciPy são BSD-3-Clause. O TFLite Runtime (Apache 2.0) foi instalado por exigência do pacote no ambiente 3.11. Os nomes e as versões completas estão em `requirements.lock`.
- O piloto não usa classificadores prontos de wake word, Silero, nem os negativos pré-computados do ACAV100M. O modelo final do piloto é local e experimental; os resultados e hashes não constituem licença de redistribuição. Os áudios do operador não são incluídos no pacote.

## Resultados

Veja o [relatório do modelo 0.2.0](REPORT.md).

## Testes automatizados

```sh
QT_QPA_PLATFORM=offscreen venv/bin/python -m unittest discover -s pilots/matuto -v
QT_QPA_PLATFORM=offscreen venv/bin/python -m unittest discover -s tests -v
```

## Segundo treinamento e comparação com microfone

A versão experimental 0.3.0 usa um classificador com uma camada oculta e mineração de negativos difíceis. Consulte [REPORT-v2.md](REPORT-v2.md) para informações sobre os conjuntos, as métricas e a qualidade da coleta. A versão 0.2.0 continua disponível no mesmo diretório de modelos.

Na raiz do projeto, selecione uma versão para a sessão de microfone:

```sh
PYTHONPATH=pilots/matuto/work/runtime314 venv/bin/python pilots/matuto/pipeline.py --model 0.3.0 microphone
PYTHONPATH=pilots/matuto/work/runtime314 venv/bin/python pilots/matuto/pipeline.py --model 0.2.0 microphone
```

A linha `>>> MATUTO <<<` indica o evento. O contador é atualizado ao longo da sessão. O utilitário usa apenas indicação visual, evitando realimentar a entrada pelo alto-falante.

Para reproduzir o experimento, use um diretório `--work` que contenha os extratores, os conjuntos originais e o modelo 0.2.0. Mantenha as marcações de treino em um JSON separado dos metadados da coleta. O JSON recebe o ID do clipe e o campo `end` em segundos. Para um clipe de fala iniciado pela ativação, `tail` indica onde começa o recorte negativo posterior. Os comandos abaixo usam as marcações locais produzidas neste experimento. Execute `train` e `calibrate` uma vez por versão.

```sh
OPENBLAS_NUM_THREADS=1 pilots/matuto/.venv/bin/python pilots/matuto/second_training.py train --marks pilots/matuto/work/phonetic/operator-marks-train.json
OPENBLAS_NUM_THREADS=1 pilots/matuto/.venv/bin/python pilots/matuto/second_training.py calibrate
OPENBLAS_NUM_THREADS=1 pilots/matuto/.venv/bin/python pilots/matuto/second_training.py evaluate
OPENBLAS_NUM_THREADS=1 pilots/matuto/.venv/bin/python pilots/matuto/second_training.py evaluate --stress
OPENBLAS_NUM_THREADS=1 pilots/matuto/.venv/bin/python pilots/matuto/second_training.py evaluate --source operator
```
