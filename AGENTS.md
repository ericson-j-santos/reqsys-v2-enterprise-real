# AGENTS.md

Guia operacional canônico para agentes, automações e assistentes que atuam neste repositório. Mantenha este arquivo objetivo, rastreável e alinhado ao estado real do código.

## Princípios de trabalho

- Priorizar mudanças pequenas, revisáveis e com escopo explícito.
- Não executar ações destrutivas sem evidência, justificativa e possibilidade de rollback.
- Não commitar segredos, `.env`, bancos locais, artefatos de build, logs sensíveis ou arquivos temporários.
- Preferir documentação em português do Brasil quando o conteúdo for operacional ou de produto.
- Validar comandos antes de documentá-los. Quando houver dúvida, registrar como pendência em vez de assumir.

## Método de correção integrado

Antes de trabalho técnico, seguir `docs/METODO_CORRECAO_INTEGRADO.md`: especificação INC-01 completa, reconciliação INC-02 sem duplicidade, menor incremento seguro na frente existente, telemetria por fase, Builder ≠ Validator, gates fail-closed, autorização nomeada e prova no destino. CI verde não é aceite operacional.

## Estrutura principal

| Caminho | Responsabilidade |
| --- | --- |
| `backend/` | API principal FastAPI, domínio, serviços, integrações e testes Python. |
| `frontend/` | Frontend principal Vue/Vite/Vuetify. |
| `backend-dotnet/` | Serviço .NET complementar, quando aplicável. |
| `frontend-angular/` | Frente Angular complementar ou experimental. |
| `frontend-vuetify/` | Variante Vuetify usada em validações específicas. |
| `e2e/` e `frontend/tests/e2e/` | Testes Playwright e validações responsivas. |
| `.github/workflows/` | CI, quality gates e validações agendadas/manuais. |
| `docs/` | Decisões, runbooks, evidências e documentação operacional. |
| `scripts/` | Automação local, publicação, validação e tarefas auxiliares. Subdiretório `scripts/governance/` para gates de governança corporativa. Equivalentes Windows PowerShell em `scripts/*.ps1`. |
| `artifacts/` | Saída de artifacts CI/evidência (JSON, dashboards, snapshots). |
| `audit/` | Relatórios de auditoria e evidence consolidada. |
| `infra/` | Configuração de infraestrutura: nginx, codex-local (Ollama/Qdrant), ambientes Fly.io. Manifesto canônico de ambientes em `infra/fly-environments.json`. Subdiretórios por ambiente (`dev/`, `hml/`, `prod/`) e reverse-proxy. |
| `contracts/openapi/` | Contratos OpenAPI (lintado por workflows Spectral/Newman). |
| `schemas/` | Schemas JSON de governança e product-intelligence. |
| `tools/` | Ferramentas standalone: codex-local-online, product_intelligence, schema_governance. |
| `tests/` | Testes de integração/governança para scripts e workflows (não confundir com `backend/tests/`). |
| `docs-site/` | Site MkDocs publicado em GitHub Pages. |
| `runtime/` | Runtime executável de jobs assíncronos (fila Redis Streams, worker httpx). Endpoints `/api/jobs`, `/api/runtime/health`. |
| `services/` | Serviços independentes reutilizáveis. `services/environment-observability-api/` expõe health checks e identificação de ambiente via HTTP. |
| `gitlab/` | Espelho GitLab: CI, docs, scripts e tests sincronizados via `scripts/trigger_gitlab_pipeline.py`. |
| `ia-ml-lab/` | Laboratório experimental de IA/ML (docs e CHANGELOG). |
| `specs/` | Schemas JSON de especificação de runtime (ex.: `agile-runtime.schema.json`). |
| `examples/` | Saídas de agentes e exemplos de runtime, product-intelligence e schema-governance. |
| `diagram_generator_portable/` | Pacote Python standalone do gerador de diagramas (sem dependência de backend). |
| `ops-dashboard/` | Dados e artefatos do dashboard operacional e notificações Teams. |
| `config/` | Arquivos de configuração auxiliares. |
| `governance/` | Políticas e artifacts de governança: `governance/bacen/` (controles BACEN, matriz, lifecycle, policies YAML), `governance/backup/` (assets de backup), `governance/idioma/` (terminologia), `governance/merge/` (workflows obrigatórios por SHA), `governance/notifications/` (políticas de recipientes Teams). |
| `data/` | Histórico operacional: snapshots de CI, histórico operacional e estatísticas. |
| `evidence/` | Evidência consolidada por domínio (ex.: `evidence/ux/`). |
| `reports/` | Relatórios de runtime analytics e governance operacional. |

## Comandos essenciais

### Backend FastAPI

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m pytest tests/ -v --tb=short
python -m pytest tests/ -v --tb=short --cov=app --cov-report=term-missing --cov-fail-under=60
```

Em Windows PowerShell, ative o ambiente virtual com:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
```

### Qualidade e segurança backend

```bash
cd backend
ruff check app/ --select E,F,W,I --ignore E501
pip-audit -r requirements.txt
bandit -r app/ -ll -x app/tests
```

### Frontend principal

```bash
cd frontend
npm ci
npm audit --audit-level=high
npm run build
npx playwright install --with-deps chromium
npx playwright test tests/e2e/responsividade.spec.js
```

Testes unitários (Vitest):

```bash
cd frontend
npm run test:unit          # vitest run
npm run test:coverage      # vitest run --coverage
```

E2E estável:

```bash
cd frontend
npm run test:e2e:stable    # node scripts/run-e2e-safe.js --reporter=line
```

Design system e Figma tokens:

