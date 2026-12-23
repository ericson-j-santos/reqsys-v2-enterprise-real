# Locator cloud assinado para prova — mesmo contrato, executor parâmetro

## Contexto e autorização

Autorização de Bi em 21/12/2026: provar primeiro na nuvem e depois adaptar
para o físico, sem segunda solução concorrente. Frentes ligadas: Teams
(locator/readiness, PR #3176 mergeado), TODO Global (PR #3174 draft,
bloqueado por binding de segredo) e IAM-009 (mergeado na `main` em
`52e20a2`, homologação DEV pendente do runtime). Este incremento não altera
nenhuma dessas frentes; ele só prova o fluxo do locator em executor cloud.

## Defeito / próxima ação / próximo item / passo / incremento

- **Defeito:** sem locator assinado fresco do runtime físico, readiness
  Teams, preflight do TODO Global e probes de homologação do IAM-009 ficam
  bloqueados em `no_valid_fresh_signed_locator`, e não há como provar o
  fluxo (assinatura, TTL, contrato, probes, evidência) sem o host físico.
- **Próxima ação:** gerar, em runner hospedado (custo adicional R$ 0,00),
  um endereço cloud assinado equivalente e verificá-lo pelo mesmo resolver.
- **Próximo item:** após prova cloud, adaptar o mesmo fluxo ao executor
  físico `pc24x7-954` (locator físico continua exigido para aceite físico).
- **Passo:** especificação + implementação mínima em branch/PR draft, sem
  merge/deploy sem autorização nomeada.
- **Incremento:** `scripts/cloud_dev_locator_proof.mjs` + testes + esta spec.

## Contrato único (sem fork)

1. Mesmo envelope `v=1` (`payload_b64` + `signature_b64` Ed25519) e mesmo
   payload do locator físico: `environment=dev`, `issued_at`/`expires_at`
   com TTL de no máximo 900s, `selected_url` presente em `urls`, somente
   HTTPS `*.trycloudflare.com` sem credencial/porta, e
   `runtime_contract.version=2.0.0` com os quatro endpoints obrigatórios,
   `static_frontend_required=true` e `vite_hmr_forbidden=true`.
2. A verificação reutiliza `classifyEnvelope` de
   `scripts/resolve_pc24x7_dev_locator.mjs` — nenhuma lógica de validação
   duplicada. Executor é parâmetro, não uma segunda solução.
3. O payload cloud carrega, dentro da parte assinada, o vínculo de prova:
   `executor="cloud"`, `proof_scope="cloud_only"`,
   `physical_proof=false` e `build_sha` (40 hex) do commit provado.
   Payload sem esse vínculo (ex.: locator físico) é rejeitado no modo
   cloud; envelope cloud é rejeitado pela chave pública física pinada,
   porque a chave cloud é efêmera, gerada no runner e nunca persistida.
4. Nenhum segredo novo é provisionado: a chave privada efêmera nasce e
   morre no processo do runner, nunca é escrita em arquivo, log ou
   evidência. A evidência contém só material público/sanitizado (chave
   pública efêmera, hash do envelope, TTL, `build_sha`, contagens).
5. Fail-closed em tudo: URL fora da allowlist, SHA inválido, TTL fora de
   60–900s, assinatura inválida, envelope expirado, contrato divergente ou
   `build_sha` divergente bloqueiam com código sanitizado, sem ecoar URL,
   payload ou segredo.
6. `--probe` (opcional) prova o endereço de verdade: GET sem redirect nos
   quatro endpoints do contrato, HTTP 200 em todos e
   `build-info.build_sha` idêntico ao `build_sha` assinado. Sem `--probe`,
   a evidência declara `address_reachability_proven=false` — assinatura
   válida não é endereço alcançável.

## O que a prova cloud NÃO declara

- Não é prova física: `physical_proof=false` sempre; aceite no 954 exige
  locator físico, identidade/host/SHA provados no destino e recibo real.
- Não é fallback: consumidores Teams/TODO/IAM continuam resolvendo o
  locator físico pinado por padrão; nada aqui afrouxa esse gate.
- Não destrava sozinho o TODO Global (binding do token segue gate do
  PR #3174) nem homologa o IAM-009 (deploy DEV + matriz seguem gates
  próprios). Prova apenas locator + probes + evidência no executor cloud.
- Custo adicional R$ 0,00: runner hospedado + Quick Tunnel, sem serviço
  pago, sem segredo provisionado, sem deploy.

## Critérios de aceite

1. `--self-test` verde: envelope cloud válido aceito; expirado, adulterado,
   host fora da allowlist, payload físico sem vínculo cloud, `build_sha`
   divergente e TTL > 900s rejeitados; envelope cloud rejeitado pela chave
   física pinada.
2. CLI com endereço/SHA válidos emite evidência sanitizada com
   `executor="cloud"`, `physical_proof=false`, `signature_verified=true`,
   `physical_key_rejected=true`, sem chave privada/`payload_b64`/
   `signature_b64`.
3. CLI com host/SHA/TTL inválidos sai com código 2 e erro sanitizado, sem
   ecoar o valor rejeitado.
4. Probe com fetch simulado: 200 nos quatro endpoints + `build_sha` igual
   passa; divergência de SHA ou status não-200 bloqueia.
5. Testes em `backend/tests/test_cloud_signed_locator_proof.py` verdes no CI do PR
   draft (lane Backend Tests hospedada; em `tests/` na raiz nenhuma lane
   do PR executava o arquivo). CI verde é prova do fluxo cloud, não aceite físico nem merge.
