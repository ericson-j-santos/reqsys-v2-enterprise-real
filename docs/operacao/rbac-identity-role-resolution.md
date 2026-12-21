# Resolução governada de papel

## Objetivo

Separar autenticação de autorização. O Microsoft Entra ID ou certificado prova a identidade; o ReqSys resolve o papel por fonte governada e nunca eleva privilégio por heurística de prefixo de e-mail.

## Precedência

1. `REQSYS_ROLE_BINDINGS`: JSON com identidade exata -> papel ReqSys.
2. App Roles do Entra ID, mapeadas por `REQSYS_ENTRA_ROLE_MAP`.

Não existe papel padrão (IAM-009): identidade autenticada sem uma dessas
autorizações explícitas, com papel desconhecido, com configuração inválida ou
sem identidade recebe `403`, sem emissão de token, e a tentativa é auditada
(`LOGIN_NEGADO_SEM_AUTORIZACAO`, identidade mascarada). `REQSYS_DEFAULT_ROLE`
não concede acesso. O login demo é a única exceção isolada: só quando
habilitado fora de produção ele concede `analista` com `role_source=demo_login`;
Azure e certificado nunca usam esse caminho, e a renovação de sessão demo é
negada se o demo estiver desabilitado.

Papéis aceitos: `admin`, `analista`, `auditor`, `gestor`.

## Configuração DEV

Não registre identidades reais em issue, PR, log ou artifact público. Configure `REQSYS_ROLE_BINDINGS` no ambiente/cofre. Exemplo sanitizado:

```json
{
  "administrador@example.invalid": "admin",
  "operador@example.invalid": "gestor"
}
```

A configuração deve ser injetada no runtime, não commitada com identidades reais.

## Entra ID

O mapa padrão reconhece App Roles:

- `ReqSys.Admin` -> `admin`
- `ReqSys.Analyst` -> `analista`
- `ReqSys.Auditor` -> `auditor`
- `ReqSys.Manager` -> `gestor`

O mapa pode ser substituído por `REQSYS_ENTRA_ROLE_MAP`, em JSON, sem alteração de código.

## Evidência segura

A resposta autenticada informa `role_source`, com um dos valores:

- `configured_identity`
- `entra_app_role`
- `demo_login` (somente login demo fora de produção)

Nenhum valor de `REQSYS_ROLE_BINDINGS`, token ou claim sensível deve ser emitido em log. Logs podem registrar apenas identidade mascarada, papel e `role_source`.

## Critério de aceite

- identidade explicitamente configurada recebe o papel configurado;
- App Role Entra reconhecida resolve o papel correspondente;
- identidade sem mapeamento recebe `403` sem token (não recebe papel algum);
- JSON inválido ou papel desconhecido sem outra autorização recebe `403` sem token;
- `REQSYS_DEFAULT_ROLE` (qualquer valor) não concede acesso;
- tentativa negada é auditada sem PII em claro;
- endpoints administrativos permanecem protegidos no backend, independentemente do estado do frontend.
