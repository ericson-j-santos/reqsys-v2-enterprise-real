# Backup verificável do PostgreSQL DEV no 954

A rotina admite apenas PostgreSQL 15 local com socket e perfil privado aprovados. O perfil contém source.socket, source.port, source.db, source.user, source.identity (system_identifier) e pgpass. Confirmar DEV fora do script; não reutilizar credencial administrativa, não registrar os parâmetros em logs. A chave GPG de custódia deve existir e permitir releitura; chave sintética nunca é elegível para dados reais.

Faz dump lógico read-only, restaura em RAM num cluster separado sem TCP, compara o inventário de objetos e confere se o arquivo criptografado pode ser decifrado e coincide com os bytes restaurados. Não preserva papéis/ACLs, não compara todas as linhas e não autoriza corte. Sem envio externo ou exclusão de backups anteriores. Teto inicial de 256 MiB; não ampliar por padrão.

Em 12/12/2026 no 954, fixture PostgreSQL 15 em Debian/WSL2: backup, restauração e releitura criptográfica passaram; a identidade errada foi recusada sem novo arquivo. Banco nativo parado; porta 5432 do Windows ligada ao runtime legado, sem origem DEV elegível comprovada. Nenhum backup real foi criado.
