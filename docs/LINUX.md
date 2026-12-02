# Linux e diagnóstico

Execute `/doctor` para conferir a instalação sem enviar dados ao provedor. `/doctor details` acrescenta versões dos gerenciadores, detalhes da CPU e os estados do registro de ferramentas. O relatório usa nulos para valores que a sondagem não confirmou. Uma dependência opcional ausente afeta apenas as operações que precisam dela. A listagem de um navegador indica que o binário foi localizado e se o modo visível tem uma sessão acessível. O teste de inicialização do motor confirma bibliotecas e permissões de execução.

| Comando | Operação |
| --- | --- |
| `/system`, `/system info` | Distribuição, kernel, arquitetura e execução. O segundo inclui hostname, usuário e home apenas na CLI. |
| `/system hardware` | CPU, RAM, GPU, montagens e dispositivos de armazenamento. |
| `/system desktop`, `/system audio` | Protocolo, acesso à sessão, interfaces de áudio e contagem de dispositivos. |
| `/system packages`, `/system package NOME` | Versões e consultas somente em bases de pacotes locais. Um resultado nulo indica consulta sem confirmação. |
| `/system capabilities`, `/tools` | Estados de disponibilidade, habilitação, perfil e autorização. `/tools` lista as opções utilizáveis. |
| `/system refresh` | Invalida o cache para atualizar na próxima consulta. |
| `/apps`, `/apps defaults`, `/apps refresh` | Catálogo visível, opções resolvidas e recarga do catálogo. |
| `/config validate`, `/config reload` | Valida arquivos e preferências ou aplica a configuração. |

## Aplicativos por finalidade

Altere `applications` em `config/system.json`. Este exemplo fixa o editor, mantém o gerenciador automático, desativa calculadora e cria um alias adicional.

```json
{
  "applications": {
    "text_editor": "org.kde.kate.desktop",
    "file_manager": "auto",
    "calculator": "disabled",
    "editor_alternativo": "mousepad"
  }
}
```

Use `/apps` para obter identificadores da instalação e `/apps defaults` para conferir as escolhas. Prefira um identificador .desktop, um executável no PATH ou um caminho absoluto. A ordem é preferência explícita, associação MIME ou terminal XDG padrão, e aplicativo detectado por categoria. Na ausência de opções, o diagnóstico informa a indisponibilidade. Preferências inválidas aparecem no diagnóstico sem troca silenciosa. `xdg-open` ou `gio open` encaminham pastas e URLs para o sistema quando a associação não pôde ser iniciada diretamente. `gio launch` ativa os registros de aplicativo. A resposta de abertura informa o envio da solicitação ou a inicialização de um processo. A verificação visual de janelas fica fora desta versão.

## Fontes dos dados e limites

- O sistema usa `os-release`, `platform` e interfaces Linux. Uma sessão em container ou VM observa os recursos apresentados ao processo. O tipo físico permanece desconhecido quando as sondagens não o confirmam. O estado da sessão pode mudar entre um terminal gráfico, SSH e um sandbox.
- A CPU usa `/proc`, topologia de `/sys`, afinidade e `lscpu` quando necessário. O percentual é uma amostra de 50 ms dos processadores visíveis à afinidade. A cota hierárquica de cgroup, quando legível, é apresentada em CPUs equivalentes. A RAM usa `MemAvailable` para representar espaço recuperável, com limites de cgroup separados. Cgroups em montagens incomuns ou inacessíveis podem resultar em valores desconhecidos.
- DRM e PCI revelam dispositivos gráficos. `lspci` complementa os nomes. Métricas de GPU vêm de sysfs e, quando disponível, `nvidia-smi`. Memória compartilhada e backend computacional podem ficar desconhecidos. A aceleração do servidor é independente do hardware local. Confira o provedor em `/provider info ID` e `/model info`. Sistemas com CPU apenas podem usar um provedor que suporte CPU ou um endpoint remoto autorizado.
- A lista de armazenamento inclui montagens de rede. Estatísticas de capacidade são sondadas para tipos locais conhecidos. Montagens remotas, FUSE ou tipos desconhecidos podem ter capacidade desconhecida. `lsblk` complementa a lista quando instalado.
- KDE, GNOME, XFCE e outros desktops vêm dos metadados da sessão. Wayland e X11 são avaliados independentemente do nome do desktop. O acesso a Wayland usa o socket local e X11 usa `xdpyinfo` quando disponível. Em ambientes restritos, a sessão declarada pode permanecer sem acesso confirmado.
- A seção de áudio indica a presença de ALSA, PipeWire e compatibilidade PulseAudio conforme as sondagens disponíveis. As contagens omitem monitores de saída e evitam divulgar identificadores dos dispositivos. O diagnóstico só consulta dados de dispositivos.
- Próximos backends devem ampliar as sondagens específicas em `environment/` e preservar as interfaces e unidades existentes. Capacidades opcionais reportam desconhecido quando faltam evidências. O registro mantém a política e a execução em um único lugar.