```bash
cd frontend
npm run validate:design-tokens              # validate-design-tokens.mjs
npm run export:figma-tokens                 # export-figma-tokens.mjs
npm run check:figma-token-drift             # export + git diff --exit-code -- artifacts/figma-tokens
npm run quality:design-system               # tokens + drift + build (gate completo)
```

### Backend .NET/C#

```bash
cd backend-dotnet
dotnet restore ReqSys.DotNet.sln
dotnet test ReqSys.DotNet.sln
dotnet run --project src/ReqSys.Api/ReqSys.Api.csproj
```

Docker dedicado .NET (`docker-compose.dotnet.yml`, API na `:8080`):

```bash
docker compose -f docker-compose.dotnet.yml up --build
```

### Docker e publicação local

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build -d
docker compose -f docker-compose.yml -f docker-compose.test.yml up --build -d
docker compose -f docker-compose.yml -f docker-compose.prod.yml up --build -d
```

Quando existir script dedicado, preferir o wrapper versionado:

```bash
bash scripts/publicar_ambiente.sh dev
bash scripts/publicar_ambiente.sh hml
bash scripts/publicar_ambiente.sh prod
```

### Dev local sem Docker

```bash
bash scripts/dev-local.sh
# Variáveis opcionais: BACKEND_PORT, FRONTEND_PORT, DEV_DB_PATH, REQSYS_SKIP_BACKEND_INSTALL
```

Stack completa com nginx:

```bash
bash scripts/executar-local.sh
# Variáveis opcionais: GATEWAY_PORT, BACKEND_PORT, FRONTEND_PORT, KB_PORT, KB_DIR
```

### Segurança — testes de gate

```bash
bash scripts/run_security_gate_tests.sh
# Executa: test_security_production_gates_individual.py, test_security_cors_individual.py, test_security_auth_jwt_individual.py
```

### Validação de qualidade

```bash
bash scripts/validar_qualidade.sh
# Executa: pytest backend, build frontend-vuetify + frontend-angular, E2E/acessibilidade
```

### Health check de URLs por ambiente

```bash
bash scripts/testar_urls_ambiente.sh dev
bash scripts/testar_urls_ambiente.sh hml
bash scripts/testar_urls_ambiente.sh prod
```

### Cofre operacional (vault)

```bash
python scripts/vault_setup.py init              # cria master key
python scripts/vault_setup.py set KEY VALUE     # grava segredo
python scripts/vault_setup.py get KEY           # lê segredo
python scripts/vault_setup.py status            # estado do vault
python scripts/vault_setup.py import-env        # importa .env para o vault
python scripts/vault_setup.py gen-token         # gera VAULT_API_TOKEN
```

### Cofre standalone portátil (sem dependência do backend)

Cofre local AES-256-GCM + keyring do SO, isolado por máquina (PR #1213). Não depende de FastAPI, banco de dados ou rede.

```bash
python scripts/gerar_cofre_standalone.py                        # recria cofre_vault_standalone.py no diretório atual (autocontido)
pip install keyring cryptography
python scripts/cofre_vault_standalone.py init                   # cria master key no keyring do SO
python scripts/cofre_vault_standalone.py set JWT_SECRET "valor" # grava segredo
python scripts/cofre_vault_standalone.py get JWT_SECRET         # lê segredo
python scripts/cofre_vault_standalone.py list                   # lista chaves (sem valores)
python scripts/cofre_vault_standalone.py status                 # estado do cofre
python scripts/cofre_vault_standalone.py dashboard [saida.html] # gera dashboard HTML
python scripts/cofre_vault_standalone.py import-env [caminho/.env]  # importa .env para o cofre
python scripts/cofre_vault_standalone.py gen-token              # gera token de API
python scripts/test_cofre_vault_standalone.py                   # testes do cofre standalone
```

### OpenAPI / contratos

```bash
python scripts/validate_openapi_contract.py --contract docs-site/assets/openapi/reqsys-runtime-openapi-*.json
python scripts/openapi_semantic_diff.py          # diff OpenAPI vs rotas FastAPI (report-only)
python scripts/generate_postman_from_openapi.py # gera coleção Postman v2.1
```

### Validação de acessos públicos

```bash
npm run validate:access                         # validar-acessos-publicos.mjs
npm run validate:pipeline                       # validar-pipeline-governanca.mjs
npm run validate:dashboard-regression           # validate-dashboard-regression.mjs
```

### Auditoria de produção

```bash
python scripts/prod_readiness_audit.py
# Verifica endpoints Fly.io, segredos obrigatórios, gates. Output: artifacts/prod-readiness-audit.json
```

### Guardrails corporativos de CI

```bash
python scripts/ci_enterprise_guardrails.py
# Validações determinísticas rápidas (configs inseguras, não-determinismo)
```

### Gates de merge e PR

```bash
python scripts/merge_readiness_gate.py                 # branch atrasada, conflito, PR grande, excesso de workflows, domínios misturados
python scripts/conflict_prediction_gate.py             # risco de conflito por paths alterados (determinístico, sem IA)
python scripts/runtime_merge_queue_gate.py --lane runtime-governance --ci green --runtime-smoke green --incidents none-critical --contracts green --json
python scripts/pr_quality_review.py                    # revisão automatizada de PR: risco, escopo, arquivos sensíveis
```

### Validação de ambientes Fly.io

```bash
python scripts/validate_fly_runtime_config.py          # valida config versionada do Fly (read-only, sem deploy)
python scripts/validate_fly_enterprise_sync.py         # valida matriz canônica de ambientes Fly.io
python scripts/validate_dev_environment_readiness.py  # valida ambiente dev (evidence artifact, não exige endpoints verdes)
python scripts/validate_environment_promotion_readiness.py  # valida contrato de promoção DEV→STG→PROD
python scripts/environment_drift_analyzer.py           # drift cross-ambiente (report-only)
python scripts/executive_readiness_gate.py             # decisão única de promoção de ambiente (report-only)
```

### Validação de autenticação

```bash
python scripts/validar_login_azure_operacional.py --api-url https://reqsys-api-dev.fly.dev
python scripts/validar_login_multi_ambiente.py         # valida login Azure AD + demo em todos ambientes Fly
python scripts/validar_frontend_auth_redirect.py --dist-dir frontend/dist  # valida redirect URI no bundle
python scripts/configurar_fly_auth_azure.py            # configura secrets Azure AD no Fly.io (nunca imprime valores)
```

### Validação de segurança e runtime

```bash
python scripts/validate_security_baseline.py           # secret scanning, CORS, TLS, PII em logs (read-only, CI)
python scripts/check_encoding.py                       # detecta mojibake em Python source files
python scripts/validate_public_runtime.py              # smoke público e readiness (read-only)
python scripts/runtime_production_smoke_governed.py    # smoke governado de endpoints públicos essenciais
python scripts/runtime_public_validator.py             # validador público do runtime
```

### Padrão Ouro e maturidade

```bash
python scripts/trilhas_padrao_ouro.py                  # consolidador Trilhas A–E do Padrão Ouro
python scripts/padrao_ouro_scorecard.py                # scorecard executivo de maturidade
python scripts/delivery_maturity_snapshot.py           # snapshot de maturidade de entrega
python scripts/operational_cycle_complete_gate.py      # gate determinístico para ciclo Trilha D
```

### Pós-merge e operacional

```bash
python scripts/post_merge_main_runtime_validator.py    # valida evidência runtime pós-merge (offline, lê artifacts locais)
python scripts/actions_auto_operator.py                # rerun automático de workflows allowlisted com falha transitória
python scripts/workflow_command_center.py              # monitora e dispatcha workflows governados
python scripts/coordenador_status_consolidator.py      # consolida status do coordenador em artifact
```

### Seleção de testes e scaffolding

```bash
python scripts/select_backend_tests.py                 # seleciona testes backend afetados pelo diff (fallback para suite completa)
python scripts/scaffold_cdi_feature.py [--dry-run] [--force]  # scaffold autocontido da feature Financeiro/CDI
python scripts/replicate_requisitos_anonimizado.py --dry-run  # replica requisitos com anonimização LGPD (dry-run por padrão)
```

### Migração e operação de banco de dados

Runbook completo de migração SQLite→Postgres no Fly.io: `docs/runbooks/migracao-postgres-fly.md`.

```bash
python scripts/backup_database.py                        # backup SQLite (BACKUP_DIR, BACKUP_RETENTION_DAYS=14); apaga antigos após retenção
python scripts/backup_database.py --dry-run              # mostra o plano sem escrever nem apagar
python scripts/migrate_sqlite_to_postgres.py --sqlite-url sqlite:///./reqsys.db --postgres-url "$DATABASE_URL" --dry-run  # conta linhas por tabela (não escreve)
python scripts/cutover_fly_postgres.py --app reqsys-api-dev --fly-config infra/dev/fly.toml --postgres-url "$DATABASE_URL" --dry-run  # cutover Fly SQLite→Postgres (exige --yes fora de dry-run)
python scripts/purge_auditoria_eventos.py                # purge de auditoria por retenção (AUDITORIA_RETENTION_DAYS=180)
```

### Backup free-tier (Restic + Cloudflare R2)

Backup governado de SQLite em Fly Machines via Restic + R2 (controle BACEN-04). Runbook: `docs/operations/backup-free-tier-runbook.md`. Assets: `governance/backup/reqsys-backup-assets.json`.

```bash
python scripts/evaluate_backup_provider_readiness.py    # valida prontidão de provedores R2/Restic (read-only, sem expor valores)
python scripts/evaluate_backup_rollout_readiness.py --source-run-id <id> --source-artifact-digest <sha256>  # decide rollout DEV→STG por evidência
python scripts/bootstrap_reqsys_r2_backup.py            # bootstrap seguro: grava secrets R2 via gh, dispara backup DEV e captura runs
```

### Cobertura por domínio (ratchet)

Política em `config/domain-coverage-policy.json`. O ratchet só eleva o baseline, nunca reduz.

```bash
python scripts/evaluate_domain_coverage.py --json        # avalia cobertura por domínio vs política
python scripts/propose_domain_coverage_baseline.py --report artifacts/domain-coverage/coverage-by-domain.json  # propõe novo baseline
python scripts/ratchet_domain_coverage_baseline.py --report artifacts/domain-coverage/coverage-by-domain.json  # ratchet (default --minimum-gain 0.5)
```

### Recuperação e diagnóstico de CI

```bash
python scripts/auto_rerun_governed.py                    # audit-only: lista reruns elegíveis (falha transitória)
python scripts/auto_rerun_governed.py --execute          # executa reruns elegíveis
python scripts/pr_auto_recovery.py                       # diagnósticos de recuperação de PR (report-only)
python scripts/workflow_auto_remediation.py              # rerun de jobs falhos (dry-run por padrão; --execute aplica, --max-reruns 3)
python scripts/github_actions_deep_diagnostic.py --repo owner/repo [--run-id N] [--job-id J]  # dossiê profundo de run/job
python scripts/repository_health_watchdog.py --repo owner/repo  # watchdog: frescor de artifact + CI (--fail-on-critical)
python scripts/operational_governance_orchestrator.py    # relatório report-only de governança operacional
```

### Validação de release e qualidade de testes

```bash
python scripts/release_validation_layer.py               # consolida evidência de release (audit/release-validation/)
python scripts/validate_test_quality_gate.py --json      # maturidade mínima da estratégia de testes (config/test-quality-gate.json)
python scripts/camada_testes_padrao_ouro.py              # camada de testes do Padrão Ouro
```

### Notificações e integrações externas

```bash
python scripts/notificar_teams.py --texto "mensagem" --titulo "ReqSys"  # envia via Teams Messaging Gateway (TEAMS_GATEWAY_BASE_URL, TEAMS_GATEWAY_DESTINO_ID)
python scripts/notificar_teams.py --texto "..." --dry-run              # simula envio sem chamar o gateway
python scripts/trigger_gitlab_pipeline.py --ref main     # dispara pipeline no GitLab espelho (GITLAB_TOKEN; default: ericson-j-santos/reqsys-v2-enterprise-real)
```

### Arquitetura viva — diagramas e BPMN

Gerador Mermaid standalone (sem dependência de backend):

```bash
python scripts/diagram_generator.py --path backend/app --type all   # gera flowchart/class/hexagonal em .diagrams/
python scripts/diagram_generator.py --show-versions                 # manifest de versões
```

Servidor automático de diagramas/BPMN no backend (prefixo `/v1/diagramas`, ver `docs/AUTOMATIC_DIAGRAM_BPMN_SERVER.md`): geração de Mermaid + BPMN 2.0 XML com hash SHA-256, histórico/comparação de versões e governança de promoção (`POST .../versoes/{revision}/promover`, `GET .../ativo`, `GET .../auditoria-promocoes`).

### Redmine Sync Queue

Worker de sincronização da fila `cr85a_redminequeue` (Dataverse → Redmine), fecha o loop do fluxo PA-001. Arquitetura: `docs/architecture/redmine-sync-queue.md`. API backend: prefixo `/v1/redmine-sync`.

```bash
python scripts/configurar_redmine_sync_queue.py status     # mostra o que está configurado (nunca imprime segredo em texto puro)
python scripts/configurar_redmine_sync_queue.py capturar   # perguntando interativamente, grava em .env o que faltar
python scripts/configurar_redmine_sync_queue.py verificar  # testa ao vivo: token Azure AD/Dataverse, schema cr85a_*, Redmine
python scripts/configurar_redmine_sync_queue.py tudo       # capturar + verificar em sequência
```

### Rollback governado de observabilidade (Fly.io)

```bash
bash scripts/rollback_environment_observability_api.sh staging reqsys-api-stg infra/hml/fly.toml ghcr.io/...@sha256:<digest> https://reqsys-app-stg.fly.dev
# Rollback permitido somente staging/production; exige digest imutável e FLY_API_TOKEN.
```

### Runtime de jobs assíncronos (`runtime/`)

Serviço FastAPI independente para fila durável (Redis Streams) e worker httpx desacoplado.

```bash
cd runtime
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload                              # worker desativado por padrão (previsibilidade DEV)
ENABLE_ASYNC_WORKER=true uvicorn app.main:app --reload     # ativa worker local
pytest -q                                                  # testes do runtime
```

### Environment Observability API (`services/environment-observability-api/`)

Serviço reutilizável de health checks e identificação de ambiente (HTTP, sem acoplamento ao domínio).

```bash
cd services/environment-observability-api
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
pytest -q
```

### Governança de promoção DEV→STG→PROD

Gates determinísticos (report-only, exceto onde indicado) para promoção governada de ambientes:

```bash
python scripts/evaluate_environment_promotion_gate.py --environment stg --readiness <readiness.json> --flow <flow.json> --output <out.json>  # gate de prontidão por ambiente (exit 1 se bloqueante)
python scripts/update_environment_promotion_history.py --decision <decision.json> --history <history.json> --output <out.json>  # persiste histórico/maturidade do gate
python scripts/validate_stg_policy_approval.py --approval <approval.json> --expected-sha <sha> --expected-pr-number <pr> --output <out.json>  # valida artifact de aprovação STG (exit 0/1)
python scripts/build_stg_enforcement_approval.py           # constrói artifact de enforcement/approval STG
```

### Estado Único ReqSys e avaliação de incremento

```bash
python scripts/validate_reqsys_single_state_consumers.py   # valida consumidores do Estado Único (offline, report-only)
python scripts/evaluate_reqsys_next_increment.py --prs <prs.json> --merged-prs <merged.json> --runs <runs.json> --readiness <readiness.json> --history <history.json> --runtime <runtime.json> --output-json <out.json> --output-md <out.md>  # avalia próximo incremento seguro (report-only)
python scripts/validate_workflow_regression_contracts.py   # contratos mínimos contra regressão em workflows críticos
python scripts/validate_prompt_catalog.py                  # valida catálogo de prompts (docs/prompts/catalog.json)
```

## CI obrigatório

Antes de merge em `main`, validar o workflow `CI — ReqSys v2 Enterprise` com os jobs:

| Job | Gate esperado |
| --- | --- |
| `CI Router (paths + Pareto)` | detecta escopo e ativa suites relevantes |
| `Backend Lint & Security (ruff + pip-audit + bandit)` | `success` |
| `Backend Tests + Coverage (pytest)` | `success` com cobertura mínima configurada |
| `Frontend Build + Security Audit (Vite + npm audit)` | `success` |
| `Frontend Responsive E2E (Playwright)` | `success` |
| `Pipeline Governança + Evidence Snapshot` | `success` |

Não considerar um PR pronto para merge quando o E2E responsivo estiver ausente, em execução ou falho, salvo decisão técnica formal e documentada.

### Workflows CI complementares

| Workflow | Trigger | Propósito |
| --- | --- | --- |
| `CI Enterprise Fast` | PR/push | Guardrails determinísticos (`ci_enterprise_guardrails.py`) |
| `Fast CI - Operational Guardrails` | PR (paths: workflows/scripts/tests/runbooks) | Sintaxe Python + testes operacionais rápidos |
| `CI E2E Governado` | PR com label `e2e`/`full-ci`, push main | E2E com routing por paths alterados |
| `CI Security Deep Scan` | Push main, PR com label `security`/`full-ci` | Scan profundo backend + frontend |
| `Main Smoke CI` | Push main, `workflow_dispatch` | Pós-merge: validação sintaxe + guardrails |
| `OpenAPI Spectral Lint` | PR (paths: openapi/contracts) | Lint de contrato OpenAPI (report-only) |
| `OpenAPI Routes Drift` | PR (paths: backend/api) | Detecta drift OpenAPI vs rotas FastAPI |
| `Docs MkDocs` | PR/push (paths: mkdocs.yml, docs-site/) | Build e deploy da documentação |
| `Agent Increment Gate` | `workflow_dispatch` | Gate de incremento para nova frente/gap_fix/hotfix |
| `Coordenador Status Consolidator` | Agendado, `workflow_dispatch` | Consolida status operacional do coordenador |
| `Governed Merge Queue` | PR, agendado | Merge queue governada com smoke + CI + contratos |
| `PR Evidence Gate` | PR | Evidência obrigatória antes de merge |
| `PR Conflict Guard` | PR | Predição de conflito e proteção de paths sensíveis |
| `PR Quality Review` | PR | Revisão determinística de risco/escopo do PR |
| `PR CI Watch` | PR | Monitoramento de CI em PRs abertos |
| `Main Post-Merge Validation` | Push main | Validação runtime + evidência pós-merge |
| `Fly Enterprise Sync` | Agendado, `workflow_dispatch` | Sincronização e validação de ambientes Fly.io |
| `Fly Governed Command Center` | `workflow_dispatch` | Comando governado de operações Fly.io |
| `Fly Runtime P0` | Push main | Validação P0 de runtime Fly.io pós-deploy |
| `Runtime Validation Consolidator` | Agendado, `workflow_dispatch` | Consolidação de validações runtime |
| `Runtime Health Center/Validator` | Agendado | Health check e validação de runtime |
| `Operational Governance Gate` | `workflow_dispatch` | Gate de governança operacional |
| `Security Baseline Gate` | PR | Validação de baseline de segurança |
| `Merge Readiness` | PR | Condições de merge readiness (branch, conflito, tamanho) |
| `Governed Promotion Pipeline` | `workflow_dispatch` | Pipeline de promoção dev→hml→prod governada |
| `Trilhas Padrão Ouro` | Agendado, `workflow_dispatch` | Consolidação das Trilhas A–E |
| `Governança Padrão Ouro` | Agendado | Scorecard de maturidade Padrão Ouro |
| `Workflow Command Center` | `workflow_dispatch` | Monitora e dispatcha workflows governados |
| `Operational Intelligence Hub` | Agendado | Hub de inteligência operacional |
| `Failure Pattern Engine` | Agendado, `workflow_dispatch` | Detecção de padrões de falha em CI |
| `Domain Coverage Governance` | PR/push (paths: backend, domain-coverage), `workflow_dispatch` | Avalia cobertura por domínio e propõe baseline |
| `Domain Coverage Ratchet` | `workflow_dispatch` | Ratchet de baseline de cobertura (só eleva, nunca reduz) |
| `Domain Coverage Baseline Automation` | `workflow_dispatch` | Automação de proposta/aprovação de baseline de cobertura |
| `Test Quality Gate — Padrão Ouro` | PR/push, `workflow_dispatch` | Maturidade mínima da estratégia de testes |
| `Camada de Testes — Padrão Ouro` | PR/push, `workflow_dispatch` | Camada de testes do Padrão Ouro |
| `Release Validation Layer` | Agendado, `workflow_dispatch` | Consolidação de evidência de release |
| `Repository Health Watchdog` | Agendado, `workflow_dispatch` | Watchdog de health do repo (frescor de artifact + CI) |
| `Actions Deep Diagnostic` | `workflow_dispatch` | Dossiê profundo de run/job do GitHub Actions |
| `PR Auto Recovery Diagnostics` | Agendado, `workflow_dispatch` | Diagnóstico de recuperação de PRs |
| `Notify Teams - Repo Changes` | Push main | Notificação Teams de mudanças no repo |
| `Parallel Safe Lanes Governance` | PR, `workflow_dispatch` | Governança de lanes paralelas seguras |
| `Main Operational Validation Fast` | Push main, `workflow_dispatch` | Validação operacional rápida pós-merge |
| `Auto-Generate Diagrams` | Push/PR (paths: backend) | Geração automática de diagramas da arquitetura viva |
| `Stale PR Governance Watch` | Agendado, `workflow_dispatch` | Monitoramento de PRs estagnados |
| `Branch Protection Audit` | PR, `workflow_dispatch`, agendado | Auditoria de proteção de branches |
| `Self-Hosted Runner Governance Guard` | PR/push, `workflow_dispatch` | Governança de self-hosted runners |
| `Cofre Runtime Evidence Gate` | `workflow_dispatch`, `workflow_call` | Gate de evidência runtime do cofre (write/read/audit, DEV/STG) |
| `Cofre Production Promotion Precondition` | `workflow_dispatch`, `workflow_call` | Pré-condição de promoção PROD via gate STG do cofre |
| `Environment Promotion Readiness Gate` | PR (paths), `workflow_dispatch` | Gate de prontidão de promoção por ambiente (dev/stg/prod) |
| `Environment Promotion History` | `workflow_run`, `workflow_dispatch` | Persiste histórico e maturidade do gate de promoção |
| `STG Blocking Policy Authorization` | PR (paths), `workflow_dispatch` | Autoriza mudança de política de blocking STG |
| `STG Enforcement Approval` | `workflow_dispatch` | Aprovação humana governada, vinculada ao PR/SHA, do enforcement STG |
| `STG Post-Merge Validation` | Push main, PR (paths) | Validação pós-merge auditável dos gates STG |
| `STG E2E Evidence Freshness Watch` | Agendado, `workflow_dispatch` | Monitora frescor da evidência e2e STG (remediação controlada) |
| `STG End-to-End Evidence` | `workflow_run`, `workflow_dispatch` | Consolida evidência e2e pós-merge STG |
| `STG End-to-End Post-Merge Trigger` | Push main, `workflow_dispatch` | Dispara evidência e2e após merge em STG |
| `STG Temporary Exception Retirement` | Agendado, push main, `workflow_dispatch` | Impede regressão após a aposentadoria permanente da exceção STG |
| `Governed PR Sync` | `workflow_dispatch` | Sincronização governada de PR com a branch base |
| `ReqSys Next Increment Auto-Evaluation` | Agendado, push main, `workflow_dispatch` | Avalia automaticamente o próximo incremento seguro |
| `ReqSys Single State` | Agendado, `workflow_run`, `workflow_dispatch` | Publica fonte determinística do Estado Único ReqSys |
| `ReqSys Single State Consumer Readiness` | PR (paths), `workflow_run`, `workflow_dispatch` | Valida consumidores do Estado Único ReqSys |
| `Unified Executive Integration Index` | Agendado, `workflow_dispatch` | Índice unificado de integração executiva |
| `Instrumented Executive Readiness` | PR (paths), `workflow_run`, `workflow_dispatch` | Prontidão executiva instrumentada do Estado Único |
| `Instrumented Executive History` | `workflow_run`, `workflow_dispatch` | Persiste histórico da prontidão executiva instrumentada |
| `Flow Completion Monitor` | PR (paths), `workflow_run`, `workflow_dispatch` | Monitora conclusão de fluxos por ambiente |
| `Flow Completion Alert Lifecycle` | `workflow_run`, `workflow_dispatch`, PR (paths) | Ciclo de alertas de conclusão de fluxo |
| `Prompt Catalog Validation` | PR/push (paths: docs/prompts, backend) | Valida catálogo de prompts PDR/coordenador |
| `Workflow Regression Contracts` | PR/push (paths: workflows), `workflow_dispatch` | Contratos mínimos contra regressão em workflows críticos |
| `Runtime Async Jobs` | PR (paths: runtime), `workflow_dispatch` | CI do runtime de jobs assíncronos (Redis Streams) |
| `Fast Environment Promotion Request` | `workflow_dispatch` | Solicitação acelerada de promoção dev/stg/prod |
| `Figma Design System Gate` | PR/push (paths: frontend/theme) | Gate de design tokens e drift Figma |
| `ReqSys Free Tier Backup` | PR/push main | Backup SQLite via Restic+R2 em Fly Machine |
| `ReqSys Backup Provider Readiness` | PR, agendado, `workflow_dispatch` | Prontidão de provedores R2/Restic |
| `ReqSys Backup Rollout Readiness` | PR, `workflow_run`, `workflow_dispatch` | Decisão de rollout DEV→STG por evidência (BACEN-04) |
| `Fly Automatic Environment Promotion` | `workflow_run`, agendado, `workflow_dispatch` | Promoção automática de ambiente com gate pós-deploy (usa `fly-environment-promotion-stage.yml` reutilizável) |
| `Merge assíncrono governado de pilha` | `workflow_dispatch` | Merge assíncrono governado de PRs em pilha (stacked) |
| `Configurar GitHub Token Fly DEV` | `workflow_dispatch` | Configura e valida token GitHub no `reqsys-api-dev` |
| `Security Specialized Scanners` | PR/push main, `workflow_dispatch` | Scanners de segurança especializados (strict mode opcional) |
| `BACEN Human Actions Backlog` | PR/push (paths: governance/bacen), agendado, `workflow_dispatch` | Backlog de ações humanas BACEN a partir da matriz de controle |
| `BACEN Vendor DPA Readiness` | PR/push (paths: governance/bacen), agendado, `workflow_dispatch` | Prontidão de DPA de vendor BACEN-05 |
| `BACEN Human Action Issue Sync` | `workflow_dispatch`, agendado, push main | Sincronização de issues GitHub para ações humanas BACEN |

## Gates de produção

Produção deve ser bloqueada se qualquer condição abaixo ocorrer:

- `APP_ENV` produtivo com `ALLOW_DEMO_LOGIN=true`.
- `CORS_ORIGINS=*`.
- `JWT_SECRET` fraco, ausente ou padrão.
- `JWT_ISSUER` ausente.
- `JWT_AUDIENCE` ausente.
- `JWT_EXP_MINUTES <= 0`.
- Logs contendo token, senha, CPF, PII, connection string ou segredo.
- Auditoria sem `correlation_id`.
- Endpoint administrativo de conector exposto sem autorização adequada.

## Publicação de hotfix e ambientes

- Quando houver mudanças locais fora do escopo do hotfix, publicar a partir de uma árvore limpa contendo somente os arquivos do ajuste aprovado.
- Para mudanças de frontend/autenticação, validar localmente com `npm run build` e teste unitário ou regressivo focado antes de publicar.
- Promover ambientes em ordem: `dev` primeiro, depois `staging`, depois `prod`.
- Após cada publicação, validar o endpoint afetado no ambiente publicado antes de seguir para o próximo.
- Não publicar produção quando a publicação puder carregar alterações locais não revisadas ou não relacionadas.

## Padrão de PR

Cada PR deve conter:

- Resumo objetivo.
- Escopo e fora de escopo.
- Evidências de teste.
- Riscos e rollback quando aplicável.
- Referência a issue, decisão técnica ou release note quando existir.

Critérios mínimos para merge:

- PR não está em draft.
- Branch está mergeável.
- CI completo e verde.
- Comentários críticos resolvidos.
- Sem mudanças fora do escopo declarado.

## Padrão de commits

Usar commits claros e preferencialmente convencionais:

```text
feat: adicionar recurso
fix: corrigir comportamento
test: adicionar cobertura
docs: atualizar documentação
ci: ajustar pipeline
chore: manutenção sem impacto funcional
```

## Segurança e segredos

- Nunca registrar valores reais de segredo em documentação, teste ou log.
- Usar placeholders seguros como `placeholder`, `example.com`, `reqsys-ci` ou equivalentes.
- Não commitar `.env`, bancos SQLite locais, dumps, prints com PII ou artefatos de execução.
- Antes de publicar código que toque autenticação, CORS, JWT, conectores ou permissões, validar gates individuais e testes regressivos.

## Correlation ID e auditoria

Toda operação relevante deve preservar rastreabilidade:

- Aceitar `X-Correlation-ID` ou `X-Request-ID` quando aplicável.
- Propagar o identificador para serviços internos, logs, envelopes e auditoria.
- Gerar identificador quando o cliente não enviar.
- Não mascarar o `correlation_id`, mas mascarar PII e segredos.

## Documentação esperada

Para mudanças relevantes, atualizar pelo menos um dos itens abaixo:

- `README.md`, quando afetar uso geral.
- `docs/`, quando afetar arquitetura, segurança, operação ou runbook.
- Release note em `docs/releases/`, quando houver entrega significativa.
- Matriz de testes, quando novos gates ou cenários críticos forem adicionados.

## Orientações para agentes

- **Antes de abrir branch/PR novo**, executar o gate de incremento objetivo:
  ```bash
  python scripts/agent_increment_gate.py --increment-type new_front --intent "descricao curta"
  ```
  Com artifact local: `--status-json artifacts/coordenador-status/coordenador-status.json`.
  Tipos permitidos conforme `increment_gate.allowed_increment_types` em `coordenador-status.json`.
- Para corrigir gap: `--increment-type gap_fix --reference OPS-GAP-*`.
- Para fechar duplicado: `--increment-type close_duplicate --reference <numero_pr>`.
- Para hotfix escopo fechado: `--increment-type hotfix --reference OPS-GAP-*`.
- Para concluir incremento ativo (CI/merge): `--increment-type consolidate`.
- Workflow manual: **Agent Increment Gate** (`workflow_dispatch`).
- Não criar múltiplos PRs concorrentes para o mesmo arquivo sem necessidade.
- Quando houver PRs duplicados, consolidar o conteúdo canônico em um único PR e fechar os demais com justificativa.
- Preferir alteração mínima em arquivos existentes.
- Não fazer merge em lote de PRs antigos sem revalidar contra a `main` atual.
- Não depender de revisão automática como única evidência. CI e inspeção técnica continuam obrigatórios.

## Decisão canônica atual

O ciclo de PRs deve seguir este fluxo:

```text
triagem → ajuste mínimo → CI completo → evidência → merge controlado → validação pós-merge → fechamento de duplicados
```

Este arquivo é a referência operacional para próximos agentes que atuarem no repositório.

## Ambientes Fly.io e acesso público

Ambientes públicos definidos em `infra/public-access-urls.json` e validados por `npm run validate:access`:

| Ambiente | Frontend Fly | API Health Fly |
| --- | --- | --- |
| dev | `https://reqsys-app-dev.fly.dev/` | `https://reqsys-api-dev.fly.dev/health` |
| hml (staging) | `https://reqsys-app-stg.fly.dev/` | `https://reqsys-api-stg.fly.dev/health` |
| prod | `https://reqsys-app.fly.dev/` | `https://reqsys-api.fly.dev/health` |

