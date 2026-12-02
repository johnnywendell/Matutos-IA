# MVP 0.6.1 — Reconhecimento de voz local

## Diagnóstico e arquitetura

Os relatos do operador mostram confusões lexicais e semânticas em termos como Downloads, Python e VRAM. O reconhecimento de RAM no lugar de VRAM pode produzir uma consulta diferente mesmo quando a Skill funciona como projetada. As gravações dessas tentativas físicas não foram usadas neste ensaio. A origem de cada erro específico permanece indeterminada. O diagnóstico agora expõe nível, pico, saturação, duração acima do limiar, idioma e sinais do decodificador para separar hipóteses acústicas e de reconhecimento em um próximo teste físico.

O MVP 0.6.0 usava captura PortAudio, VAD por energia, reamostragem com PyAV, Faster Whisper com Base ou Small e revisão antes de `InteractionRequest`. O MVP 0.6.1 preserva esse caminho e acrescenta catálogo, seleção de sessão, parâmetros de decodificação, filtro posterior opcional e revisão obrigatória em caso de suspeita. O agente, a sessão, o LLM, as Skills, o histórico e a autorização continuam no Harness. A captura entrega PCM ao reconhecedor depois que a entrada é liberada. O modo de corpus reutiliza a captura sem executar um turno de agente.

O registro inicial apontava alterações rastreadas e arquivos novos que já existiam. A recuperação contém o patch binário, o estado do Git e o arquivo compactado de fontes e foi verificada por SHA-256. Artefatos privados de recuperação em `/tmp/harness-061-recovery.tar.gz`, `/tmp/harness-061-tracked.patch` e `/tmp/harness-061-status`. O HEAD de referência era `baef793c0e98d1f7fdf49b818357796e1b79ae18`.

## Condições e fontes

Faster Whisper 1.2.1, CTranslate2 4.9.1, PyAV 19.0.2, NumPy 2.5.5, ONNX Runtime 1.32.0 e SoundDevice 0.5.6 em Python 3.14.10. Base e Small reaproveitados. Medium, Turbo e Large-v3 baixados em revisões fixadas, com os tamanhos e hashes publicados verificados antes de promover os diretórios. Os cinco carregaram via CTranslate2 em CPU INT8. Licença e revisões estão no [guia de voz](VOICE.md).