Em ambiente headless, a CLI, o chat, as sessões, a memória, a pesquisa e a leitura HTTP continuam disponíveis conforme suas próprias dependências. Para habilitar a automação sem janela, configure `headless: true` com um binário Playwright instalado e com o aceite da rede nativa. O navegador padrão do usuário continua separado da automação. [Guia do navegador](BROWSER.md).

O launcher do checkout funciona de qualquer diretório. Ele procura o interpretador em `HARNESS_PYTHON`, no ambiente virtual ativo, em `.venv`, em ambientes locais com `pyvenv.cfg` e por fim no `python3` do PATH. O console do pacote usa o ambiente do instalador Python. Consulte o [guia de instalação](INSTALLATION.md).

## Matriz da validação 0.4.2

| Ambiente ou capacidade | Evidência |
| --- | --- |
| Manjaro Linux, x86_64, Intel Core i5-14600KF, 31,17 GiB | Validado em ambiente real por `/doctor`. |
| NVIDIA RTX 4070 SUPER | Validado em ambiente real por DRM/PCI e NVML. No sandbox, identificação parcial pelo PCI com métricas indisponíveis. |
| KDE e Wayland | Validado em sessão real. Gerenciador, pasta, arquivo, editor e terminal aceitaram pedidos com dados de teste. A janela não foi verificada visualmente. |
| Arch, Ubuntu, Debian, Fedora, openSUSE e Alpine | Validado por fixtures de `os-release`. Testes em instalações próprias pendentes. |
| GNOME, XFCE, compositor desconhecido e X11 | Validado por fixtures de sessão. Validação real pendente. |
| Cinnamon, MATE e LXQt | Compatibilidade esperada pelas interfaces XDG. Validação nessas sessões pendente. |
| ARM64, cgroups, AMD, Intel, múltiplas GPUs e CPU-only | Validados por fixtures. Validação física fora da máquina atual pendente. |
| CLI headless em Manjaro | Validado sem variáveis de exibição, incluindo chat no 9B, retomada de sessão, métricas, pesquisa e leitura pública. Memória e exposição de ferramentas também receberam cobertura de regressão. |
| Chromium gerenciado headless | Binário real com servidor de fixture, transporte, formulários e captura. |
| Canal Chrome instalado | Validado em Wayland com Chrome visível, contexto descartável e página sintética. |
| Firefox gerenciado | Direcionamento de configuração implementado. Binário compatível indisponível nesta instalação e execução não validada. |
| Ollama local 9B e 14B | Para cada perfil, integração real de chat e ferramenta, retomada de sessão e métricas com dados sintéticos. |
| Pesquisa, HTTP, PDF e visão | Integração real com DDGS, Wikimedia, GitHub, HTTP público, PDF de teste, Chromium e visão local. O DDGS retornou vazio em uma execução e passou na repetição. |
| Windows e macOS | Não suportados. |

A mediana de nove execuções em subprocessos em modo temporário, incluindo entrada e saída da CLI, passou de 60,09 ms para 62,30 ms nesta máquina. Com cache aquecido, a construção dos schemas levou 0,094 ms, a leitura de RAM 0,277 ms e a medição de CPU 52,36 ms. São medidas locais sem inferência.

## Próxima etapa

Execute `assistente doctor --details` no ambiente que deseja validar. Para a matriz de portabilidade, repita em uma instalação Debian ou Ubuntu headless, em desktop X11 e em ARM64 conforme disponibilidade.


## Medições de hardware

Em `obter_informacoes_sistema`, `section` é obrigatório. Use `gpu` para identificação, atividade gráfica e VRAM, `ram` para memória do sistema, `info` para distribuição, kernel e arquitetura, ou `cpu`, `armazenamento`, `desktop`, `pacotes` e `audio`. `/system hardware` apresenta o diagnóstico local completo.

Em RAM, `usado_visivel` continua sendo `MemTotal - MemAvailable` em bytes de `/proc/meminfo`. Os valores em GiB e o percentual são produzidos pelo serviço. A referência de armazenamento é bytes. As conversões usam 1 MiB = 1.048.576 bytes, 1 GiB = 1.073.741.824 bytes, 1 MB = 1.000.000 bytes e 1 GB = 1.000.000.000 bytes. Capacidades normalizadas são arredondadas a duas casas decimais, percentual de RAM a uma e ocupação de VRAM a duas, com `round` do Python.

Em GPU, `metricas.utilizacao_gpu_percentual` mede o processador gráfico e `metricas.atividade_controlador_memoria_percentual` mede a atividade do controlador. `vram.ocupacao_percentual` usa bytes utilizados divididos pelo total da mesma coleta. Total, usado e livre vêm dos contadores disponíveis, e a reserva do driver pode fazer a soma do usado e livre ficar abaixo do total. A memória compartilhada tem campo separado. `null` denota uma métrica indisponível. Em AMD e Intel o suporte depende dos contadores expostos pelo sistema. O resultado inclui a origem e o instante UTC da coleta. São sondagens sob demanda. Dados estáticos como identificação de CPU podem vir do cache do ambiente.

Valores estruturados permitem apresentação precisa. Modelos ainda podem trocar GB por GiB, confundir a métrica pedida ou inventar conversões em respostas de texto livre.
