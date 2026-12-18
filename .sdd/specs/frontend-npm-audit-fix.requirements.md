# Frontend — correção das vulnerabilidades do npm audit

## Objetivo

Eliminar as vulnerabilidades critical/high pré-existentes na main apontadas por `npm audit --audit-level=high` no frontend (vite e cross-spawn critical, dompurify high, além de moderadas na cadeia de testes), que bloqueiam o job Frontend Build + Security Audit e, em cascata, Pipeline Governança, CI Router Result e Validate PR head. Sem essa correção, PRs que não tocam dependências, como o #3167, ficam bloqueados para merge.

## Classificação

`gap_fix`.

## Requisitos

1. `frontend/package.json` e `frontend/package-lock.json` atualizados sem `--force` e sem breaking change forçado: vite `^8.2.4` → `^8.4.4`, dompurify `^3.4.17` → `^3.5.1`, `@vue/test-utils` `^2.4.11` → `^2.6.0` (arrasta js-beautify 2.x e remove cross-spawn da árvore).
2. Nenhum arquivo de código-fonte alterado. Os testes de pin de versão `tests/test_frontend_security_dependencies.py` e `tests/test_dependency_security_refresh_20260930.py` são atualizados para os valores do lock novo (vite, rolldown, bindings nativos, postcss, `@oxc-project/types`, `@rolldown/pluginutils`, follow-redirects e dompurify), sem afrouxar nenhuma asserção.
3. Nenhum merge, deploy, promoção de ambiente, segredo ou escrita em branch protegida faz parte deste incremento.

## Critérios de aceite

- `npm audit --audit-level=high` no frontend passa sem vulnerabilidades critical/high.
- vite, dompurify e cross-spawn fora das faixas vulneráveis apontadas no log do CI.
- Build de produção do frontend executa e passa.
- Somente `frontend/package.json`, `frontend/package-lock.json`, esta spec e os testes de pin de versão `tests/test_frontend_security_dependencies.py` e `tests/test_dependency_security_refresh_20260930.py` são alterados, com os pins coerentes com o lock novo.
- Nenhum merge, deploy ou promoção de ambiente é realizado por este incremento.
