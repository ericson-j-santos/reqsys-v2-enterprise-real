# IAM-009 — Resolução de papel fail-closed — Requisitos

## Objetivo

Usuário autenticado sem autorização explícita não recebe papel automaticamente.
Autenticação (Entra ID ou certificado) prova identidade; autorização exige
binding explícito por identidade (`REQSYS_ROLE_BINDINGS`) ou App Role Entra
mapeada (`REQSYS_ENTRA_ROLE_MAP`).

## Requisitos

1. Papéis legítimos `admin`, `analista`, `auditor` e `gestor` continuam via binding ou App Role.
2. Não mapeado, papel desconhecido sem outra autorização, configuração inválida e identidade ausente resultam em `403` sem emissão de token.
3. `REQSYS_DEFAULT_ROLE` não concede papel, qualquer que seja o valor configurado.
4. Tentativa negada é auditada de forma persistente com `correlation_id` e motivo, sem e-mail cru, token ou PII desnecessária.
5. Login demo é isolado: só fora de produção e com demo habilitada concede `analista` com `role_source=demo_login`; produção continua `403`.
6. Renovação de sessão não contorna revogação: pós-`invalidate_all` retorna `401`; papel desconhecido, demo desabilitada ou autorização removida retornam `403` sem token. Token legado sem `role_source` ou com origem fora de {`configured_identity`, `entra_app_role`, `demo_login`} retorna `403` sem token; demo só renova com demo habilitada fora de produção. Refresh grava papel e `role_source` re-resolvidos.
7. Renovação demo (`role_source=demo_login`) é sempre forçada para `analista`, mesmo se o token apresentado trouxer papel privilegiado.
8. Resíduo com aceite pendente da responsável: revogação de atribuição de App Role no Entra não é capturada no refresh (usa `entra_roles` do token); só novo login ou `invalidate_all` a captura. Idade absoluta máxima da cadeia de sessão não definida — decisão de política pendente, sem prazo inventado.
9. Decisões pendentes da responsável, sem política inventada neste incremento: (a) login demo de identidade com binding explícito hoje resolve pelo binding (precedência atual) e pode receber papel privilegiado fora de produção — decidir se demo deve ser sempre `analista` também no login; (b) configuração parcialmente inválida hoje não nega tudo: JSON inválido de uma fonte é ignorado e a outra fonte válida ainda concede, e entradas com papel inválido são filtradas — decidir se qualquer configuração inválida deve negar todas as concessões; (c) token legado sem `role_source` ainda é aceito em uso direto (`get_current_user`) até expiração ou `invalidate_all`, embora o refresh seja negado — decidir se o uso direto também deve ser negado de imediato.
10. Promoção exige provisionar bindings/App Roles DEV e homologação DEV; `invalidate_all` só se ainda necessário para encerrar sessões legadas ativas. CI verde não é homologação DEV.
11. Sem merge, deploy, produção, segredo ou PII neste incremento.

## Critérios de aceite

- Testes focados de resolução de papel e caminhos críticos de autenticação verdes no CI do PR.
- Testes que aprovavam o fallback são reescritos para negação, sem remoção sem substituto.
- Documentação operacional atualizada em `docs/operacao/rbac-identity-role-resolution.md`.