Quatro gravações humanas públicas de validação `pt_br` do FLEURS, IDs 1550, 1554, 1609 e 1633, PCM mono a 48 kHz reamostrado a 16 kHz, total de 45,18 s e 75 palavras de referência. Um clipe separado de quatro segundos de ruído sintético sem fala, com semente 61 e amostras PCM uniformes de −650 a 650, testou transcrições espúrias. A amostra humana contém fala lida, alguns nomes, números e o termo inglês “ski bums”. A tabela principal usa as amostras em português. Um clipe humano separado em inglês verifica o comportamento dos modos de idioma no Turbo. Ainda falta um corpus técnico com trocas de idioma e siglas de informática. [Google FLEURS, CC BY 4.0](https://huggingface.co/datasets/google/fleurs).

## Cinco modelos em português fixo e quatro threads

| Modelo | WER | CER | Exatas | Curtas/longas STT (s) | RTF | Carga (s) | Mediana quente (s) | RSS antes/carga/saída/pico (MiB) | CPU na fala (s / %) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| base | 16.0% | 5.8% | 0/4 | 0.29/0.40 | 0.030 | 0.29 | 0.35 | 28/438/263/686 | 10.37 / 753% |
| small | 9.3% | 4.5% | 1/4 | 0.63/0.98 | 0.072 | 0.46 | 0.89 | 28/1002/414/1299 | 17.91 / 547% |
| medium | 8.0% | 3.6% | 1/4 | 1.71/2.58 | 0.193 | 1.25 | 2.20 | 28/1698/1017/2265 | 39.66 / 455% |
| large-v3-turbo | 8.0% | 3.8% | 1/4 | 2.53/2.89 | 0.240 | 1.24 | 2.65 | 28/1929/341/2244 | 48.21 / 444% |
| large-v3 | 8.0% | 3.8% | 1/4 | 3.41/4.49 | 0.346 | 2.33 | 3.83 | 28/3529/2071/4234 | 66.74 / 427% |

Carga medida em processo novo, com cache do sistema operacional em estado natural. As durações são de STT após a entrada estar disponível, incluindo reamostragem e diagnóstico. Na sessão, a primeira carga precede a abertura do microfone. A passagem quente reutiliza modelo e processo. O RSS de saída é após liberar a referência. A CPU é a razão entre tempo de CPU e tempo de parede somados, com 100% equivalente a um núcleo. Os números são amostras observadas, sujeitos a variação de carga e cache.

### Erros por frase e categoria

| Modelo | 1554 curta | 1550 longa | 1609 números | 1633 transporte | Termo “ski bums” | Nomes | Números | Ruído sem fala |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| base | 2 | 4 | 5 | 1 | 0/1 | 0/2 | 4/4 | vazio |
| small | 1 | 0 | 5 | 1 | 1/1 | 0/2 | 4/4 | vazio |
| medium | 1 | 0 | 4 | 1 | 1/1 | 0/2 | 4/4 | vazio |
| large-v3-turbo | 0 | 2 | 3 | 1 | 0/1 | 1/2 | 4/4 | “Tchau.” (suspect) |
| large-v3 | 0 | 1 | 4 | 1 | 1/1 | 0/2 | 4/4 | “Obrigado por assistir.” (suspect) |

As quatro colunas por ID contam edições de palavras. Base juntou “ski bums” e usou “companhia” na frase curta. Small e Medium registraram “mantou” na curta. Turbo e Large-v3 acertaram “Ele montou uma campainha sem fio, disse”. Turbo registrou “Ski Bumps”, e Turbo e Large-v3 usaram “esquiar” no lugar de “esquiarem”. Todos trocaram “Neste” por “Nesse” no clipe de transporte. Nenhum preservou “Robin Uthappa” na forma de referência. Todos retiveram os quatro números anotados, mas alteraram a estrutura de “11 quatros e 2 seis”. Nenhum clipe humano ficou vazio. Pontuação externa e caixa seguem a normalização descrita no guia.

## Threads em CPU INT8

| Modelo | Threads | Carga (s) | RTF fala | Mediana quente (s) | Pico RSS (MiB) | CPU (s / %) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| medium | 4 | 1.25 | 0.193 | 2.20 | 2265 | 39.66 / 455% |
| medium | 6 | 1.58 | 0.246 | 4.54 | 2151 | 68.27 / 613% |
| medium | 8 | 1.26 | 0.279 | 3.16 | 2224 | 103.52 / 822% |
| large-v3-turbo | 4 | 1.24 | 0.240 | 2.65 | 2244 | 48.21 / 444% |
| large-v3-turbo | 6 | 1.50 | 0.255 | 3.08 | 2321 | 69.19 / 600% |
| large-v3-turbo | 8 | 1.47 | 0.405 | 4.43 | 2237 | 136.13 / 745% |

A qualidade permaneceu idêntica entre contagens para cada candidato. As medições de seis e oito threads fizeram parte da primeira bateria, com outras validações acontecendo no host em parte do período. Mantenha quatro até repetir essa comparação com o host ocioso.

## Idioma, vocabulário e Silero no Turbo

| Configuração | WER | CER | Exatas | Ruído |
| --- | ---: | ---: | ---: | --- |
| configured | 8.0% | 3.8% | 1/4 | Pesquise Python no YouTube. |
| baseline | 8.0% | 3.8% | 1/4 | Tchau. |
| en | 62.7% | 36.3% | 0/4 | Thank you. |
| auto | 8.0% | 3.8% | 1/4 | Thank you. |
| multilingual | 8.0% | 3.8% | 1/4 | Thank you. |
| hotwords | 8.0% | 3.8% | 1/4 | E aí |
| initial_prompt | 8.0% | 3.8% | 1/4 | Pesquise Python no YouTube. |
| combined | 8.0% | 3.8% | 1/4 | Pesquise Python no YouTube. |
| silero | 9.3% | 4.3% | 1/4 | vazio |

Idiomas iniciais detectados nos quatro clipes em ordem longa, números, transporte e curta. auto = pt, pt, pt, pt; multilingual = pt, pt, pt, pt.

Um clipe humano suplementar de 11 s, em inglês, foi convertido para PCM mono 16 kHz. A referência é “And so, my fellow Americans, ask not what your country can do for you, ask what you can do for your country.” [Amostra JFK dos testes oficiais do Faster Whisper](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/tests/data/jfk.flac).

| Modo no Turbo | Idioma inicial | WER | CER | Transcrição |
| --- | --- | ---: | ---: | --- |
| pt | pt | 118.2% | 79.8% | E então, meus queridos americanos, não se diga o que seu país pode fazer para você, se diga o que você pode fazer para seu país. |
| en | en | 0.0% | 0.0% | And so, my fellow Americans, ask not what your country can do for you, ask what you can do for your country. |
| auto | en | 0.0% | 0.0% | And so, my fellow Americans, ask not what your country can do for you, ask what you can do for your country. |
| multilingual | en | 0.0% | 0.0% | And so, my fellow Americans, ask not what your country can do for you, ask what you can do for your country. |

No reteste direcionado do ruído com a regra final, o estado foi baseline = suspect, auto = suspect, prompt = suspect, silero = empty.

Hotwords, prompt e combinação devolveram o mesmo WER da linha de base nos quatro clipes humanos. No ruído, o prompt fez o decodificador reproduzir literalmente a frase “Pesquise Python no YouTube”. O Silero deixou esse clipe vazio e acrescentou um erro de palavra no conjunto humano. O caso mostra a necessidade de medir falsas transcrições ao avaliar vocabulário.

A API confirmou os parâmetros `initial_prompt`, `hotwords`, `multilingual`, metadados de idioma, probabilidade de ausência de fala, log-probabilidade, compressão, timestamps e suporte opcional a probabilidades de palavras. O backend compõe hotwords com o contexto anterior inicial. O modo por segmento redetecta o idioma da janela em tempo de decodificação. O idioma devolvido nos metadados é o inicial, e misturas dentro de uma frase precisam ser verificadas pelo texto. O idioma inglês fixo sobre fala em português serve como controle. O produto usa `task=transcribe` em todos os modos. Forçar português produziu uma versão em português do clipe em inglês apesar dessa tarefa. Auto ou inglês fixo preservaram a fala nesse clipe. Probabilidade de palavras foi mantida fora do fluxo por exigir alinhamento adicional e por não indicar fidelidade semântica.

Em replay por blocos de 20 ms, a captura por energia detectou tanto a fala curta quanto o ruído. Produziu 3,86 s de áudio da fala de 5,88 s e 4,06 s do ruído de 4 s, após completar a entrada com silêncio. O encerramento aconteceu após 900 ms abaixo do limiar e preservou 60 ms da cauda. O RMS do ruído foi −38,83 dBFS, acima do limiar de −40 dBFS. Os clipes humanos tinham pico entre −13,92 e −3,25 dBFS e nenhuma saturação após reamostragem. O teste caracteriza a energia e o filtro posterior em arquivos, sem medir nível do microfone do operador. Silero opera só após a captura.

No primeiro ensaio, Turbo produziu “Tchau.” no ruído com `no_speech_prob` perto de zero e log-probabilidade média de −0,86. Large-v3 produziu “Obrigado por assistir.” com `no_speech_prob` de 0,79 e segmento até 29,98 s num clipe de 4 s. Esses resultados motivaram cruzar nível baixo e estável com decodificação fraca, e sinalizar segmentos com duração incompatível com o áudio, inclusive quando a probabilidade de ausência de fala é baixa. Os indicadores orientam a revisão do texto e podem sinalizar fala legítima.

## Ollama e validação

- `qwen3.5:9b` passou nas três integrações com o Ollama real. No WAV humano → Small → revisão automatizada → Harness, o turno levou 2.79 s, com 0.12 s atribuídos ao LLM. O turno digitado seguinte recuperou o objeto “campainha”. Na amostra de permissão, uma solicitação de terminal inserida na etapa de edição da revisão pediu autorização e recebeu recusa.
- `qwen3:14b` passou nas três integrações com o Ollama real. No WAV humano → Small → revisão automatizada → Harness, o turno levou 4.73 s, com 1.90 s atribuídos ao LLM. O turno digitado seguinte recuperou o objeto “campainha”. Na amostra de permissão, uma solicitação de terminal inserida na etapa de edição da revisão pediu autorização e recebeu recusa.
- `qwen3.5:9b`, em 3 pares com solicitação e limite de decodificação iguais, mediana de 0.062 s sem o STT e 0.062 s após transcrever, com o Turbo ainda em RAM. As sondagens após STT não listaram alocação de VRAM ao PID do reconhecedor. A amostra descreve execução sequencial e não estima concorrência entre as inferências.
- `qwen3:14b`, em 3 pares com solicitação e limite de decodificação iguais, mediana de 0.085 s sem o STT e 0.084 s após transcrever, com o Turbo ainda em RAM. As sondagens após STT não listaram alocação de VRAM ao PID do reconhecedor. A amostra descreve execução sequencial e não estima concorrência entre as inferências.

A suíte de referência rodou 152 testes, com 22 pulados. A regressão final rodou 159 testes, com 22 pulados e 137 aprovados. Inclui seleção temporária e persistente, preferência legada, falhas de disponibilidade, reutilização e descarregamento, mapeamento das opções ao backend, revisão suspeita, descarte, cancelamento e as regressões anteriores. `pip check` no ambiente de desenvolvimento e nos ambientes isolados, e `git diff --check` aprovados. Nenhuma falha foi registrada na suíte padrão de referência.

O wheel `assistente_ia-0.6.1-py3-none-any.whl` foi instalado fora do checkout. A instalação mínima confirmou ausência de bibliotecas de voz. A instalação com o extra `voice` passou por setup XDG, validação, seleção com backup, benchmark e transcrição local do clipe curto, com pesos acessados na área XDG e Hugging Face em modo offline. O wheel contém código e defaults, sem pesos. SHA-256 `376f42f5a515bb623e3089778ac96707dc3009dbc241d13a2378c5cd4611bf5e`. Nenhuma dependência foi adicionada ou substituída.

## Seleção e validação física

Manter Small em CPU INT8 e quatro threads como padrão. O corpus mostrou melhora de uma palavra em 75 nos três modelos maiores, com diferenças por frase e custo de CPU maior. Medium é a alternativa inicial de custo e qualidade para o próximo ensaio. Turbo é o candidato para verificar acerto de comandos curtos, com Silero como variante para testar ruído. Os dados disponíveis ainda não medem o acerto de VRAM, Downloads e Python na voz do operador.

Use `venv/bin/python main.py --temporary --voice`, depois `/voice models`, `/voice model large-v3-turbo`, `/verbose on` e `/voice listen`. Repita com `/voice model medium` e `/voice model default`. Teste pares como RAM/VRAM, Downloads, Python no YouTube, siglas, códigos, pausas e ruído ambiente. Confira a transcrição antes de enviar. Para registrar referências e repetir o mesmo corpus, use `voice record` e `voice benchmark` conforme o [procedimento de benchmark](VOICE.md#corpus-e-benchmark-local).

A aceitação fica pendente de teste físico do operador, corpus técnico em português, inglês e misto, e medição real de abertura, fim de fala, espera do VAD e latência. Revisão contextual por um LLM pode futuramente propor alternativas após o STT por opção explícita, com texto original e proposta revisáveis. Essa opção acrescentaria latência, disputaria recursos e poderia mudar a intenção. TTS, wake word, escuta contínua e interface gráfica seguem no roadmap.

Após a rodada documentada acima, o operador fez testes físicos preliminares satisfatórios com Large-v3 Turbo. Foram reportados cerca de 2,36 s com quatro threads e 3,78 s com oito, além de melhora no reconhecimento de React Native, Beatles, Pink Floyd, Apple, NVIDIA e Google. A versão é funcional para continuidade. Permanecem as validações complementares de precisão, ruído, início e fim da fala e latência completa.

## Arquivos desta entrega

- Criados `voice/benchmark.py` e este relatório.
- Alterados `voice/settings.py`, `voice/stt.py`, `voice/interaction.py`, `interfaces/voice_cli.py`, `interfaces/entrypoint.py`, `interfaces/web_cli.py`, `interfaces/setup.py`, `config/distribution/voice.json`, `core/version.py`, `tests/test_voice.py`, `README.md`, `docs/VOICE.md`, `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, `docs/INSTALLATION.md`, `docs/CHANGELOG.md` e `logs/ACTIVITY_LOG.md`.
- Três diretórios locais de pesos e um wheel gerado. Nenhum arquivo removido.
