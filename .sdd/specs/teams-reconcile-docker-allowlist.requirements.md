# Teams — alinhar allowlist de endpoint Docker do reconcile ao preflight

## Objetivo

Destravar o PC24x7 Teams Service Token Bootstrap, que falha todo dia útil desde novembro de 2026 no step de reconciliação com `docker_remote_context_blocked`, mesmo com runner online, login Azure OIDC funcionando e variáveis presentes (log de 18/12/2026). A causa é inconsistência interna: `scripts/reconcile_pc24x7_teams_dev_runtime.py` aceita somente `npipe:////./pipe/docker_engine`, enquanto o preflight do runner (`scripts/validate_reqsys_dev_runner.py`) e o runbook `docs/runbooks/pc24x7-dev-reconcile-diagnostics.md` aceitam também os pipes locais do Docker Desktop, que é o contexto vigente na PC24x7.

## Classificação

`gap_fix`.

## Requisitos

1. `_require_local_docker` aceita exatamente a allowlist local do preflight/runbook: `npipe:////./pipe/docker_engine`, `npipe:////./pipe/dockerDesktopLinuxEngine` e `npipe:////./pipe/dockerDesktopWindowsEngine` (comparação sem caixa, como já ocorria).
2. Nenhum afrouxamento além disso: endpoint remoto (`tcp://`, `ssh://`) e qualquer outro pipe continuam bloqueados com `docker_remote_context_blocked`; overrides `DOCKER_HOST`/`DOCKER_CONTEXT` continuam bloqueados antes de qualquer comando.
3. Testes em `tests/test_reconcile_pc24x7_teams_dev_runtime.py` cobrem pipe do Docker Desktop aceito, `docker_engine` aceito e endpoint fora da allowlist bloqueado.
4. Nenhum merge, deploy, rerun de workflow, segredo ou escrita em branch protegida faz parte deste incremento.

## Critérios de aceite

- Contexto Docker apontando para o pipe local do Docker Desktop não bloqueia mais a reconciliação.
- Endpoint remoto ou pipe fora da allowlist continua bloqueado.
- Somente `scripts/reconcile_pc24x7_teams_dev_runtime.py`, `tests/test_reconcile_pc24x7_teams_dev_runtime.py` e esta spec são alterados.
- Nenhum merge, deploy ou rerun é realizado por este incremento. O próximo gargalo esperado, fora deste escopo, é o signed locator do Teams Recipient Policy Readiness.
