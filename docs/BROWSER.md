# Navegador do Harness

Instale o Chromium no projeto após as dependências Python.

```sh
cd ~/assistente-ia
install -d -m 700 data
PLAYWRIGHT_BROWSERS_PATH="$PWD/data/playwright" venv/bin/python -m playwright install chromium
```

No Manjaro o instalador pode selecionar uma build de fallback. O Chromium headless dessa build iniciou no host testado. Diagnostique bibliotecas ausentes com a mensagem do Playwright e o inventário do sistema. A instalação segue as restrições do ambiente local e dispensa alterações administrativas. Para experimentar Firefox, instale o binário correspondente com `playwright install firefox` e use `browser_engine: "firefox"`. [Documentação oficial de navegadores](https://playwright.dev/python/docs/browsers)

Use `/browser start` para iniciar, `/browser show` para abrir uma janela, `/browser hide` para escolher headless, `/browser open URL` para ir a um endereço indicado por você, `/browser tabs` para listar abas e `/browser close` para encerrar. Trocar o modo reinicia o navegador e fecha as abas da instância. O Harness inicializa o navegador sob demanda e o encerra ao sair ou trocar de sessão.

A inspeção retorna texto curto e identificadores para uma amostra dos controles visíveis, com paginação por deslocamento. As referências expiram após nova inspeção, navegação ou mudança de elemento. Links públicos reconhecidos e pesquisas em controles reconhecidos usam políticas próprias. Outras interações exigem confirmação. O Harness revalida o elemento e os dados revisados antes da interação. Campos de senha, pagamento e upload ficam fora das ações do modelo. A camada de rede encaminha GET públicos com validação independente e bloqueia POST. Alguns sites dinâmicos, fluxos autenticados e aplicações que dependem de cookies ou métodos de escrita ficam indisponíveis.

O contexto padrão é descartável. Para perfis dedicados de navegação pública, habilite `persistent_profiles` na configuração e selecione `/browser profile NOME`. O diretório é privado e separado por agente. `/browser profile temporary` volta ao contexto descartável e `/browser profile delete NOME` pede confirmação. O perfil pessoal do usuário fica fora do Harness. Em modo temporário, perfis persistentes ficam indisponíveis.

`analisar_pagina_visual` captura o viewport, um elemento ou uma página inteira abaixo do limite de tamanho. A imagem vai em memória ao Ollama local. Se o modelo ativo não fornecer visão, o Harness consulta as capacidades reais da API e usa o modelo visual configurado. A inferência visual auxiliar pode descarregar o modelo principal para reduzir concorrência de VRAM. [Formato de visão do Ollama](https://docs.ollama.com/capabilities/vision)

O roteamento Playwright bloqueia service workers, WebSockets e métodos de escrita encaminhados. Ele não equivale a isolamento de rede completo. Use isolamento externo para páginas de maior risco.

As decisões de navegação pública, inspeção, captura, análise, preenchimento e envio de formulário são explicadas em [permissões](PERMISSIONS.md). As interações de risco continuam sujeitas ao mínimo obrigatório mesmo quando o operador configura `allow`.

Use `/browser state` ou `/browser current` para conferir a aba atual. `/browser elements` e `/browser inspect` mostram os controles. A ferramenta também filtra por rótulo, texto, URL e tipo de controle e informa a próxima página de elementos. `/browser back`, `/browser forward`, `/browser reload`, `/browser search TERMO` e `/browser screenshot` passam pelo registro de ferramentas e suas políticas. Feche a instância com `/browser close` para trocar entre os modos headed e headless.
