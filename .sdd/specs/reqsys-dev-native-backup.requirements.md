# Backup verificável do PostgreSQL DEV nativo

## Critérios de aceite

- Admitir apenas origem DEV identificada, socket local do PostgreSQL 15 e perfil privado. Recusar origem divergente antes da captura. Não alterar origem, porta legada ou permissões.
- Capturar com uso somente leitura e limites de espaço, restaurar em cluster temporário sem TCP e comparar o inventário. Promover apenas arquivo cifrado com leitura de volta conferida e sem sobrescrita.
- Validar sintaxe e trilha de recusa em testes locais. O ensaio sintético em host real comprova o mecanismo, não os dados DEV. Backup real só concluído mediante captura recente da origem comprovada, readback e restauração isolada da cópia.
- Sem Docker nem custo incremental. Não promover DEV, migrar roles/ACLs nem desligar o legado através desta entrega.