Boot resiliente Fly.io: `scripts/fly_boot.sh` — garante volume gravável antes de uvicorn; fallback para `/tmp` via `REQSYS_BOOT_FALLBACK=true`.

Endpoints de runtime health disponíveis: `/health`, `/api/runtime/health`, `/api/runtime/readiness`, `/api/runtime/liveness`. Em prod, também `/api/runtime/metrics`.

Endpoints backend adicionais: `/v1/admin/github-merge` (Console de Merge Governado — merge/squash/rebase de PRs via API, exige admin), `/v1/redmine-sync` (Redmine Sync Queue — processamento da fila Dataverse→Redmine), `/api/runtime/analytics` (Runtime Analytics — métricas, dashboard e SLOs da fila).

Manifesto canônico de ambientes: `infra/fly-environments.json` — define promoção `dev → hml → prod`, smoke endpoints por ambiente, secrets obrigatórios e apps Fly.io. Validado por `scripts/validate_fly_enterprise_sync.py`.

## Codex Local / Ollama

Stack local de IA com Ollama + Qdrant (RAG opcional):

```bash
bash scripts/iniciar_codex_local.sh              # sobe Ollama (Docker ou nativo) + backend + frontend
bash scripts/configurar_ollama_gateway_sync.sh   # configura sync com repo externo (requer OLLAMA_GATEWAY_SYNC_TOKEN)
bash scripts/sincronizar_ollama_gateway_repo.sh  # sincroniza bootstrap com reqsys-ollama-local-gateway
```

