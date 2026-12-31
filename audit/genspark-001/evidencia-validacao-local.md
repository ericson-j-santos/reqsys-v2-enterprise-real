# Validação local — GENSPARK-001 (entrega E)

**Onde rodou:** cópia local do agente, sem rede, sem commit, sem workflow.
**Data:** 2026-12-31 (UTC).

## O que foi entregue

- `genspark_001_auditor.py` — integração parametrizável de custo zero: monta o evento no contrato `TodoEvent v1`, calcula `idempotency_key = SHA-256(projeto|tipo|external_id)`, abre reserva (lease) de 60 s no ledger SQLite local e devolve o efeito (`criado`, `atualizado`, `retomado`, `replay_sem_escrita`, `ocupado`).
- `test_genspark_001_auditor.py` — 9 testes cobrindo os casos positivos, negativos, regressão, interrupção/retomada e três ciclos.

## Resultado da execução

`pytest -q` → **9 passed em 0,06 s**.

| Teste | O que prova |
|---|---|
| `test_demanda_nova_cria_item` | demanda nova cria 1 item e 1 evento |
| `test_replay_mesmo_event_id_nao_cria_nada` | mesmo `event_id` não gera efeito novo (replay sem escrita) |
| `test_novo_event_id_mesma_chave_atualiza_mesmo_item` | novo `event_id`, mesma `idempotency_key` → 1 item, 2 eventos |
| `test_nova_revisao_exige_nova_validacao` | novo SHA gera nova chave e novo item |
| `test_evento_invalido_rejeitado` | campo faltando e `CONCLUÍDO` sem evidência são recusados |
| `test_conflito_mesmo_event_id_conteudo_diferente` | mesmo `event_id` com conteúdo diferente → conflito (409) |
| `test_lease_ocupado_e_retomada_apos_expiracao` | lease ativo bloqueia outra sessão; lease expirado retoma sem perda |
| `test_tres_ciclos_consecutivos_efeito_unico` | 3 ciclos no mesmo SHA → 1 item, 3 eventos, tentativas = 2 |
| `test_conclusao_exige_evidencia` | `CONCLUÍDO` só com evidência registrada |

## Limites (honestidade do teste)

- Rodei só o núcleo local; não executei nada no repositório do ReqSys nem em GitHub Actions.
- O ledger SQLite é uma simulação local — a fila real do ReqSys é Redis Streams (`runtime/`).
- O teste de interrupção cobre o lease expirado por tempo (1000 → 1065 s), não um kill real de processo.
- A prova no destino (comentário de issue com SHA e `correlation_id`) continua pendente de autorização, como proposto na entrega E do relatório.
