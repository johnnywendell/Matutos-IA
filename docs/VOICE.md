# Voz local no Harness

A mesma sessão aceita texto digitado e fala transcrita. O botão Microfone da GUI e `/voice listen` no terminal iniciam a captura manual. A GUI também oferece a ativação experimental opcional com Matuto.

## Instalação e modelos

No ambiente virtual dedicado à instalação, instale o wheel padrão.

```sh
python -m pip install "dist/assistente_ia-0.8.0-py3-none-any.whl[voice]"
assistente setup --configure-voice
assistente doctor
assistente voice status
```

No checkout, instale com `.venv/bin/python -m pip install ".[voice]"`. PortAudio precisa estar disponível como biblioteca compartilhada do Linux. O backend de captura usa as entradas publicadas pelo PortAudio. O sistema de áudio, o ambiente gráfico e a marca da GPU ficam a critério do operador.

Obtenha os modelos somente após concordar com o download. Os cinco modelos do catálogo são conversões multilíngues CTranslate2 sob licença MIT. Instale `config.json`, `model.bin`, `tokenizer.json`, o arquivo `vocabulary.txt` ou `vocabulary.json` da origem e `preprocessor_config.json` quando publicado. A captura e a transcrição leem apenas os arquivos locais.

| Modelo | Tamanho estimado | Subdiretório de `models/stt/` | Origem |
| --- | ---: | --- | --- |
| Base | 148 MB | `faster-whisper-base` | [Systran Base](https://huggingface.co/Systran/faster-whisper-base/tree/main) |
| Small | 486 MB | `faster-whisper-small` | [Systran Small](https://huggingface.co/Systran/faster-whisper-small/tree/main) |
| Medium | 1.531 MB | `faster-whisper-medium` | [Systran Medium](https://huggingface.co/Systran/faster-whisper-medium/tree/08e178d48790749d25932bbc082711ddcfdfbc4f) |
| Large-v3 Turbo | 1.622 MB | `faster-whisper-large-v3-turbo` | [Dropbox Dash Turbo](https://huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo/tree/0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf) |
| Large-v3 | 3.091 MB | `faster-whisper-large-v3` | [Systran Large-v3](https://huggingface.co/Systran/faster-whisper-large-v3/tree/edaa852ec7e145841d8ffdb056a99866b5f0a478) |

O diretório fica em `data/models/stt/` no checkout e em `${XDG_DATA_HOME:-$HOME/.local/share}/assistente-ia/models/stt/` na instalação. `voice status` exibe o caminho efetivo. Use um único `--data-dir` dedicado se quiser compartilhar a árvore entre execuções com a mesma base de dados. Pesos ficam fora do backup. O reconhecedor exige o diretório local completo e carrega o tokenizador local para evitar a busca remota de arquivos.

## Captura e reconhecimento

SoundDevice (MIT) usa PortAudio (licença permissiva) e buffers PCM sem precisar de NumPy no callback. PyAudio (MIT) também usa PortAudio, mas acrescentaria outra integração e normalmente exige cabeçalhos para instalação no Linux. O callback apenas enfileira blocos de 20 ms. A captura negocia PCM mono de 16 bits a 16 kHz e tenta a taxa nativa quando preciso. PyAV usa o reamostrador do FFmpeg uma única vez antes do STT.

O VAD usa energia RMS em cada quadro com limiar configurável. Três quadros ativos abrem a janela, que inclui áudio anterior e uma pequena cauda. Silêncio contínuo encerra a captura. Esse mecanismo tem baixo custo de CPU e RAM e dispensa um modelo adicional. Pode confundir ruído contínuo com fala ou cortar uma voz muito baixa. Silero VAD (MIT) tem classificação treinada. O filtro Silero incluso no Faster Whisper opera na etapa de transcrição quando `stt_vad` é `"silero"`. O padrão `"off"` conserva o fluxo anterior. O VAD por energia decide o término da gravação em ambos os casos. O limiar, as pausas e o microfone real precisam ser ajustados conforme o ambiente.

Faster Whisper (MIT) usa CTranslate2 (MIT), NumPy e PyAV. ONNX Runtime faz parte das dependências do pacote Faster Whisper. CPU com INT8 é o padrão e preserva a VRAM do LLM. O modelo permanece carregado entre gravações manuais da sessão, e `/voice off` e a saída liberam sua referência. CUDA exige configuração explícita e um ambiente compatível. Whisper.cpp (MIT) é uma alternativa Linux com quantização e sem dependência da ABI Python. Seu executável convencional recarrega o modelo por chamada. Faster Whisper permite reutilização em processo, recebe amostras em memória e tem wheels compatíveis com CPython 3.14 no Linux x86-64. Base ocupa menos disco e tende a exigir menos recursos. Small oferece maior capacidade para reconhecer textos difíceis. Compare a precisão e o custo usando os mesmos clipes. [SoundDevice](https://pypi.org/project/sounddevice/) · [PyAudio](https://people.csail.mit.edu/hubert/pyaudio/) · [PortAudio](https://www.portaudio.com/license.html) · [Faster Whisper](https://github.com/SYSTRAN/faster-whisper) · [CTranslate2](https://pypi.org/project/ctranslate2/) · [Whisper.cpp](https://github.com/ggml-org/whisper.cpp) · [Silero](https://github.com/snakers4/silero-vad).

## Configuração e uso

`voice.json` tem campos opcionais e um template no wheel. `enabled` habilita `/voice listen` por padrão. `--voice` ou `/voice on` habilitam na conversa atual, e `/voice off` desabilita até uma nova ativação. `device` aceita `"default"`, um ID inteiro ou o nome exato, qualificado por `"backend: nome"` se preciso. IDs podem mudar entre inicializações e nomes podem ser ambíguos. Uma seleção explícita indisponível gera erro.

Os padrões são 5 s para início, 30 s de duração máxima, 900 ms de silêncio final, 240 ms de janela anterior e −40 dBFS. Ajuste `start_timeout_s`, `max_duration_s`, `end_silence_ms`, `pre_roll_ms` e `threshold_dbfs` conforme o dispositivo. O STT usa `model: "small"`, `language: "pt"`, `execution: "cpu"`, `compute_type: "int8"` e `threads: 4`. Use `"pt"` ou `"en"` para fixar o idioma, `"auto"` para detectar o idioma inicial e `"multilingual"` para repetir a detecção durante a decodificação. A detecção opera em segmentos e a troca de idioma dentro da mesma frase continua dependente do modelo. O backend sempre transcreve. `review_transcription: false` permite enviar automaticamente transcrições comuns após a ativação manual. Transcrições sinalizadas sempre passam pela revisão. O padrão apresenta confirmação, edição, descarte e nova gravação.

```sh
venv/bin/python main.py voice devices
.venv/bin/assistente voice status
venv/bin/python main.py voice transcribe fala.wav
venv/bin/python main.py --temporary --voice
```

A transcrição administrativa aceita WAV PCM mono de 16 bits, de 8 a 192 kHz, até 25 MiB e dentro da duração máxima configurada. Ela mostra texto, idioma, segmentos e tempos. O WAV nunca vira um pedido ao agente nesse comando. A métrica de fator de tempo real divide o tempo de processamento pela duração do áudio. O pico de RSS corresponde ao processo inteiro. Use o monitor de GPU do sistema para VRAM. Na conversa, `/verbose on` mostra eventos de captura e STT. As métricas do Harness continuam mostrando o tempo de inferência do LLM.

## Seleção e vocabulário

```sh
venv/bin/python main.py voice models
venv/bin/python main.py voice model info large-v3-turbo
venv/bin/python main.py voice model select large-v3-turbo
venv/bin/python main.py voice transcribe fala.wav --model medium
```

`voice models` distingue catálogo, diretório instalado, arquivos locais presentes, seleção e carga em memória. A presença dos arquivos é uma verificação estrutural. O carregamento confirma a compatibilidade. `voice model select` altera somente o campo `model` usando o backup e a validação de configuração. Na conversa, `/voice models`, `/voice status` e `/voice model NOME` exibem e alteram a seleção da sessão. `/voice model default` retoma a preferência do arquivo. A troca libera o modelo anterior e a próxima captura carrega o escolhido.

Campos opcionais de `voice.json` que podem ser mesclados à configuração atual:

```json
{
  "beam_size": 5,
  "hotwords": ["Downloads", "YouTube", "Python", "VRAM", "RAM", "GPU", "Django", "Docker", "Dolphin"],
  "initial_prompt": "Abra a pasta Downloads. Consulte a memória VRAM da GPU. Pesquise Python no YouTube.",
  "stt_vad": "off"
}
```

O padrão usa listas e prompt vazios. O vocabulário aceita até 64 itens de até 64 caracteres, deduplicados sem distinguir maiúsculas. O prompt aceita até 512 caracteres. A combinação precisa caber em metade da janela de decodificação do modelo. Use termos relevantes e exemplos curtos. A função de composição pode receber listas adicionais de agentes e Skills no futuro. Por enquanto, o operador fornece o vocabulário global. Hotwords e prompt só influenciam a decodificação.

A CLI mostra saturação, pico e RMS em dBFS e duração aproximada acima do limiar após a reamostragem. Com `/verbose on`, mostra tempos de abertura, captura, silêncio final, processamento e disponibilidade após liberação da entrada. A duração acima do limiar estima energia e pode incluir ruído. A revisão aponta padrões como decodificação fraca, alta compressão acompanhada de log-probabilidade baixa, segmentos repetidos e saturação. Esses indicadores também podem ocorrer com fala legítima. Probabilidade de idioma e indicadores de segmento são saídas do decodificador.

## Corpus e benchmark local

```sh
venv/bin/python main.py voice record vram 'Quanto de memória VRAM estou utilizando?' --category mixed
venv/bin/python main.py voice benchmark /caminho/manifest.json
venv/bin/python main.py voice benchmark /caminho/manifest.json --model large-v3-turbo --threads 4 --threads 6 --threads 8 --variants
```

A gravação explícita cria um WAV e um manifesto em `voice/benchmark/NOME` na área de dados. Para combinar gravações, monte um manifesto com uma entrada por WAV. Os caminhos são relativos ao manifesto ou absolutos:

```json
{
  "samples": [
    {"wav": "vram/audio.wav", "reference": "Quanto de memória VRAM estou utilizando?",
     "category": "mixed", "technical": ["memória VRAM"], "acronyms": ["VRAM"]},
    {"wav": "ruido.wav", "reference": "", "category": "silence"}
  ]
}
```

Use as categorias `pt`, `en`, `mixed` e `silence`. `technical`, `acronyms`, `names` e `codes` aceitam listas opcionais de termos esperados. Inclua clipes curtos, longos e ruído sem fala. A opção `--variants` compara idiomas, Silero e o vocabulário configurado em combinações isoladas. Um modelo é carregado por vez. Use um processo por modelo e contagem de threads para comparar picos de RSS. Rode com CPU ociosa e sem inferência concorrente quando quiser comparar latência isolada.

WER e CER dividem a distância de edição pelo total de palavras ou caracteres de referência das amostras com fala. A comparação aplica NFC e casefold, descarta pontuação externa e preserva diacríticos, dígitos, hífens e apóstrofos internos. CER inclui espaços entre palavras. Os termos precisam aparecer como sequência exata de palavras normalizadas. Saídas em clipes sem fala entram na contagem de alucinações, junto à taxa de frases exatas e transcrições vazias. Os resultados incluem tempos e qualidade por WAV, agregados por categoria e uma passagem quente no modelo selecionado. CPU de processo dividida pelo tempo de parede pode passar de 100% quando há várias threads. RSS após liberar a referência pode incluir memória reservada pelo alocador nativo.

## Teste físico

Para testar o microfone como operador:

1. Liste as entradas e configure a selecionada em `voice.json`.
2. Abra `--temporary --voice` com seu LLM local e digite `/voice listen`. Aguarde o aviso de microfone ativo e faça uma pergunta curta. Depois repita com uma pausa natural.
3. Confira a indicação de microfone liberado. Corrija ou confirme a transcrição e confira a resposta do mesmo agente. Alterne com uma pergunta digitada.
4. Experimente `Ctrl+C` aguardando fala, durante a gravação e durante a revisão. Confirme no indicador de áudio do sistema que a entrada foi liberada. Repita a ativação para verificar que a entrada pode ser reaberta.
5. Em uma sessão dedicada, solicite uma ação que exija autorização e recuse no prompt textual. Encerre com `/voice off` e consulte o estado com `/voice status`.

O áudio capturado fica em RAM. O texto confirmado segue o histórico e a política de transferência do provedor do Harness. `--temporary` preserva as regras de persistência da conversa. Autorizar o texto e autorizar uma ferramenta são decisões distintas. O cancelamento cooperativo interrompe a captura nos pontos de verificação e descarta transcrições pendentes. Uma chamada nativa de carregamento ou reconhecimento pode atrasar o atendimento de Ctrl+C até devolver o controle ao Python.

## Referência histórica do MVP 0.6.0 no Manjaro x86-64 com Python 3.14.10

Quatro gravações humanas do conjunto de validação `pt_br` do Google FLEURS, IDs 1550, 1554, 1609 e 1633, totalizaram 45,18 s. Usei os mesmos WAVs PCM mono de 48 kHz para ambos os modelos, CPU INT8 e quatro threads. O backend converteu para 16 kHz. A taxa de erro de palavras compara os tokens convertidos para minúsculas, descartando pontuação, sem correções de numerais ou diacríticos. [Google FLEURS, CC BY 4.0](https://huggingface.co/datasets/google/fleurs).

| Modelo | Carga em processo novo | Mediana STT na primeira passagem | Mediana em reuso | Fator de tempo real em reuso | CPU em reuso, 4 clipes | Pico RSS | Erro de palavras |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Base | 0,31 s | 0,81 s | 0,37 s | 0,032 | 10,27 s | 499 MiB | 12/75 (16,0%) |
| Small | 0,50 s | 1,47 s | 1,31 s | 0,115 | 24,44 s | 1.211 MiB | 7/75 (9,3%) |

Na frase curta, a referência foi “Ele montou uma campainha sem fio, disse.” O Base registrou “Ele mantou uma companhia sem fio, disse.” O Small registrou “Ele mantou uma campainha sem fio, disse.” Ambos preservaram 70 e 41 no clipe de números, mas interpretaram “11 quatros e 2 seis” como “11, 4 e 2, 6”. O ensaio tem amostra pequena e não mede a precisão em fala espontânea ou sob ruído do microfone.

O VAD também preservou uma pausa de 360 ms inserida no clipe longo com ruído sintético de baixa amplitude e encerrou após 900 ms de silêncio abaixo do limiar.

Uma sondagem de GPU durante nova execução do Small em CPU não observou alocação de VRAM atribuída ao processo STT. No fluxo WAV → transcrição Small → revisão automatizada → Harness local, o clipe curto teve latência total de 1,29 s com Qwen 9B e 2,77 s com Qwen 14B. O LLM levou 0,11 s e 1,50 s, respectivamente. Ambos recuperaram o objeto mencionado no turno quando perguntados novamente por texto. As perguntas de RAM, GPU e comando foram fornecidas na etapa de edição da revisão. O 14B pediu autorização do comando e recebeu recusa. O 9B respondeu sem chamar a ferramenta. A abertura de aplicativo foi simulada na suíte Ollama, usando os dois modelos.

Em três pares com a mesma pergunta após aquecer cada LLM, a mediana de inferência foi de 1,032 s sem STT e 1,070 s após transcrever com Small no 9B. No 14B, foi de 4,198 s e 4,324 s. O STT permaneceu carregado nas medições após a transcrição e as respostas tiveram comprimentos diferentes. A amostra não permite isolar uma diferença causada pelo STT.

O PortAudio enumerou entradas e o dispositivo padrão ALSA no host. No sandbox, a enumeração nativa excedeu o prazo e `doctor` devolveu a indisponibilidade. Permanecem pendentes o teste físico, a medição de abertura e silêncio no dispositivo e uma medição isolada do impacto do STT sobre o LLM com carga equivalente.

Veja o [relatório de validação do MVP 0.6.1](MVP_0.6.1.md).

## Ativação experimental com Matuto

O Matuto 0.3.0 fica desabilitado por padrão. A página **Ativação por voz** da central permite editar os ajustes, aplicar à execução atual ou salvar em `voice.json`. O botão **Pausar Matuto** fecha o microfone em espera e mantém o modelo carregado. O operador pode retomar pelo mesmo botão. A CLI consulta os mesmos ajustes em `voice status` ou `/voice status` e oferece captura manual com `/voice listen`.

### Preparação local

O extra `voice` instala NumPy, ONNX Runtime e o restante da pilha de voz. A distribuição usa diretamente o runtime ONNX em CPU e dispensa o ambiente de treinamento do piloto. Inicie a GUI com `.venv/bin/assistente --gui` após instalar o extra `full`.

O diretório padrão, relativo aos dados XDG do Harness, é `models/wake/matuto-0.3.0`. Para habilitar o recurso, coloque no diretório apenas cópias que o operador está autorizado a usar, com os nomes `matuto.onnx`, `melspectrogram.onnx` e `embedding_model.onnx`. Também é possível escolher o diretório pela central. O classificador treinado e os extratores ficam fora do pacote. A licença dos extratores exportados permanece em discussão e a autorização para os pesos do classificador deve ser confirmada com o titular. Quando não houver cópias autorizadas, use a captura manual com pesos STT autorizados. Confira o estado em `.venv/bin/assistente voice status`. [Discussão de licença dos extratores](https://github.com/dscripka/openWakeWord/issues/357)

A configuração padrão usa limiar **0,975**, **três blocos consecutivos de 80 ms**, 5 s de espera por fala depois da confirmação, 900 ms de silêncio para encerrar e 30 s de duração máxima da captura do comando. A GUI mantém uma janela de até 1,6 s de áudio anterior à confirmação e usa o mesmo stream para coletar o comando. Durante outros turnos e aprovações o detector fica suspenso. Os três modelos ONNX da ativação executam em CPU. O STT continua usando o dispositivo configurado na página **Voz**.

A submissão automática exige uma transcrição válida com “Matuto” inicial, texto subsequente e energia de fala no intervalo atribuído ao comando pelo Whisper. A interface remove somente a ocorrência inicial. Um comando em que o Whisper omita ou reconheça com outra grafia a ativação é descartado. Ao desativar **Enviar automaticamente comandos válidos**, a GUI abre a revisão. O botão **Microfone** conserva sua própria revisão. Cada autorização de ferramenta usa a confirmação existente do Harness.

A indicação visual muda no momento da ativação. Os dois sinais opcionais têm tons distintos e são reproduzidos após o fechamento da entrada para preservar comandos emendados e evitar gravação dos sinais. A escuta volta após a conclusão do turno. A ativação processa áudio em memória. A instalação básica e os pacotes do Harness mantêm os pesos do detector, os extratores e gravações pessoais fora da distribuição. Consulte as pendências no [relatório de publicação](RELEASE-001.md).

### Aceitação física no Manjaro

1. Inicie a GUI no ambiente acima, abra **Ativação por voz**, selecione o modelo e habilite-o para a execução atual. Confirme **Aguardando Matuto** e a entrada ativa no indicador do sistema.
2. Diga em sequência rápida “Matuto diga a palavra Matuto”. Confira que “diga” chegou inteira, que a ocorrência dentro do comando permanece e que há uma única mensagem. Repita com uma pausa curta e outra de cerca de 2 s.
3. Diga apenas “Matuto”, aguarde o retorno à espera e confirme ausência de mensagem. Repita com ruído e palavras semelhantes sem comando. Registre separadamente falsos disparos do detector e mensagens indevidas durante uma sessão mais longa.
4. Use **Microfone** enquanto o detector aguarda e confirme que a transcrição fica para edição e envio manual. Peça por voz uma operação sabidamente configurada para pedir autorização e recuse no diálogo. Verifique que a operação não foi executada.
5. Ative cada sinal separadamente e depois ambos. Confira a indicação visual imediata, os sons depois da captura e a ausência de nova ativação ou interferência no texto. Use **Pausar Matuto**, confirme que a entrada foi liberada e retome.
6. Feche a GUI em execuções separadas durante a espera, gravação, transcrição e processamento. Confirme o cancelamento quando solicitado, a saída do processo e a liberação do dispositivo. Reabra após salvar um ajuste e confira o valor via `.venv/bin/assistente voice status`.
7. Para comparar CPU, use o mesmo host, janela de 60 s após estabilização e percentual de um núcleo. Compare, nesta ordem, silêncio sintético do piloto, piloto com microfone em ambiente quieto e GUI ativa. Anote CPU do processo, do servidor de áudio e RSS, além de dispositivo, backend, frequência e tamanho de bloco.

No ensaio com ONNX e Whisper reais, juntei oito ativações sintéticas reservadas à mesma frase. Sem pausa, seis comandos foram enviados ao fluxo de submissão com a primeira palavra preservada e dois ficaram sem disparo. Com pausa de 200 ms, sete chegaram com a primeira palavra preservada e um ficou sem disparo. Nenhuma das oito ativações isoladas gerou comando. O ensaio valida o encaminhamento da primeira palavra quando o detector dispara. A taxa de detecção com fala emendada no desktop ainda requer aceitação física.

Nos testes sintéticos de CPU do MVP, o detector em tempo real consumiu 6,99–7,00% de um núcleo com blocos em processo e 7,51–7,52% com fila e produtor em thread (duas janelas de 8 s por cenário). O relatório anterior dos clipes limpos dividiu o tempo de CPU pela duração do áudio e registrou 2,50%. O ensaio anterior com silêncio ritmado registrou 6,13%. A diferença de método já explica parte da divergência. A fila acrescentou cerca de 0,5 ponto percentual no ensaio atual. O valor de 8,6% do microfone físico foi observado pelo operador no utilitário. O custo específico do backend, dos callbacks, do indicador e da entrada física continua por medir em condições equivalentes.
