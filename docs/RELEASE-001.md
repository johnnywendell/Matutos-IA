# RELEASE-001 · MVP 0.8.0 experimental

O fluxo de instalação parte dos templates públicos e funciona com diretórios XDG novos. A publicação depende da decisão de licença do responsável e da revisão da árvore pública antes de criar o repositório no GitHub.

## Instalação e dependências

`pyproject.toml` é a declaração de dependências do Harness. O pacote mínimo usa a biblioteca padrão. `full` reúne os extras abaixo. `dev` acrescenta o empacotador `build`. O lock do piloto pertence ao treinamento independente e fica fora da árvore pública.

| Extra | Bibliotecas principais | Recurso externo |
| --- | --- | --- |
| `gui` | PySide6 Essentials e Shiboken resolvido pelo pip | Sessão gráfica e bibliotecas do Qt |
| `voice` | SoundDevice, Faster Whisper, NumPy, PyAV, CTranslate2, ONNX Runtime | PortAudio, entrada de áudio e pesos autorizados |
| `internet` | DDGS, Beautiful Soup e Trafilatura | Rede e requisições autorizadas |
| `browser` | Playwright | Binário do navegador, bibliotecas nativas e aceite de rede |
| `pdf` | PyMuPDF | Documento autorizado |

Use os comandos abaixo depois de clonar a árvore pública. Os passos de preparação Linux, configuração, atualização e desinstalação estão no [guia de instalação](INSTALLATION.md).

```sh
python3 -m venv .venv
.venv/bin/python -m pip install ".[full]"
.venv/bin/assistente setup --non-interactive
.venv/bin/assistente doctor
.venv/bin/assistente
.venv/bin/assistente --gui
.venv/bin/python main.py --mode installed
.venv/bin/python main.py --mode installed --gui
```

