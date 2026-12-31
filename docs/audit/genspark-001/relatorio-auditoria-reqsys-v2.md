# Auditoria independente ReqSys — DEMANDA GENSPARK-001

**Agente:** Spark (GenTeam / Genspark) · **Papel:** validador independente, somente leitura
**Data da auditoria:** 2026-12-31 (UTC) · **Versão:** v2 (revisa a v1: inclui a leitura via conector oficial GitHub conectado em 2026-12-31T02:04Z) · **Custo adicional:** nenhum (análise em cópia local e leitura; sem execução de workflows)

---

## 1. Relatório de acesso (entrega A)

**Endereços acessados**

| Endereço | Resultado |
|---|---|
| `https://github.com/ericson-j-santos/chatgpt-operational-rules` | Público — lido |
| `https://github.com/ericson-j-santos/reqsys-v2-enterprise-real` | Público — lido |
| API pública do GitHub (`/repos/...`, `/commits/main`, `/actions/runs`, `/actions/runs/{id}/jobs`) | Leitura anônima (limite 60 req/h) |
| `gsk crawler` no README das regras | Leitura pública |

**Repositórios e revisões**

- `chatgpt-operational-rules` — branch padrão `main`, revisão `8b1314b304b4a2f4ae1ea5d21da1f8b0225ac294` (2026-12-28), `MANIFEST.json` versão **1.6.21** gerado em 2026-12-22, 248 arquivos.
- `reqsys-v2-enterprise-real` — branch padrão `main`, revisão `1322787f0bc2b0df65ab05a3b5fd1d0fdd05e61d` (2026-12-28T02:45Z), `VERSION` **3.1.0**, `runtime/VERSION` **0.7.1**, 5.559 arquivos rastreados.

**Arquivos efetivamente consultados**

- Regras: `README.md`, `AGENTS.md`, `projects/reqsys.md`, `rules/cost-governance.md`, `rules/todo-global.md`, `rules/e2e-validation.md`, `rules/progress-watchdog.md` (trechos), `scripts/ai_todo_adapter.py` (cabeçalho).
- ReqSys: `AGENTS.md`, `README.md` (parcial), `docs/METODO_CORRECAO_INTEGRADO.md`, `runtime/README.md`, `runtime/app/**` (estrutura e trechos), `.github/workflows/*.yml` (análise programática de 574 arquivos), `scripts/self-hosted-runner-governance-guard.yml` (bloco de preflight), `.github/workflows/teams-commit-notification.yml`, `.github/workflows/noteri-runtime-auto-watch.yml`, `.github/workflows/noteri-control-plane-probe.yml`, `.github/workflows/pending-development-orchestrator.yml`, `docs/runbooks/pending-development-orchestrator.md`, `config/reqsys-dev-runner-pool.json`, `.github/actions/reqsys-dev-runner-preflight/action.yml`, `tests/` (contagem), `CHANGELOG.md` (trechos), `docs/VERSION.json`.

**Permissões identificadas**

- Leitura pública dos dois repositórios: **confirmada**, sem autenticação.
- Conector oficial de GitHub do Genspark: **existe e está disponível**, mas **não está conectado** nesta conta neste momento (`GitHub is not connected`). Por isso não foi possível ler issues, PRs, comentários, branch protection nem o histórico de runs com token — apenas a API pública anônima.

[settings:permissions:github]

**Bloqueios de acesso**

1. Conector GitHub não conectado (leitura de issues/PRs/branch protection/runners exige a conexão oficial).
2. API anônima limitada a 60 requisições/hora — amostragem de runs limitada aos 100 mais recentes.
3. Sem acesso a hosts (Noteri, DESKTOP-PDQK954, PC24x7), bancos, cofres, Azure/Teams; isto é coerente com a restrição §9 e não foi tentado.
4. Sem permissão para disparar workflows, criar issues/PRs, commitar ou alterar arquivos — a validação executou apenas testes locais em cópia rígida.

### 1.1 Leitura com o conector oficial GitHub (v2)

Após a conexão do conector, foi possível ler issues e pull requests do `reqsys-v2-enterprise-real` (somente leitura):

