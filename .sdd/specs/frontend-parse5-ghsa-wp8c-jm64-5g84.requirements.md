# Frontend — correção do parse5 (GHSA-wp8c-jm64-5g84) e gate de regressão de dependências

## Objetivo

Eliminar a vulnerabilidade HIGH vigente no frontend apontada pelo advisory GHSA-wp8c-jm64-5g84 (parse5: denial of service through incorrect low-surrogate pairing), que derruba o `npm audit --audit-level=high` do job Frontend Security e bloqueia, em cascata, os gates de prontidão da PR #3181 — e impedir que a versão vulnerável volte ao lockfile sem um teste de regressão apontando a causa.

## Defeito e causa

- Defeito: `frontend/package-lock.json` resolve parse5 em 8.0.1, dentro da faixa vulnerável do GHSA-wp8c-jm64-5g84 (`>=7.0.0 <8.1.1`).
- Causa: o parse5 entra no frontend somente via jsdom (dependência de desenvolvimento/teste), cuja faixa declarada `^8.0.1` já admite 8.1.1, mas o lockfile permanecia preso em 8.0.1. Não havia teste de regressão fixando o advisory já corrigido: o `npm audit` é uma fotografia do dia e derruba PRs sem apontar a causa.

## Correção e escopo

1. `frontend/package-lock.json`: parse5 `8.0.1 → 8.1.1` e o `entities` aninhado do parse5 `8.0.0 → 9.0.0`. `frontend/package.json` não muda por dependência — só ganha os scripts `validate:dependency-security` e `test:dependency-security`.
2. Novo gate `frontend/scripts/dependency-security-gate.mjs`: falha fechado se o lockfile voltar a resolver versão vulnerável de advisory já corrigido (lista inicial: GHSA-wp8c-jm64-5g84, parse5 `>=7.0.0 <8.1.1`), incluindo cópias aninhadas, lockfile ausente ou ilegível.
3. Testes do gate em `frontend/scripts/dependency-security-gate.test.mjs` (8 testes).
4. Esta especificação SDD (`.sdd/specs/frontend-parse5-ghsa-wp8c-jm64-5g84.spec.json` + este `requirements.md`), exigida pelo gate de prontidão do repositório (`scripts/sdd_gate.py`: mudança funcional sem especificação alterada falha com `SDD_SPEC_REQUIRED`).

## Fora de escopo

- Dependências fora da auditoria da #3181. O complemento frontend-parse5-3181 cobre axios e a cadeia de minimatch.
- Código de aplicação do frontend: nenhum arquivo de código-fonte é alterado.
- Merge, deploy ou promoção de ambiente: este incremento não realiza nenhum deles; o merge da PR #3181 aguarda CI verde e autorização nomeada.

## Testes

- `node --test scripts/dependency-security-gate.test.mjs` (a partir de `frontend/`): 8/8 — bloqueia parse5 8.0.1 e 7.3.0, aprova 8.1.1, detecta cópia aninhada vulnerável, falha fechado sem lockfile ou com lockfile ilegível.
- `node scripts/dependency-security-gate.mjs` no lockfile corrigido: `DEPENDENCY_SECURITY_OK`.
- `npm ls parse5` após `npm ci` limpo: parse5 8.1.1 via jsdom@29.1.1.
- `npm run build` do frontend: verde.
- Job Frontend Security do CI (`npm audit --audit-level=high`): prova do audit no HEAD da PR.

## Critérios de aceite

- `frontend/package-lock.json` resolve parse5 em 8.1.1 e o `entities` aninhado em 9.0.0; as demais correções de auditoria são rastreadas em frontend-parse5-3181.
- `npm audit --audit-level=high` no frontend (job Frontend Security do CI) não reporta GHSA-wp8c-jm64-5g84 no HEAD da PR #3181.
- O gate de regressão retorna `DEPENDENCY_SECURITY_OK` no lockfile corrigido e falha fechado se parse5 voltar a uma versão `>=7.0.0 <8.1.1`.
- Os 8 testes de `frontend/scripts/dependency-security-gate.test.mjs` passam.
- O build de produção do frontend executa e passa; parse5 é dependência de desenvolvimento (jsdom/vitest) e não entra no bundle de produção.
- O gate SDD (`scripts/sdd_gate.py`) retorna `SDD_OK` para o HEAD da PR #3181, sem `SDD_SPEC_REQUIRED`.
- Nenhum merge, deploy ou promoção de ambiente é realizado por este incremento. Rollback: reverter o commit da PR restaura parse5 8.0.1 e remove o gate.
