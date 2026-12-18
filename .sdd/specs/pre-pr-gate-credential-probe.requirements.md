# Pre-PR Gate — exclusão das branches credential-probe

## Objetivo

Parar as falhas esperadas por desenho e o ruído de notificação gerados quando branches `credential-probe/workflow-write-*` recebem pushes em cadência quase horária para testar escrita de workflow/credencial. Essas branches não são branches prontas para PR, e o `Pre-PR Readiness Gate` bloqueava cada push delas.

## Classificação

`gap_fix`.

## Requisitos

1. O gatilho `push` de `.github/workflows/pre-pr-readiness.yml` deve ignorar `main` e `credential-probe/**` em `branches-ignore`.
2. Push em qualquer outra branch continua disparando o gate normalmente.
3. Os gatilhos `pull_request` para `main` e `workflow_dispatch` permanecem inalterados.
4. Nenhum merge, deploy, promoção de ambiente, segredo ou escrita em branch protegida faz parte deste incremento.

## Critérios de aceite

- Push em branch `credential-probe/**` não dispara o Pre-PR Readiness Gate.
- Push em qualquer outra branch exceto `main` continua disparando o Pre-PR Readiness Gate.
- Os gatilhos `pull_request` para `main` e `workflow_dispatch` permanecem inalterados.
- `tests/test_pre_pr_readiness.py` passa.
- Nenhum merge, deploy ou promoção de ambiente é realizado por este incremento.
