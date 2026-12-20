# Gateway ChatGPT → TODO Global por TodoEvent v1

## Objetivo

Permitir que o ChatGPT publique TODOs no fluxo canônico do TODO Global sem receber
segredos, sem terminal local/remoto e sem interpretar texto de TODO como comando.

A entrada governada é um comentário na issue operacional #1705 com o prefixo
`/reqsys todo-event-v1 ` seguido de um TodoEvent v1 codificado em base64url.

## Requisitos

1. O workflow deve aceitar somente comentários criados na issue #1705 pelo ator
   `ericson-j-santos`.
2. A mensagem deve começar exatamente por `/reqsys todo-event-v1 `.
3. O payload deve ser base64url contendo um objeto TodoEvent v1.
4. O produtor deve ser `chatgpt`.
5. Campos top-level e campos de `todo` fora da allowlist devem ser rejeitados.
6. Campos como `automation_action` ou `execution_request` nunca podem ser
   aceitos nem executados.
7. O payload do comentário nunca deve ser interpolado em shell.
8. O job publicador deve usar o segredo protegido do ambiente GitHub Actions
   `development` denominado `REQSYS_TODO_GLOBAL_RUNTIME_TOKEN_DEV`, validado antes
   de qualquer chamada externa. Esse job não acessa Azure Key Vault/OIDC.
   Token ausente/inválido falha fechado. A presença do segredo e o vínculo real
   com o Runtime DEV exigem comprovação independente antes de publicar.
9. Antes da publicação, o ReqSys público e o TODO Runtime público devem declarar
   o mesmo SHA de `github.sha`.
10. A publicação deve executar o controle negativo do endpoint.
11. Após aceitação, deve aguardar estado terminal com `readback_verified=true`.
12. O mesmo `event_id` deve ser reenviado e retornar o mesmo `job_id` com
    `duplicate_event=true`.
13. A evidência persistida deve conter somente identificadores e resultados
    sanitizados; nenhum segredo.
14. O fluxo é DEV e não toca produção.
15. As Actions usadas pelo novo workflow devem ser fixadas por SHA completo.
16. As dependências Python exigidas pelos self-tests do gateway devem ser instaladas explicitamente e com versão fixada; `PyYAML` é obrigatória porque o ciclo TODO importa `yaml` durante a coleta dos testes.

## Critérios de aceite

- teste positivo valida extração e publicação de um evento autorizado;
- ator ou issue divergente falham fechado;
- campos de execução não allowlisted falham fechado;
- TODO bloqueado sem `blocker` e `next_action` falha fechado;
- controle negativo, readback e replay idempotente são obrigatórios;
- no job publicador, ausência de token válido bloqueia antes de HTTP;
- Azure OIDC/Key Vault e `id-token: write` não são usados pelo job publicador;
- testes verificam tokens 43/64 caracteres URL-safe e rejeitam tokens inválidos;
- teste funcional requer segredo provisionado por autorização específica,
  vínculo ao Runtime e custo adicional R$ 0,00 comprovado na rota inteira;
- o workflow não usa `pull_request_target`, `eval` ou conteúdo do comentário
  como shell;
- os self-tests executam após instalar `pytest` e `PyYAML` explicitamente, sem depender de pacote residual da imagem do runner;
- `Pre-PR Readiness Gate` retorna `READY_FOR_PR=passed` no HEAD exato;
- E2E pós-merge publica um TodoEvent real, confirma estado terminal,
  leitura independente e replay sem segundo job.