Docker Compose dedicado: `infra/codex-local/docker-compose.ollama.yml` (Ollama na `:11434`, Qdrant no perfil `rag` na `:6333`).

## Documentação MkDocs

Site publicado em GitHub Pages via workflow `Docs MkDocs`. Para build local:

```bash
pip install -r requirements-docs.txt
mkdocs build
```

Config: `mkdocs.yml`, fonte: `docs-site/`.

## Testes de scripts (root `tests/`)

Os testes em `tests/` (raiz do repo) validam scripts e workflows de governança, não o backend:

```bash
python -m pytest tests/ -q   # testes de scripts/governança (não confundir com backend/tests/)
```

## Cursor Cloud specific instructions

Ambiente já inicializado pelo update script (venv do backend + `npm ci` no frontend). Dependencias de sistema (`unixodbc`/`unixodbc-dev` para `pyodbc` e `python3.12-venv`) ja estao no snapshot da VM; nao precisam ser reinstaladas.

### Coordenador Principal (operacao hibrida)

Automacao real fica em GitHub Actions + scripts + agentes por PR; chats fixos sao contexto, nao runtime autonomo. Menu fechado: `docs/runbooks/coordenador-principal-menu-operacional.md`. Leitura preferencial: artifact `coordenador-status-evidence` via workflow **Coordenador Status Consolidator**.