- **93 issues abertas**; **58 delas sem atualização desde 2026-12-01** (≈87% do quadro parado há mais de um mês). Rótulos mais frequentes: `orchestrator:auto` (9), `satellite:defer-nonprod` (9), `scope:prod-only` (7), `gap_fix` (5), `human-gate:prod` (3), `human-gate:ocr-certification` (1).
- **15 pull requests abertos**, 8 deles em **draft**; o mais antigo é de **2026-11-11** (50 dias). Um deles (#3163) prepara uma "tolerância NONPROD 23/11–23/12" que **já venceu** e continua aberto.
- **Nenhuma issue menciona GENSPARK** — esta demanda não tem rastro no repositório (também não há duplicata).
- Issues relevantes confirmam os achados da v1: **#2528** registra que dois comentários idênticos no mesmo SHA dispararam dois E2E físicos distintos (duplicidade real já comprovada no gateway de ações); **#1705** é o ponto de autorização do gateway e tem **847 comentários** — a fila de comandos governados funciona como uma caixa de comentários de issue; **#3063** registra falhas de notificação Teams desde 2026-10-22; **#1420** é bloqueio humano declarado (corpus OCR); **#1596** (piloto PC24x7) está aberto desde setembro.

---

## 2. Auditoria independente (entrega B)

### 2.1 Causa-raiz (confirmada × hipótese)

**R1 — Excesso de superfície de automação (confirmado).**
O repositório tem **574 workflows**, dos quais **173 agendados (cron)**, **504 acionáveis por `workflow_dispatch`**, **96 por `workflow_run`**, **776 scripts** em `scripts/`, **780 documentos .md** em `docs/` e **668 arquivos de teste** em `tests/`. A API registra ~40.000 execuções de workflow. Nas 100 últimas execuções (≈2h20 de operação) houve **52 agendadas, 29 `workflow_run`, 12 `deployment_status`, 7 `workflow_dispatch`** — cerca de **40 execuções por hora**, quase 1.000 por dia. Cadeias de `workflow_run` chegam à **profundidade 6** (ex.: `User Experience Remediation Lifecycle`). Conclusão: a operação normal já consome a maior parte da atenção em si mesma; cada falha transitória se propaga por vários workflows.

**R2 — Executores indisponíveis / dependência de hosts físicos (confirmado).**
**26 workflows** rodam em runners self-hosted. Evidências das últimas execuções:
- `Noteri Control Plane Fallback Probe` falhou **4 vezes** na última hora em `workflow_dispatch` (host Noteri indisponível; o `Noteri Runtime Auto Watch` redispara a cada 10 min, com circuit breaker de hora em hora).
- O gate de frescor do locator PC24x7 DEV (`teams-commit-notification.yml`, cron `*/10`, passo *"Falhar fechado quando o locator não está fresco"*) falhou **6 vezes** na última hora — o locator assinado expirou e o job falha fechado a cada 10 minutos.
- No pool DEV (`reqsys-dev-pc-pool-v1`, política exige `minimum_online_runners: 2`), o job `ReqSys DEV runner lease probe (1)` passou em `DESKTOP-PDQK954` e o `(2)` falhou em `reqsys-pc-a230g7s9-final` no passo *"Validate governed DEV base capability"* → **um dos dois hosts não cumpre o perfil `base`**.

**R3 — Divergência de configuração/versão entre hosts (confirmado).**
O preflight compara o manifesto local (`%LOCALAPPDATA%\ReqSys\runner-pool.json`) com `config/reqsys-dev-runner-pool.json`. Um host passou e o outro não no mesmo SHA e na mesma execução: é divergência de estado do host, não de código. Como a política exige 2 runners, o pool fica **1 de 2** disponível e qualquer job que exija o par falha.

**R4 — Duplicidade de mecanismos de recuperação (confirmado por inventário).**
Há pelo menos nove caminhos de rerun/remediação: `actions-auto-operator.yml`, `actions-dispatcher.yml`, `workflow-auto-remediation.yml`, `governed-auto-remediation-engine.yml`, `pr-auto-recovery.yml`, `pr-auto-recovery-controlled.yml`, `pr-auto-recovery-replacement-plan.yml`, `pr-ci-remediation.yml`, `workflow-command-center.yml`, mais `governed-pr-automation.yml`. O método canônico (`METODO_CORRECAO_INTEGRADO.md`, anti-padrões) classifica **"terceira solução/PR/agente concorrente"** como anti-padrão. Na última janela, `PR CI Remediation` executou 4x — é o mesmo problema de CI tratado por mais de um caminho.

**R5 — Gates fail-closed com cadência alta sem supressão de estado (confirmado).**
O workflow de locator já registra transição e alerta no Teams apenas quando o estado muda (`Detectar transição de estado`), mas o passo final falha fechado a cada execução, produzindo **6 runs vermelhos por hora com o mesmo motivo**. Isso é ruído operacional: quem olha o painel vê vermelho permanente e deixa de distinguir falha nova de estado conhecido.

**R6 — Código implementado ≠ operação comprovada (confirmado).**
O runtime de jobs (fila Redis Streams, lease, retry/backoff, DLQ) tem **176 testes verdes e 6 ignorados** rodados nesta auditoria em cópia local (isolamento, sem Redis real). Mas a própria documentação declara pendências: o adapter externo do TODO Global ainda **não tem E2E real** (permanece `PENDENTE`/`PARCIAL`), o teste de falha/recuperação com **Redis real** está pendente, e a sincronização Redmine está "parcialmente validada". Ou seja: o núcleo é sólido em teste, a prova no destino ainda não existe.

**R7 — Dependência de intervenção humana (confirmado por indício documental).**
Pendências que só o proprietário fecha: aplicar decisões de `required_status_checks` em Settings > Rules > Rulesets; criar App Registration do bot Azure (falta permissão `Application.ReadWrite`); instalar/reparar runners nos hosts; conectar contas. Não é falha de engenharia — é falta de **ponto único** que as classifique (`AUTOMATIZAVEL` / `AUTOMATIZAVEL_APOS_AUTORIZACAO` / `INTRINSECAMENTE_HUMANO`) e cobre o pós-consentimento.

**Hipótese (não confirmável sem token):** a maior parte das 17 falhas da janela são transitórias e não causam dano — não há evidência de perda de dado ou efeito colateral; os jobs que falham são de observação/gate.


**R8 — Duplicidade comprovada no gateway de ações (confirmado via issue #2528).**
Dois comentários com texto e comando idênticos no mesmo SHA, em quase simultaneidade, despacharam dois E2E físicos distintos — a concorrência é isolada por `github.event.comment.id`, então duas emissões "iguais" não se reconhecem. Isso é o anti-padrão de reprocessamento indevido que a regra global proíbe.

**R9 — Quadro de demandas parado (confirmado via conector).**
93 issues abertas, 58 sem atualização há mais de um mês; 15 PRs abertos (8 draft), o mais antigo com 50 dias; um PR de tolerância BACEN com prazo já vencido. Sem tinta de rastreabilidade para esta demanda (nenhuma menção a GENSPARK). Ou seja: a fila existe, mas não há quem a empurre; a demanda não vira trabalho automaticamente.

### 2.2 Pareto das falhas observadas (últimas 100 execuções)

| Workflow | Falhas | Causa provável |
|---|---:|---|
| Teams Commit Notification (locator watch) | 6 | locator PC24x7 sem frescor (R2/R5) |
| Noteri Control Plane Fallback Probe | 4 | host Noteri indisponível (R2) |
| Self-Hosted Runner Governance Guard | 2 | host DEV fora do perfil `base` (R3) |
| Teams Public Dashboard Smoke, Teams Notification Control Center Smoke, PR CI Watch, Teams RSC DEV Reconcile, TODO Global Hourly Cycle | 1 cada (5) | transitórias / a confirmar |

**12 das 17 falhas (70,6%)** vêm de **duas causas**: locator/host indisponível e divergência de configuração entre hosts. Corrigir R2 e R3 remove ~70% do ruído atual.

### 2.3 Ruídos operacionais

- Runs vermelhos repetidos pelo mesmo motivo conhecido (locator, probe Noteri).
- Dezenas de workflows de "leitura/relatório" (ex.: `Teams Notification Observability` 3x na mesma janela, `Executive * Public Smoke` 4x) que repetem a mesma verificação em janelas diferentes.
- Workflows `skipped` em massa (23 de 100): gastam registro e leitura sem produzir sinal.
- Reprocessamento: redisparo de probe a cada 10 min + retries de CI + remediações concorrentes.

### 2.4 Componentes redundantes (potencialmente elimináveis — a validar com o proprietário)

- 9 mecanismos de rerun/remediação (R4) → manter **um**, com allowlist de causas transitórias, circuit breaker e registro.
- Gates de frescor duplicados para o mesmo host (locator + runners + auto-watch + probe) → um único "deadman" por host.
- Workflows de smoke executivos repetidos em múltiplas janelas (quatro variantes "Executive * Public Smoke*") → um só.
- `scripts/` com 776 arquivos: há famílias repetidas (reconcile/validate/audit) para o mesmo objeto.

### 2.5 Oportunidades de simplificação

1. Um único ponto de recuperação (governed auto-remediation) + allowlist; desligar os demais.
2. Gate de locator vira **sinal de saúde** (status neutro/amarelo + alerta na transição), não job vermelho por minuto; falha fechada só para o que bloqueia entrega.
3. Limitar `workflow_run` a profundidade ≤ 2–3; consolidar os 173 crons em uma tabela de agenda (o próprio repo já tem esse conceito de "lado único").
4. Unificar a fila: usar o runtime existente (`runtime/`, Redis Streams + lease + DLQ) e retirar filas paralelas (não criar fila nova).
5. Fechar a dívida de E2E do TODO Global/Redis (é o que separa "implementado" de "operando").

---

## 3. Arquitetura recomendada (entrega C)

### 3.1 Diagrama atual (simplificado)

```mermaid
flowchart TD
  GH[GitHub repo] --> W[574 workflows]
  W --> S[173 crons]
  W --> WR[96 workflow_run - cadeias ate 6 niveis]
  S --> R1[ubuntu-latest]
  S --> R2[self-hosted Windows<br/>Noteri / DESKTOP-PDQK954 / reqsys-pc-a230g7s9-final]
  WR --> W
  R2 --> LOC[locator PC24x7 TTL]
  R2 --> NTR[Noteri probe]
  W --> REC[9 mecanismos de rerun/remediacao]
  REC --> W
  W --> EVT[artifacts / reports / issues]
  RT[runtime FastAPI + Redis + lease + DLQ] -.->|TODO Global adapter pendente E2E| EVT
```

### 3.2 Diagrama proposto (menor solução segura)

```mermaid
flowchart LR
  A[Fonte: issue marcada ou PR ou push] --> B[Um gatilho unico por evento]
  B --> Q[Fila duravel existente<br/>runtime/ - Redis Streams, lease, DLQ]
  Q --> X[Executor com gate de saude<br/>pool DEV ou fallback]
  X --> V[Validator independente<br/>Builder != Validator]
  V --> D[(Destino: issue/PR/artefato)]
  D --> RD[Readback no destino]
  W1[Watchdog unico<br/>1 por host, circuit breaker] --> B
  W1 --> X
```

**Princípio:** nenhuma fila nova, nenhum agendamento novo redundante, nenhum agente duplicado — reaproveitar o `runtime/` e o `agent_increment_gate`.

### 3.3 Componentes reaproveitados

| Componente | Evidência |
|---|---|
| `runtime/` (fila, lease 60s/renovação 20s, retry/backoff, DLQ, backpressure) | 176 testes verdes, 6 ignorados (executado nesta auditoria) |
| Contrato `TodoEvent v1` (event_id, idempotency_key, correlation_id) | `schemas/`, `rules/todo-global.md` |
| `reqsys-dev-runner-pool.json` + action `reqsys-dev-runner-preflight` | preflight que pegou o host fora do perfil |
| `Noteri Runtime Auto Watch` (circuit breaker e supressão de redisparo) | lógica existente, bom exemplo a generalizar |
| `Pre-PR Readiness Gate`, `Governed Merge Queue`, `agent_increment_gate.py` | gates já versionados |
| `METODO_CORRECAO_INTEGRADO.md` (INC-01/INC-02, Builder ≠ Validator) | método canônico |

### 3.4 Fluxo de recuperação (proposto, usando o que existe)

1. Lease com TTL 60 s e renovação a cada 20 s; job órfão volta para a fila ao expirar o lease.
2. Retry com backoff exponencial limitado (máximo 60 s), 3 tentativas; depois DLQ com `event_id`, `correlation_id`, tentativas, erro sanitizado.
3. Reprocessamento da DLQ preserva `event_id`/`idempotency_key` → mesmo job lógico, sem duplicar TODO.
4. Circuit breaker por causa (ex.: host fora do ar): após N falhas idênticas, para de redisparar e só sonda em janela maior — exatamente o padrão que o `Noteri Runtime Auto Watch` já implementa.
5. Readback: `CONCLUÍDO` exige leitura independente no destino (não CI verde, não HTTP 2xx).

### 3.5 Fluxo de validação independente

- Quem executa não aceita o próprio incremento (Builder ≠ Validator), como o método já exige.
- Controles negativos obrigatórios: evento inválido rejeitado; replay não cria duplicidade; lease expirado recupera sem perda.
- Prova no destino: estado relido (issue/PR/artefato com SHA correspondente).

---

## 4. Integração Genspark (entrega D) — o que é oficial e verificado

Fontes: base oficial de ajuda do GenTeam consultada nesta auditoria (tópicos *genspark-api-and-cli*, *scheduled-tasks*, *connectors*).

| Alternativa | Disponibilidade real | Autenticação | Permissões | Custo | Limitação | Execução automática | R$ 0 comprovado? |
|---|---|---|---|---|---|---|---|
| **Conector oficial GitHub** | Existe, **não conectado** nesta conta | Sign-in da conta + autorização no cartão do conector | Escopo da conta; leitura somente se instruído | Conectar é grátis em qualquer plano; cada trabalho com o app consome créditos | Precisa da conta conectada; não é webhook | Sim, se acionado por agendamento/tarefa | Não — o trabalho do agente consome créditos |
| **Chave de API Genspark** | Existe em Settings > API Keys (OpenAI-compatible) | Chave de API | Amplo (modelos/ferramentas) | Consome créditos; no plano Free "Free-plan credits can't be used with the Genspark API" — exige plano pago ou saldo | Precisa plano pago ou créditos | Sim | **Não** (custo provável > 0) |
| **Genspark CLI (`gsk`)** | Existe (npm `@genspark/cli`; `gsk login`) | Login como o usuário | Age como o usuário; envios pedem confirmação sem `--yes` | Consome créditos; no Free exige plano pago ou saldo mínimo | Exige o CLI instalado e sessão | Sim (assistido) | Não demonstrado |
| **MCP** | **Não existe servidor MCP do GenTeam** (oficial); agentes usam MCP de terceiros via Conectores | — | — | — | — | — | — |
| **Webhooks** | **Não existe webhook do GenTeam** (oficial) | — | — | — | — | — | — |
| **Agendamentos recorrentes** | Existe; mínimo **horário** | Conta do criador | Só o criador cria/edita | Cada execução é cobrada como uma resposta + ferramentas | Até 20 ativos por agente em Free/Go; nada roda mais rápido que 1x/hora | Sim | **Não comprovado** — sem hard stop verificado |
| **Agentes personalizados** | Existe (criação por cartão do criador) | — | — | Consome créditos quando trabalha | — | Sim, como agendado | Não comprovado |
| **Tarefas do GenTeam via CLI** (`gsk genteam send/tasks`) | Existe | Login do CLI | Age como o usuário | Consome créditos | `send` exige `--yes` para não confirmar | Sim | Não demonstrado |

### 4.1 Melhor alternativa oficial (recomendada)

**Conector GitHub (leitura) + agendamento horário do agente** que lê uma issue marcada (ex.: label `genspark:auto`), executa a auditoria somente leitura e comenta o resultado na própria issue.

- **Viabilidade financeira:** só é `R$ 0` **com prova** de limite de gasto/hard stop ou de que o consumo cabe nos créditos diários gratuitos sem overage. Sem essa prova, a regra `rules/cost-governance.md` classifica como **BLOQUEADO** (custo desconhecido / overage sem hard stop). Portanto: **viável tecnicamente, não comprovadamente a custo zero**.
- **Procedimento de configuração:** conectar o conector GitHub pelo cartão acima (`[settings:permissions:github]`), autorizar leitura; no agente, instruir "somente leitura"; criar agendamento horário (mínimo permitido); usar uma issue como demanda (a issue é a chave de idempotência).
- **Contrato de entrada** (JSON): `{"schema_version":"1.0","event_id":"...","idempotency_key":"sha256(projeto+tipo+id)","correlation_id":"...","demanda":"GENSPARK-001","repositorios":["..."],"revisao":"<sha>","escopo":"auditoria"}`.
- **Contrato de saída:** o relatório em texto + o JSON final (campos da §11) postado como comentário na issue, com o `correlation_id` preservado.
- **Autenticação:** somente conector oficial (OAuth da conta). **Nunca** pedir senha/token/cookie/chave na conversa.
- **Prevenção de duplicidade:** chave = `demanda + repositório + sha da revisão + escopo`; se já existe comentário/resultado para a mesma chave, reutilizar; nova revisão (novo SHA) exige nova validação; execução interrompida é retomada pelo mesmo `event_id`; resultado desconhecido = reconciliação, não nova execução.
- **Reversão:** desativar o agendamento (switch/Delete), desconectar o conector; nada foi escrito no repositório por esta auditoria.

### 4.2 Estratégia de custo zero (obrigatória antes de ligar)

1. Confirmar no painel de conta/assinatura que existe **limite de gasto** (sem overage) e que a recarga automática está desligada.
2. Preferir ritmo **horário** e uma execução condensada, não vários agendamentos.
3. Registrar evidência de que nenhum recurso pago (API key, plano pago, créditos comprados) foi acionado.

Enquanto os itens 1–3 não forem comprovados por evidência de conta: **não ativar** automação — manter sob demanda (o proprietário me aciona).

---

## 5. Validação (entrega E) — proposta (não executada, sem autorização)

Sem autorização para executar workflows no repositório e sem acesso a hosts, a validação vai como **proposta**:

**Testes positivos**
1. Demanda válida (issue marcada) gera exatamente um resultado com o JSON completo.
2. `CORRELATION_ID`/`event_id` reaparecem no destino (readback).

**Testes negativos**
3. Evento inválido (SEM demand ou repositório) é rejeitado, sem efeito.
4. Replay do mesmo `event_id` não cria segundo resultado.
5. Novo `event_id` com a mesma `idempotency_key` atualiza o mesmo registro (não duplica).

**Regressão**
6. Suíte `runtime/` (176 testes) verde continua cobrindo lease/retry/DLQ/backpressure (já verificado nesta auditoria em cópia local).
7. `agent_increment_gate` continua bloqueando `gap_fix` não referenciado.

**Interrupção e retomada**
8. Matar o worker no meio do processamento: lease expira em 60 s e o job é recuperado sem perda e sem duplicar efeito.
9. Queda do Redis: eventos persistidos antes do aceite continuam presentes após o retorno.

**Três ciclos consecutivos**
10. Executar o fluxo completo 3 vezes seguidas no mesmo SHA: os 3 resultados devem ser idênticos e só 1 efeito por ciclo.

**Comprovação no destino**
11. Ler de volta o comentário/artefato: mesmo SHA, mesmo `correlation_id`, sem duplicata. CI verde sozinho não conta.

---

## 6. Conclusão e próximo passo

- Os repositórios são públicos e foram lidos sem autenticação; nada foi alterado.
- O que mais atrapalha a operação não é falta de robustez de código: é **superfície demais** (574 workflows, 173 agendas) e **dependência de hosts físicos com estado divergente** (Noteri e um runner DEV fora do perfil). 70% das falhas da janela são dessas duas fontes.
- A integração automática do Genspark é tecnicamente possível com o conector GitHub oficial + agendamento horário, mas **não é comprovadamente a custo zero** até existir evidência de hard stop de gasto.
- Próximo passo: conectar o conector GitHub (leitura) e decidir se a automação segue em regime assistido (sob demanda) — o modo mais seguro e o único que hoje cumpre R$ 0 sem prova de limite.

---

## 7. JSON (validação independente)

```json
{
  "demanda": "GENSPARK-001",
  "agente": "GENSPARK",
  "papel": "VALIDADOR_INDEPENDENTE",
  "status": "PARCIAL",
  "acesso_confirmado": true,
  "repositorios_consultados": [
    {
      "nome": "chatgpt-operational-rules",
      "url": "https://github.com/ericson-j-santos/chatgpt-operational-rules",
      "branch_padrao": "main",
      "revisao": "8b1314b304b4a2f4ae1ea5d21da1f8b0225ac294",
      "publico": true
    },
    {
      "nome": "reqsys-v2-enterprise-real",
      "url": "https://github.com/ericson-j-santos/reqsys-v2-enterprise-real",
      "branch_padrao": "main",
      "revisao": "1322787f0bc2b0df65ab05a3b5fd1d0fdd05e61d",
      "publico": true
    }
  ],
  "revisoes_consultadas": [
    "chatgpt-operational-rules@8b1314b304b4a2f4ae1ea5d21da1f8b0225ac294 (MANIFEST v1.6.21, 2026-12-22)",
    "reqsys-v2-enterprise-real@1322787f0bc2b0df65ab05a3b5fd1d0fdd05e61d (VERSION 3.1.0; runtime 0.7.1; 2026-12-28T02:45Z)"
  ],
  "arquivos_consultados": [
    "chatgpt-operational-rules/README.md",
    "chatgpt-operational-rules/AGENTS.md",
    "chatgpt-operational-rules/projects/reqsys.md",
    "chatgpt-operational-rules/rules/cost-governance.md",
    "chatgpt-operational-rules/rules/todo-global.md",
    "chatgpt-operational-rules/rules/e2e-validation.md",
    "chatgpt-operational-rules/rules/progress-watchdog.md",
    "reqsys/AGENTS.md",
    "reqsys/docs/METODO_CORRECAO_INTEGRADO.md",
    "reqsys/runtime/README.md",
    "reqsys/runtime/app/** (estrutura e config de lease/retry)",
    "reqsys/.github/workflows/*.yml (574, análise programática)",
    "reqsys/.github/workflows/teams-commit-notification.yml",
    "reqsys/.github/workflows/noteri-runtime-auto-watch.yml",
    "reqsys/.github/workflows/noteri-control-plane-probe.yml",
    "reqsys/.github/workflows/self-hosted-runner-governance-guard.yml",
    "reqsys/.github/workflows/pending-development-orchestrator.yml",
    "reqsys/config/reqsys-dev-runner-pool.json",
    "reqsys/.github/actions/reqsys-dev-runner-preflight/action.yml",
    "reqsys/docs/runbooks/pending-development-orchestrator.md",
    "reqsys/CHANGELOG.md (trechos)",
    "reqsys/docs/VERSION.json",
    "reqsys-v2-enterprise-real/issues (93 abertas, lidas via conector oficial GitHub)",
    "reqsys-v2-enterprise-real/pulls (15 abertos, lidos via conector oficial GitHub)",
    "issues lidas em detalhe: #2528, #1705, #1596, #3063, #1420"
  ],
  "causas_raiz": [
    "Excesso de superfície de automação: 574 workflows, 173 crons, 776 scripts, 668 arquivos de teste, ~40k execuções registradas (~40/hora na amostragem).",
    "Executores self-hosted indisponíveis/instáveis: Noteri com probe falhando; locator PC24x7 DEV sem frescor; 26 workflows dependem de self-hosted.",
    "Divergência de configuração entre hosts: runner reqsys-pc-a230g7s9-final reprovou o preflight de capacidade base enquanto DESKTOP-PDQK954 passou no mesmo SHA (pool exige 2).",
    "Duplicidade de mecanismos de rerun/remediação (≥9 workflows) → reprocessamento e concorrência.",
    "Gate fail-closed com cadência de 10 min sem supressão de estado conhecido → 6 runs vermelhos/hora pelo mesmo motivo.",
    "Código implementado não equivale a operação comprovada: E2E real do adapter TODO Global e Redis real pendentes; runtime validado apenas em isolamento (176 verdes, 6 ignorados).",
    "Duplicidade comprovada no gateway de ações (issue #2528): dois comentários idênticos no mesmo SHA despacharam dois E2E físicos distintos.",
    "Quadro de demandas parado: 93 issues abertas, 58 sem atualização há mais de 30 dias; 15 PRs abertos (8 draft), o mais antigo com 50 dias; um PR de tolerância BACEN já vencido ainda aberto."
  ],
  "bloqueios": [
    "Sem permissão de escrita em código, workflows ou branch protection (somente leitura do conector).",
    "API pública anônima limitada a 60 requisições/hora (amostragem dos 100 runs mais recentes).",
    "Sem acesso a hosts, bancos, cofres e Azure/Teams — restrição aplicada conforme §9.",
    "Sem autorização para disparar workflows, abrir issues/PRs ou alterar arquivos.",
    "Custo zero da automação Genspark não comprovado: sem evidência de hard stop de créditos/overage."
  ],
  "recomendacoes": [
    "Consolidar os ≥9 mecanismos de recuperação/remediação em um só (allowlist de causas transitórias + circuit breaker).",
    "Transformar o gate de locator em sinal de saúde com alerta na transição, não job vermelho a cada 10 min.",
    "Unificar a recuperação de host num deadman único por host (já existe o padrão no Noteri Runtime Auto Watch).",
    "Corrigir a configuração do host reqsys-pc-a230g7s9-final para o perfil base (requisito do pool de 2 runners).",
    "Limitar cadeias workflow_run a profundidade ≤ 2–3 e consolidar os 173 crons em tabela única de agenda.",
    "Reaproveitar o runtime/ como única fila (lease/retry/DLQ/backoff) e não criar fila paralela.",
    "Fechar o E2E real do adapter TODO Global e do Redis real antes de declarar operação validada.",
    "Para Genspark: conectar o conector GitHub em leitura e manter automação sob demanda (ou agendamento horário) somente após prova de limite de gasto.",
    "Usar chave de idempotência projeto+repositorio+sha+escopo para não reexecutar a mesma validação.",
    "Usar como chave de idempotência do gateway o par (comando normalizado + sha + autorização), não o id do comentário (fecha o defeito da #2528).",
    "Triagem do quadro: fechar ou atualizar as 58 issues paradas e os 8 PRs draft; retirar o PR #3163 já vencido.",
    "Registrar a demanda GENSPARK-001 como issue com label própria para haver rastreabilidade e trava de duplicidade."
  ],
  "componentes_reutilizaveis": [
    "runtime/ (FastAPI + Redis Streams + lease + retry/backoff + DLQ + backpressure) — 176 testes verdes",
    "Contrato TodoEvent v1 (event_id, idempotency_key, correlation_id)",
    "config/reqsys-dev-runner-pool.json + action reqsys-dev-runner-preflight",
    "Noteri Runtime Auto Watch (circuit breaker + supressão de redisparo)",
    "Pre-PR Readiness Gate; Governed Merge Queue; agent_increment_gate.py",
    "docs/METODO_CORRECAO_INTEGRADO.md (INC-01/INC-02, Builder ≠ Validator)"
  ],
  "componentes_redundantes": [
    "actions-auto-operator.yml",
    "actions-dispatcher.yml",
    "workflow-auto-remediation.yml",
    "governed-auto-remediation-engine.yml",
    "pr-auto-recovery.yml",
    "pr-auto-recovery-controlled.yml",
    "pr-auto-recovery-replacement-plan.yml",
    "pr-ci-remediation.yml",
    "workflow-command-center.yml",
    "workflows de smoke executivos repetidos (Executive * Public Smoke*)"
  ],
  "integracao_automatica_viavel": false,
  "custo_zero_comprovado": false,
  "custo_adicional_estimado_brl": 0.0,
  "permissoes_necessarias": [
    "Conector GitHub conectado com autorização de leitura (repositórios e issues)",
    "Escrita apenas em comentário de issue — somente se autorizada e depois de aprovado o custo zero",
    "Sem permissões de escrita em código, sem disparo de workflows, sem alteração de branch protection"
  ],
  "evidencias": [
    "git ls-remote: ambos os repositórios públicos, branch padrão main",
    "574 workflows; 173 com schedule; 96 com workflow_run; 504 com workflow_dispatch; 26 com self-hosted",
    "últimas 100 runs (2026-12-31): 56 success, 23 skipped, 17 failure, 2 in_progress, 2 cancelled",
    "17 falhas: 6 Teams Commit Notification (locator), 4 Noteri Control Plane Fallback Probe, 2 Self-Hosted Runner Governance Guard, 5 isoladas",
    "runner reqsys-pc-a230g7s9-final: falha em 'Validate governed DEV base capability'; DESKTOP-PDQK954: sucesso no mesmo run",
    "runtime pytest local: 176 passed, 6 skipped",
    "ajuda oficial GenTeam: sem webhook/MCP próprio; API key exige plano pago ou saldo no Free; agendamentos mínimos horários e cobrados como resposta",
    "GitHub conectado em 2026-12-31T02:04Z; leitura de issues e PRs confirmada",
    "93 issues abertas; 58 sem atualização desde 2026-12-01; rótulos: orchestrator:auto 9, satellite:defer-nonprod 9, scope:prod-only 7, gap_fix 5, human-gate:prod 3",
    "15 PRs abertos, 8 draft, o mais antigo 2026-11-11; #3163 (tolerância NONPROD 23/11–23/12) aberto após o prazo",
    "issue #2528 documenta duplo dispatch de comando idêntico no mesmo SHA gerando dois E2E físicos",
    "issue #1705 (gateway allowlisted) com 847 comentários; #3063 falhas Teams desde 2026-10-22; #1420 bloqueio humano OCR"
  ],
  "testes_executados": [
    "pytest runtime/: 176 passed, 6 skipped (cópia local, sem Redis real)",
    "Análise de grafo de workflow_run: nenhum ciclo direto; profundidade máxima 6",
    "Leitura da API pública do GitHub: commits/main, runs, jobs",
    "git ls-remote + clone raso dos dois repositórios"
  ],
  "testes_pendentes": [
    "Positivo: demanda válida gera exatamente um resultado completo",
    "Negativo: evento inválido rejeitado; replay não duplica",
    "Regressão: suíte runtime/ e agent_increment_gate",
    "Interrupção/retomada: lease expira (60s) e job recuperado sem perda",
    "Queda do Redis: persistência antes do aceite preservada",
    "Três ciclos consecutivos no mesmo SHA com efeito único",
    "Comprovação no destino: readback com mesmo SHA e correlation_id"
  ],
  "proxima_acao": "Conectar o conector GitHub em modo leitura e decidir entre automação sob demanda ou agendamento horário; antes de ativar, comprovar limite de gasto (hard stop) para manter R$ 0."
}
```
