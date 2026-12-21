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
6. Renovação de sessão não contorna revogação: pós-`invalidate_all` retorna `401`; papel desconhecido, demo desabilitada ou autorização removida retornam `403` sem token.
7. Sem merge, deploy, produção, segredo ou PII neste incremento.

## Critérios de aceite

- Testes focados de resolução de papel e caminhos críticos de autenticação verdes no CI do PR.
- Testes que aprovavam o fallback são reescritos para negação, sem remoção sem substituto.
- Documentação operacional atualizada em `docs/operacao/rbac-identity-role-resolution.md`.