**Hub documentacao Padrão Ouro Tier 1:** `docs/padrao-ouro/README.md` - Living Architecture Index, ADR Index, Runtime Evidence Graph, Contract Catalog e Engineering Playbooks. Indice machine-readable para agentes: `docs/padrao-ouro/living-architecture-index.json`.

**Gate obrigatorio para nova frente:** `python scripts/agent_increment_gate.py --increment-type new_front --intent "<objetivo>"`. Exit code `0` = permitido; `1` = bloqueado (seguir `recommended_actions`). Campo `increment_gate.new_front_allowed` em `coordenador-status.json`.

### Servicos canonicos (modo dev, sem Docker)

A forma mais leve de rodar o produto e backend uvicorn + frontend Vite (o Vite faz proxy de `/api` para o backend, conforme `frontend/vite.config.js`). Nginx/KB/Docker nao sao necessarios para o fluxo principal.

- Backend (`:8000`): `cd backend && . .venv/bin/activate && uvicorn app.main:app --host 127.0.0.1 --port 8000`. DB padrao e SQLite (`DATABASE_URL=sqlite:///./reqsys.db`); nenhum servico externo e necessario (todas as integracoes Redmine/SSRS/IA/Azure sao opcionais e default vazias).
- Frontend (`:5173`): `cd frontend && VITE_API_URL=/api npm run dev -- --host 127.0.0.1 --port 5173`. Acesse `http://127.0.0.1:5173/`.
- HMR: rodando o Vite direto (sem nginx), exporte `GATEWAY_PORT=5173`, senao o websocket de HMR tenta a porta `8081` do gateway e falha.
- Login demo: informe apenas o e-mail (ex.: `ericsonjosedossantos@tieri659.onmicrosoft.com`); o campo senha e ignorado no modo demo. O token retorna em `data.access_token`.

