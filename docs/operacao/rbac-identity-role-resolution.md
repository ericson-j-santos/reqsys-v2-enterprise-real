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
negada se o demo estiver desabilitado e sempre forçada para `analista`, mesmo
se o token apresentado trouxer papel privilegiado.

## Renovação de sessão (refresh)

O refresh só renova token cujo `role_source` seja `configured_identity`,
`entra_app_role` ou `demo_login` (este último apenas com demo habilitada fora
de produção). Token legado sem `role_source` — inclusive emitido pelo antigo
papel padrão — ou com origem desconhecida recebe `403` sem token e exige novo
login, que re-resolve a autorização explícita. Para `configured_identity`/
`entra_app_role`, o refresh re-resolve papel e origem atuais e grava a origem
re-resolvida no novo token (não preserva a antiga).

Resíduo conhecido (aceite pendente): o refresh re-resolve usando as
`entra_roles` gravadas no token, sem reconsultar o Entra ID. Revogar a
atribuição de App Role no Entra, portanto, só é capturado em novo login (ou
por `invalidate_all`/epoch, que continua valendo). Não há prazo de idade
absoluta da cadeia de sessão definido; definir esse limite (ou reconsulta ao
Entra) é decisão de política pendente da responsável pelo produto — não foi
inventado prazo neste incremento. Até lá, sessões Entra podem ser renovadas
enquanto o token for válido e o mapa de App Roles não mudar.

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
- tentativa negada é auditada sem PII em claro, com `correlation_id` persistido;
- refresh de token legado sem `role_source` válido recebe `403` sem token;
- refresh grava papel e `role_source` re-resolvidos;
- endpoints administrativos permanecem protegidos no backend, independentemente do estado do frontend.

## Decisões pendentes (sem política inventada)

- **Demo com binding**: login demo de identidade com binding explícito hoje
  resolve pelo binding (precedência atual) e pode receber papel privilegiado
  fora de produção. Decidir se o login demo deve ser sempre `analista`
  também na emissão (o refresh demo já é forçado para `analista`).
- **Configuração parcialmente inválida**: JSON inválido de uma fonte
  (`REQSYS_ROLE_BINDINGS` ou `REQSYS_ENTRA_ROLE_MAP`) hoje é ignorado e a
  outra fonte válida ainda concede papel; entradas com papel inválido são
  filtradas. Decidir se qualquer configuração inválida deve negar todas as
  concessões.
- **Token legado em uso direto**: token sem `role_source` válido tem o
  refresh negado, mas ainda é aceito em uso direto até expiração ou
  `invalidate_all`/epoch. Decidir se o uso direto também deve ser negado de
  imediato.

## Condições de promoção

Antes de promover além de DEV: provisionar `REQSYS_ROLE_BINDINGS` e/ou App
Roles Entra para todas as identidades legítimas (quem dependia do papel padrão
passa a receber `403`), homologar em DEV com login real Entra/certificado e
decidir o resíduo de revogação de App Role acima. `invalidate_all` só é
necessário se ainda houver sessões legadas ativas que se queira encerrar de
imediato — o refresh legado já é negado sem ele. CI verde não equivale a
homologação DEV.