O setup padrão configura o adaptador Ollama em loopback e deixa a seleção do modelo vazia. A GUI e a CLI permitem consultar o catálogo e selecionar um modelo depois. O diagnóstico só consulta provedores com `--providers`, por `GET /api/tags` no Ollama. A descoberta tem limite por endpoint. Servidores de inferência, drivers, CUDA e modelos de linguagem são responsabilidade do operador. [API de modelos do Ollama](https://docs.ollama.com/api/tags)

O Matuto usa três sessões ONNX em CPU diretamente pelo extra `voice`. O pacote anterior de extração declarava TFLite no Linux, e seu runtime carece de wheel para Python 3.14. A alternativa local exigia um diretório de imports do piloto. O adaptador atual preserva as janelas Mel e de embeddings. A comparação em 4.002 blocos sintéticos do piloto deu diferença máxima **0** nos escores. O classificador, a captura, os limiares de ativação e as regras do turno foram preservados. [Requisitos do openWakeWord](https://github.com/dscripka/openWakeWord/blob/main/README.md) · [Wheels do TFLite Runtime](https://pypi.org/project/tflite-runtime/#files)

## Validação

| Ambiente | Configuração | Resultado |
| --- | --- | --- |
| Manjaro x86-64, glibc 2.44, Python 3.14.10 | `full` do PyPI e de um diretório local de wheels, instalação convencional e editável | Resolução, instalação e `pip check` aprovados também em clone Git local limpo, com wheels do PyPI e cache vazio |
| Mesmo host, Python 3.14.10 | Regressão em cópia pública com Qt offscreen, Chromium real e fixtures em loopback | 184 aprovados, 11 integrações opcionais puladas, 195 coletados |
| Mesmo host, Python 3.11.18 | `full` do PyPI, Qt offscreen, CLI, diagnóstico e regressão com Chromium | 184 aprovados, 11 integrações opcionais puladas, 195 coletados |
| Mesmo host, Python 3.11.18 e 3.14.10 | sdist mínimo em dois venvs com XDG separados | Setup, diagnóstico e CLI funcionaram com extras ausentes |
| Mesmo host, Python 3.14.10 | Wheel `full` em venv novo, fora do checkout | Templates do wheel, CLI, Qt offscreen, ONNX CPU, diagnóstico e imports aprovados |
| Debian, Ubuntu e Fedora | Procedimentos documentados e workflow em runner Ubuntu | Execução externa pendente |
| Python 3.12 e 3.13, outras arquiteturas, outras distribuições | Faixa de Python declarada a partir do 3.11 | Compatibilidade fora da matriz ainda por verificar |

O Chromium gerenciado foi baixado para um cache descartável. O Playwright selecionou no Manjaro o build de fallback para Ubuntu x86-64. Passaram navegação headless, encerramento Qt, Playwright e asyncio, além das suítes de permissões, áudio e Matuto com fixtures. Com o sandbox da sessão, o teste de encerramento do driver Playwright 1.65.3 em Python 3.11 excedeu o limite. A regressão passou fora desse confinamento, mantendo o sandbox do Chromium habilitado. As integrações com serviços públicos e geração de respostas em modelos externos ficaram opcionais. A validação do desktop visível, do áudio físico após a troca do adaptador, da GPU e de outras distribuições fica para aceitação do operador. A validação física anterior do Matuto 0.8.0 foi satisfatória segundo o operador.

O Ollama local 0.40.8 respondeu ao diagnóstico e apresentou cinco modelos. Um servidor de fixture em porta personalizada confirmou o protocolo TCP, catálogo vazio, múltiplos modelos, modelo removido, conexão recusada e timeout. A suíte Qt confirmou que as configurações abrem sem modelo e que a seleção funciona após descoberta. A atualização e a desinstalação em venv descartável preservaram os JSONs XDG.

## Empacotamento e arquivos

O wheel `assistente_ia-0.8.0-py3-none-any.whl` e o sdist `assistente_ia-0.8.0.tar.gz` incluem código e templates públicos. O sdist inclui a regressão. Treinamento, pesos, áudio, logs, configurações do operador, bancos e caches ficam fora dos pacotes. Os templates do wheel foram encontrados fora do checkout.

- Instalação e publicação. `pyproject.toml`, `MANIFEST.in`, `.gitignore`, `scripts/assistente` e o novo `scripts/export-public.py`.
- Inicialização e configuração. `main.py`, `core/runtime.py`, `core/conversation.py`, `core/tool_registry.py`, `interfaces/entrypoint.py`, `interfaces/setup.py`, `interfaces/cli.py`, `interfaces/session_cli.py`, `interfaces/gui/administration.py`, `interfaces/gui/controller.py`, `interfaces/gui/main_window.py` e `config/distribution/providers.json`.
- Diagnóstico e provedores. `interfaces/admin.py`, `interfaces/voice_cli.py`, `environment/gui.py`, `core/models.py`, `providers/http.py`, `providers/ollama.py` e `providers/openai_compatible.py`.
- Voz. `voice/wake.py` e o novo `voice/wake_features.py`.
- Validação. `.github/workflows/validate.yml`, `tests/harness_fixture.py`, `tests/smoke_gui.py`, testes de instalação, descoberta e GUI, e testes existentes com configuração sintética.
- Documentação. `README.md`, `docs/INSTALLATION.md`, `docs/CHANGELOG.md`, `docs/GUI.md`, `docs/VOICE.md` e este relatório. O registro de atividades permanece local.

## Privacidade e licenças

A inspeção percorreu cinco commits alcançáveis, 298 pares de caminho e blob e os arquivos da árvore de trabalho. As buscas por formatos conhecidos de tokens e chaves privadas não encontraram credenciais. URLs com credenciais encontradas em testes eram fixtures. Também foram procurados históricos, sessões, binários de áudio, pesos, ambientes e caches. O maior blob histórico auditado tem cerca de 36 kB. A análise por padrões pode deixar passar segredos de outros formatos. Revise os metadados de autoria antes de expor e-mails de commit.

O histórico atual inclui doze arquivos de configuração e instruções de desenvolvimento e o registro de atividades. O ignore protege novas inclusões habituais. Arquivos já rastreados continuam no histórico. A cópia de publicação exclui configurações locais, histórico e o piloto inteiro. A árvore privada conserva os ajustes do operador.

O responsável ainda precisa escolher a licença pública do Harness. Os pacotes do Harness não embutem os wheels das dependências. Revise as condições da variante Qt usada e do PyMuPDF, disponível sob AGPL ou licença comercial. Os ONNX do classificador e dos extratores exigem autorização de uso e, se distribuídos, autorização de redistribuição. Pesos do Whisper, do Ollama e artefatos do piloto seguem suas próprias origens. O perfil completo instala as bibliotecas com ou sem pesos. [Licenças do Qt](https://www.qt.io/licensing/) · [Licença PyMuPDF](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright) · [Discussão sobre os extratores](https://github.com/dscripka/openWakeWord/issues/357)

## Checklist para o responsável

- [ ] Decidir a licença do Harness e a compatibilidade de distribuição com os extras. Incluir a licença aprovada e revisar metadados.
- [ ] Preparar uma cópia nova com `python3 scripts/export-public.py /caminho/novo/assistente-ia-publico`. O destino precisa ser inexistente e externo ao checkout.
- [ ] Revisar arquivos e autoria antes de iniciar o repositório público. Manter o histórico de desenvolvimento privado.
- [ ] Conferir a versão 0.8.0 e executar o workflow de Ubuntu no GitHub.
- [ ] Garantir a ausência de ONNX, gravações, modelos, configurações locais, logs e chaves na publicação.
- [ ] Executar a aceitação manual por distribuição e decidir quais combinações anunciar.

## Aceitação manual por distribuição

1. Anote release, arquitetura, Python, glibc e tipo de sessão. Instale os requisitos nativos documentados e use diretórios XDG novos.
2. Teste instalação mínima, extras ausentes, setup, diagnóstico, CLI e encerramento. Repita com instalação completa em outro venv. Abra a GUI pelo console e por `main.py` antes de instalar um modelo de conversa.
3. Inicie Ollama conforme a documentação oficial. Consulte o catálogo vazio. Depois disponibilize um modelo autorizado, selecione-o e faça uma conversa. Teste uma porta personalizada, desligue a instância de teste e confirme que a GUI e o diagnóstico continuam acessíveis.
4. Se for usar navegador, instale Chromium em cache dedicado, confira o diagnóstico e teste navegação com o aceite de rede nativa. Teste leitura PDF separadamente. Encerre a GUI com o navegador aberto.
5. Teste áudio sem microfone e com um dispositivo físico. Use pesos autorizados para transcrever WAV e revisar voz manual. Para três ONNX autorizados, siga o [roteiro Matuto](VOICE.md#aceitação-física-no-manjaro).
6. Confirme a preservação dos JSONs após atualizar e execute o console instalado fora da árvore-fonte. Registre diferenças antes de declarar compatibilidade.