### Lint / testes (backend)

`ruff`, `pip-audit`, `bandit` e `pytest-cov` sao instalados no venv pelo update script (nao estao em `requirements.txt`). Comandos canonicos em "Comandos essenciais". A cobertura de testes fica ~74% (gate `--cov-fail-under=60` passa).

### Evidencia visual - telas recentes (sempre aplicar)

Quando o usuario pedir telas, ultimas implementacoes ou evidencia visual, entregar **sempre os tres**:

1. Screenshots full-screen das rotas recentes.
2. Video walkthrough navegando entre as telas.
3. Aprofundamento tecnico (PR, arquivos, APIs, limitacoes do ambiente).

Rotas canonicas atuais: `/govbi-ia`, `/segredos-status`, `/figma-github`, `/monitoramento-operacional`, `/governanca`, `/`. Login demo: `ericsonjosedossantos@tieri659.onmicrosoft.com`. Artefatos em `/opt/cursor/artifacts/`. Runbook: `docs/runbooks/evidencia-visual-telas-recentes.md`.

### Gotchas (importantes)

- `backend/reqsys.db` e um SQLite versionado; rodar o app grava nele e o deixa "modified" no git. Nao commitar essas alteracoes (ver "Seguranca e segredos").
- Nunca rode `git checkout -- backend/reqsys.db` com o backend no ar: troca o arquivo sob a conexao aberta e gera erro `attempt to write a readonly database` (HTTP 500 ao criar requisito). Se precisar restaurar o DB, reinicie o uvicorn depois.
- Bug pre-existente na `main`: o build e o runtime do frontend quebram porque `frontend/src/views/PainelIntegracaoView.vue` importa `api` como default (`import api from '../services/api'`), mas `src/services/api.js` so exporta nomeado (`export const api`). O router importa essa view estaticamente, entao a SPA nao monta e `npm run build` falha com `MISSING_EXPORT "default"`. Correcao trivial: usar `import { api } from '../services/api'` (fora do escopo de setup de ambiente).
