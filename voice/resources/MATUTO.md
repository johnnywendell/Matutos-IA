# Classificador Matuto 0.3.0

O mantenedor do Assistente IA autorizou a distribuição da cópia original de `matuto.onnx` com o Harness na medida dos seus direitos. Este arquivo contém somente o classificador MLP treinado pelo projeto, com os parâmetros originais e os metadados ONNX `model_version=0.3.0`. Os pesos dos extratores e da voz de síntese, as gravações e os registros de treinamento ficam fora do pacote.

A síntese no treinamento usou Piper e a revisão [Faber 2f358b6](https://huggingface.co/rhasspy/piper-voices/blob/2f358b6/pt/pt_BR/faber/medium/MODEL_CARD), de corpus direto CC0, derivada de hifi_tts_92. Crédito de origem a Cori Samuel (leitora 92) e ao [Hi-Fi TTS](https://www.openslr.org/109/), dataset CC BY 4.0. O uso de Piper e eSpeak NG durante a geração de amostras não incorpora esses programas ao classificador. A listagem de dados do Piper não concede licença sobre pesos de voz.

Os dois extratores externos vêm do [openWakeWord v0.5.1](https://github.com/dscripka/openWakeWord/releases/tag/v0.5.1). A origem Apache-2.0 do [speech embedding do Google](https://www.kaggle.com/models/google/speech-embedding) não resolve os termos dos ONNX exportados. Acompanhe os esclarecimentos oficiais. [Questão de licença dos extratores](https://github.com/dscripka/openWakeWord/issues/357)
