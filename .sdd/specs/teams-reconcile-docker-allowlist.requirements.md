# Teams — alinhar allowlist de endpoint Docker do reconcile e do recreate ao preflight

## Objetivo

Destravar o PC24x7 Teams Service Token Bootstrap sem afrouxar a trava contra endpoint remoto. O reconcile já aceita os pipes locais do Docker Desktop, mas o Bootstrap da main `bed8e07` (run `50865739514`, 21/12/2026) ainda falhou com `docker_remote_context_blocked` depois de descobrir exatamente um candidato em execução (`candidate_count=1`, `running=1`, `stopped=0`) e sincronizar o runtime (`mutation_performed=true`, `attempted_unknown`, `validation_failed_after_mutation=true`, produção intacta). A causa é a segunda validação, em `scripts/recreate_cofre_dev_pc24x7.py::validate_local_docker`, que continuava aceitando somente `npipe:////./pipe/docker_engine`, enquanto reconcile e preflight do runner aceitam também os pipes locais do Docker Desktop vigentes na PC24x7. É contexto local legítimo bloqueado por regra inconsistente, não risco remoto comprovado.

## Classificação

`gap_fix`.

## Requisitos

1. `_require_local_docker` (reconcile) e `validate_local_docker` (recreate) aceitam exatamente a mesma allowlist local do preflight: `npipe:////./pipe/docker_engine`, `npipe:////./pipe/dockerDesktopLinuxEngine` e `npipe:////./pipe/dockerDesktopWindowsEngine` (comparação sem caixa).
2. Nenhum afrouxamento além disso: endpoint remoto (`tcp://`, `ssh://`), qualquer outro pipe e qualquer outro esquema continuam bloqueados com `docker_remote_context_blocked`; overrides `DOCKER_HOST`/`DOCKER_CONTEXT` continuam bloqueados antes de qualquer comando Docker.
3. A evidência sanitizada nomeia a subcausa por classe (`remote_tcp`, `remote_ssh`, `local_npipe_not_allowlisted`, `other_endpoint_scheme`) e a validação que bloqueou, sem expor endpoint bruto, host, caminho ou stderr. A evidência do recreate só atravessa para o reconcile por allowlist de chaves/classes e tipos.
4. Testes cobrem os três pipes locais aceitos nas duas validações, remoto/outro pipe/outro esquema bloqueados com subcausa sanitizada e rejeição de evidência filha fora da allowlist ou malformada.
5. Nenhum merge, deploy, rerun de workflow, segredo ou escrita em branch protegida faz parte deste incremento.

## Critérios de aceite

- Contexto Docker apontando para qualquer pipe local da allowlist não bloqueia reconcile nem recreate.
- Endpoint remoto, outro pipe ou outro esquema continua bloqueado antes de mutação do recreate, com subcausa sanitizada.
- Somente reconcile, recreate, seus testes e esta spec são alterados.
- Nenhum merge, deploy ou rerun é realizado por este incremento; prova física depende de autorização e execução posteriores no host.
