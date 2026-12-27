# Contraste do botão Atualizar — primary-deep (#1508)

## Objetivo

Corrigir a regressão de contraste do botão **Atualizar** da rota `/recomendacoes-ia` (issue #1508), registrando a cor `primary-deep` nos temas Vuetify e aplicando-a ao botão, com prova medida em navegador.

## Classificação

`gap_fix` — correção pontual de acessibilidade no frontend, com incremento de governança (este contrato SDD) para destravar os gates da PR #3184.

## Requisitos

1. Os dois temas de `frontend/src/theme/figmaPadraoOuro.js` (`figmaVuetifyTheme` e `figmaVuetifyLightTheme`) devem registrar `'primary-deep': DSC_TOKENS.primaryDeep` (#003B73) e `'on-primary-deep': '#FFFFFF'`.
2. O botão Atualizar de `frontend/src/views/RecomendacoesIAView.vue` deve usar `color="primary-deep"` e `variant="flat"`, preservando `prepend-icon="mdi-refresh"`, `:loading="loading"` e `@click="loadAll"`.
3. O contraste do botão corrigido deve ser >= 4,5:1 (WCAG AA para texto normal) nos temas dark e light.
4. Os testes do tema devem afirmar a propagação das novas chaves nos dois temas, e o spec Playwright deve medir as cores computadas reais no Chromium e calcular o contraste no próprio teste.
5. Nenhuma dependência do frontend pode ser alterada por esta mudança; a correção de segurança da PR #3181 permanece intacta.
6. Fora de escopo: a correção do bug vizinho de `PainelIntegracaoView.vue` e qualquer outra tela ou componente.

## Controles negativos

- Tema sem o registro de `primary-deep` faz o `v-btn` não resolver a cor do token: o spec do tema deve falhar.
- Contraste medido abaixo de 4,5:1 em qualquer tema reprova o spec Playwright.
- Alteração de dependência no diff reprova a revisão de escopo da PR.

## Critérios de aceite

- Vitest `frontend/src/theme/__tests__/figmaPadraoOuro.spec.js` verde (3/3 na medição registrada).
- Playwright `frontend/tests/e2e/contraste-botao-atualizar-1508.spec.js` verde (2/2 na medição registrada), com contraste de 11,211:1 nos dois temas e fundo computado `rgb(0, 59, 115)`.
- Pre-PR Readiness verde no HEAD final da PR #3184, com `sdd:contract` em `passed` e `behind_by=0`.
- PR Evidence Gate e CI Admission Controller verdes no mesmo HEAD, a partir do manifesto `ci-admission-<HEAD_SHA>` produzido pelo Pre-PR.
- Nenhum merge, deploy ou promoção de ambiente executado por este incremento.
