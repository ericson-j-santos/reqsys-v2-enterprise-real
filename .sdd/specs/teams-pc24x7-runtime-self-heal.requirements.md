# Teams PC24x7 runtime self-heal — requisitos

## Contexto

O bootstrap S2S da Central IA/Teams DEV exige que o runtime público PC24x7 execute exatamente o SHA do workflow. A validação fail-closed já existe, mas uma divergência de SHA interrompe o fluxo sem tentar reconciliar o checkout persistente que alimenta o runtime.

## Critérios de aceite

1. A reconciliação executa somente no host `DESKTOP-PDQK954`, ambiente DEV e projeto Compose `wt-pc24x7-piloto`.
2. O runtime é descoberto pela API DEV publicada na porta 8210 e pelos labels reais do Docker Compose; caminhos arbitrários não são aceitos.
3. O checkout persistente precisa apontar para `ericson-j-santos/reqsys-v2-enterprise-real` e não pode possuir alterações rastreadas locais.
4. O SHA esperado precisa pertencer ao histórico atual de `origin/main`.
5. A atualização local aceita somente `git merge --ff-only`; reset forçado, force-push e rebase não fazem parte da solução.
6. Arquivos locais não rastreados, inclusive o override administrativo DEV, são preservados.
7. O segredo existente do Teams Bot é recuperado do Azure Key Vault via identidade OIDC já governada e nunca é incluído em evidência, log sanitizado ou repositório.
8. A recriação reutiliza `recreate_cofre_dev_pc24x7.py`, o override administrativo observado no runtime e `config/pc24x7-teams-bot-runtime.override.yml`.
9. Somente a API DEV é recriada; HML/STG/PROD não são tocados.
10. A reconciliação só conclui quando `/api/runtime/build-info` reportar exatamente o SHA esperado e `/api/runtime/health` responder com sucesso.
11. O workflow `pc24x7-teams-token-bootstrap.yml` executa a reconciliação em um job dedicado antes de validar/provisionar o token S2S em outro job self-hosted.
12. Falha na reconciliação bloqueia o bootstrap antes da mutação do token.
13. A ausência de `VAULT_API_TOKEN` bloqueia o job de bootstrap de forma fail-closed, sem alterar para falha o resultado já concluído do job de reconciliação.
14. A execução publica artifact sanitizado da reconciliação com correlation_id, SHA anterior/final e estado do runtime, sem valores sensíveis, antes de iniciar o bootstrap.
15. O job de confirmação final consome exclusivamente o output sanitizado do job de bootstrap.
16. O workflow self-hosted precisa permanecer explicitamente allowlisted em `.github/self-hosted-runner-policy.json`, coberto pelo ADR-046 e pelo teste de governança do repositório.
17. O job de bootstrap cria seu diretório de artifacts no checkout limpo antes de resolver e gravar o locator assinado.

18. A descoberta da API distingue ausente (`public_api_container_missing`) de ambíguo (`public_api_container_ambiguous`), com contagens running/stopped sanitizadas no evidence (sem IDs/caminhos). Exatamente um candidato parado só é iniciado após provar identidade por labels project/service/`working_dir`/`config_files`, overrides admin/public ou siblings e binding configurado `8000->8210` via `HostConfig.PortBindings`, com releitura de running e binding real após o start. Identidade não provada ou ambiguidade falha fechado sem mutação; start tentado é refletido em `mutation_state`/`start_attempted`.

## Incremento 2026-12-21 — runtime parado, diagnóstico de locator e evidência de deploy/entrega

### Defeito
- Bootstrap Teams falhou `public_api_container_cardinality` sem mutação (run `50789469633`): o reconcile só listava containers em execução, então container `api` parado virava cardinalidade 0 indistinguível de ausente/ambíguo.
- Readiness falhou `SIGNED_LOCATOR_BLOCKED: no_valid_fresh_signed_locator` (run `50778861131`) sem distinguir expirado, assinatura inválida ou contrato inválido.
- Deploy DEV falhou `SESSION_LAUNCH_FAILED` (run `50842135619`) descartando a causa do `session_launcher.py`, sem artifact/probes.
- Entrega Teams sem recibo distinguível: sucesso do envio não provava `message_id`.

### Esperado
- Candidato único parado, com identidade completa provada, é iniciado e relido; ausência/ambiguidade/identidade não provada falha fechado com código nomeado e evidência sanitizada por contagens.
- Supervisor descobre `api`/`frontend`/`nginx` por labels Compose do projeto canônico e só inicia após provar os três.
- Locator mantém `no_valid_fresh_signed_locator` como código principal e emite diagnóstico sanitizado por causa.
- Deploy e notificação persistem evidência sanitizada mesmo em falha; entrega só é declarada com `message_id`.

### Observado
- 127 testes locais verdes nos arquivos afetados antes da publicação; CI do PR é a validação independente.
- Estado físico do host (parado × ausente × duplicado) não foi provado pela evidência antiga; a correção passa a registrar contagens para provar no destino.

### Critérios de aceite
1. Nenhum container é iniciado sem identidade completa provada (labels, `working_dir`, overrides/siblings, binding configurado) e releitura após start.
2. Evidência nunca contém IDs, caminhos, URL, payload, tópico, token ou stderr cru.
3. Fail-closed preservado: ambiguidade, ausência e locator inválido/expirado continuam bloqueando sem mutação indevida.
4. `delivery_state=provider_accepted` somente com sucesso + HTTP 2xx + `message_id`; sem isso, `unverified`.
5. Aceite operacional exige prova no destino após merge autorizado: Bootstrap verde, locator fresco no Readiness e recibo de entrega; CI verde sozinho não é aceite.

### Testes
- `tests/test_reconcile_pc24x7_teams_dev_runtime.py`
- `tests/test_pc24x7_dev_runtime_supervisor.py`
- `tests/test_pc24x7_dev_public_locator.py`
- `tests/test_noteri_study_mode_dev_reconcile.py`
- `tests/test_teams_commit_notification_fallback_contract.py`
- `tests/test_teams_recipient_policy_issue_reconciliation_contract.py`

### Rollback
- Reverter o commit do PR restaura descoberta somente-running e evidência anterior; nenhum dado é migrado e nenhum segredo é rotacionado. Container iniciado pelo self-heal pode ser parado manualmente no host; rollback não exige tocar produção.

### Limites
- Somente DEV/PC24x7, custo adicional R$ 0,00, sem Docker novo, sem merge/deploy/rerun mutante sem autorização nomeada.
- Não prova, por si só, runtime físico nem entrega Teams: isso depende da execução governada pós-merge com recibo.
