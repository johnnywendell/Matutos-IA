# Backup, restauração e migração

`assistente backup` guarda os JSONs do Harness, os prompts e o SQLite existente em `backups/` sob o estado operacional. O comando imprime o caminho do snapshot. O conteúdo é local, privado e legível pelo proprietário. O manifesto registra formato, versão e SHA-256 de cada arquivo. Os hashes detectam alterações acidentais e precisam de uma origem confiável para autenticar o backup. O SQLite é copiado pela API de backup, inclusive quando usa WAL.

Acrescente `--include downloads`, `--include reports` ou `--include profiles` para incluir esses dados. Feche o navegador antes de copiar perfis. Eles podem conter cookies e outros dados de autenticação. Variáveis de ambiente, cache, logs e arquivos arbitrários fora da configuração reconhecida ficam fora do snapshot. `/backup` continua criando um snapshot exclusivo do SQLite ao lado do banco.

A cópia é portátil. Ela relocaliza banco, perfis, relatórios, downloads, prompts e binários de navegador nos destinos padrão do ambiente escolhido. O aceite de rede nativa e as origens de teste são revisados após a restauração. Referências a variáveis de autenticação continuam na configuração. Políticas e provedores importados são aplicados após confirmação.

## Restaurar em um ambiente novo

```sh
assistente restore /caminho/snapshot --dry-run \
  --config-dir /caminho/novo-config --data-dir /caminho/novo-data
assistente restore /caminho/snapshot \
  --config-dir /caminho/novo-config --data-dir /caminho/novo-data
```

O comando verifica manifesto, arquivos, integridade do banco e compatibilidade do esquema. Destinos existentes são conflitos mesmo quando vazios. Escolha destinos novos, valide o ambiente restaurado e use os argumentos de caminho ou a configuração XDG correspondente para iniciar. Esse fluxo permite manter instalações e bancos anteriores acessíveis durante a recuperação.

## Copiar um checkout

```sh
assistente migrate ~/assistente-ia --dry-run --include downloads --include reports
assistente migrate ~/assistente-ia --include downloads --include reports
```

O destino segue XDG e pode ser alterado por argumentos. A simulação lista origem, destinos, conflitos e bytes dos arquivos identificados. A aplicação reutiliza o fluxo de backup e restauração, com conversão das referências de armazenamento. A origem permanece disponível. Refaça as escolhas de navegador e confira os aplicativos e endpoints do novo ambiente.

O backup criado automaticamente pelo setup é uma cópia integral da configuração anterior. Ele pode ser importado para outro diretório de configuração com `setup --non-interactive --from-config /caminho/da/copia`. Use o comando `backup` para obter o snapshot com manifesto e banco.
