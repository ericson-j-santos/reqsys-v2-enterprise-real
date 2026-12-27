# Consolidadores do Estado Único (#663) — Requisitos

## Objetivo

Corrigir o consumidor dos consolidadores do Estado Único (PR #1154), que perde
downloads de artifacts entre runs e publica saúde divergente da fonte primária,
restaurando a rastreabilidade entre o Health Validator (fonte primária) e os
relatórios consolidados.

## Defeitos

1. O `download-artifact` dos consolidadores não informa `run-id`/`github-token`,
   então artifacts de runs anteriores não são encontrados (`Artifact not found`)
   e o consolidador recorre a relatórios históricos.
2. Com relatórios históricos, o consolidador publica saúde green/65 com
   `public_runtime_ready=true`, enquanto a fonte primária (Health Validator,
   workflow 301198850) reporta red — o Estado Único permanece
   `EVIDENCE_INCOMPLETE` com sinal público falso.
3. Defeito irmão (P1): o inventário `required-checks-materialization` lia apenas
   a primeira página de check-runs (100); contextos além da primeira página
   eram dados como ausentes.

## Requisitos

1. O transporte da evidência do Health Validator deve ser autenticado e
   endereçado por run/artifact ID, conferindo o digest `sha256` do artefato
   contra o metadata antes de qualquer uso.
2. Fonte histórica não prova prontidão atual: com a fonte primária red, o
   consolidador deve publicar `public_runtime_ready=false`.
3. A materialização de required-checks deve paginar a API de check-runs até o
   fim (80/80 contextos no replay de referência), sem presumir a primeira página.
4. Os reparos são os pacotes custodiados no CAS (v4: transporte da fonte;
   v1: paginação de required-checks), reaplicados byte a byte sobre a main
   vigente `8cce6e0`, na ordem provenance v3 → transport v4 → required-checks v1.
5. Nenhum deploy, segredo novo, permissão adicional ou alteração de ambiente
   pode ser introduzido; merge somente com CI verde no head e autorização
   nomeada de Bi.

## Critérios de aceite

- Reaplicação byte a byte conferida por Validator independente em checkout
  próprio: 19/19 arquivos idênticos ao candidato validado, pós-imagens v1
  15/15 idênticas ao manifesto do pacote.
- Gates do pacote verdes no checkout do Validator, com a fixture real do
  artefato 17580363006 (sha256 conferido): v1 21/21 testes + contrato 4/4;
  v4 regressões 6/6, transporte 16/16, controles 13/13 — incluindo
  `test_actual_current_source` com fonte red e `public_runtime_ready=false`.
- `READY_FOR_PR=true` emitido pelo Validator independente (25/12/2026).
- Admissão governada assinada por Bi na issue #663 (comentário 8064344461;
  recibo 8064378314; chave de idempotência
  `reqsys663:admission:8cce6e05:20261225`).
- CI da PR #3186 verde no head vigente antes de qualquer decisão de merge.

## Como acompanhar esta feature

- **Métrica:** runs dos workflows `runtime-validation-consolidator` e
  `required-checks-materialization-inventory` concluindo com a fonte primária
  consumida por run/artifact ID e inventário de required-checks completo.
- **Sucesso:** consolidador publica saúde idêntica à do Health Validator no
  mesmo ciclo (sem `public_runtime_ready=true` com fonte red); linha de base:
  divergência green/65 × red/56 registrada no defeito.
- **Risco:** regressão silenciosa para consumo de relatório histórico ou
  paginação parcial sem erro explícito.
- **Chamar humano:** qualquer publicação de saúde divergente da fonte primária
  no mesmo ciclo, ou falha de digest do artefato.
- **Frequência/duração:** a cada run dos dois workflows, por 14 dias após o merge.
