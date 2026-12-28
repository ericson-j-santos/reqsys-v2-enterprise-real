#!/usr/bin/env node
/**
 * Prova cloud do locator DEV assinado — mesmo contrato, executor parâmetro.
 *
 * Gera um par Ed25519 efêmero no runner hospedado, assina o MESMO envelope
 * v1/payload do locator físico (com vínculo cloud dentro da parte assinada)
 * e verifica pelo MESMO `classifyEnvelope` do resolver físico. Sem fork de
 * validação, sem segredo provisionado, custo adicional R$ 0,00.
 *
 * Isto NÃO é prova física e NÃO é fallback: consumidores Teams/TODO/IAM
 * continuam exigindo o locator físico pinado (a chave cloud efêmera é
 * rejeitada por ele). Aceite físico segue exigindo o executor pc24x7-954.
 */
import { createHash, generateKeyPairSync, sign } from "node:crypto";
import { writeFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

import {
  PUBLIC_KEY_B64,
  allowedRuntimeUrl,
  classifyEnvelope,
} from "./resolve_pc24x7_dev_locator.mjs";

export const REQUIRED_ENDPOINTS = [
  "/api/health",
  "/api/runtime/health",
  "/api/runtime/readiness",
  "/api/runtime/build-info",
];
const BUILD_SHA_RE = /^[0-9a-f]{40}$/;
const RUN_ID_RE = /^[A-Za-z0-9_-]{1,64}$/;

export class CloudLocatorError extends Error {
  constructor(code) {
    super(code);
    this.name = "CloudLocatorError";
    this.code = code;
  }
}

function fail(code) {
  throw new CloudLocatorError(code);
}

export function buildCloudPayload({
  baseUrl,
  buildSha,
  nowEpoch = Math.floor(Date.now() / 1000),
  ttlSeconds = 300,
  runId = null,
} = {}) {
  const normalized = typeof baseUrl === "string" ? baseUrl.replace(/\/$/, "") : "";
  if (!allowedRuntimeUrl(normalized)) fail("cloud_locator_url_not_allowed");
  if (typeof buildSha !== "string" || !BUILD_SHA_RE.test(buildSha)) {
    fail("cloud_locator_build_sha_invalid");
  }
  if (!Number.isInteger(ttlSeconds) || ttlSeconds < 60 || ttlSeconds > 900) {
    fail("cloud_locator_ttl_out_of_range");
  }
  if (runId !== null && (typeof runId !== "string" || !RUN_ID_RE.test(runId))) {
    fail("cloud_locator_run_id_invalid");
  }
  return {
    environment: "dev",
    executor: "cloud",
    proof_scope: "cloud_only",
    physical_proof: false,
    build_sha: buildSha,
    ...(runId === null ? {} : { run_id: runId }),
    issued_at: nowEpoch,
    expires_at: nowEpoch + ttlSeconds,
    selected_url: normalized,
    urls: [normalized],
    runtime_contract: {
      version: "2.0.0",
      required_endpoints: [...REQUIRED_ENDPOINTS],
      static_frontend_required: true,
      vite_hmr_forbidden: true,
    },
  };
}

export function signEnvelope(payload, privateKey) {
  const payloadB64 = Buffer.from(JSON.stringify(payload), "utf8").toString("base64");
  return JSON.stringify({
    v: 1,
    payload_b64: payloadB64,
    signature_b64: sign(null, Buffer.from(payloadB64, "ascii"), privateKey).toString("base64"),
  });
}

/**
 * Verifica pelo mesmo gate do locator físico e, só depois da assinatura
 * válida, confere o vínculo cloud assinado. Retorna status no mesmo
 * vocabulário do resolver: valid | expired | invalid_signature |
 * invalid_contract.
 */
export function verifyCloudEnvelope(
  rawMessage,
  { publicKeyB64, nowEpoch = Math.floor(Date.now() / 1000), expectedBuildSha = null } = {},
) {
  const classified = classifyEnvelope(rawMessage, { publicKeyB64, nowEpoch });
  if (classified.status !== "valid") return { status: classified.status };

  let payload;
  try {
    payload = JSON.parse(
      Buffer.from(JSON.parse(rawMessage).payload_b64, "base64").toString("utf8"),
    );
  } catch {
    return { status: "invalid_contract" };
  }
  const bindingInvalid =
    payload?.executor !== "cloud" ||
    payload?.proof_scope !== "cloud_only" ||
    payload?.physical_proof !== false ||
    typeof payload?.build_sha !== "string" ||
    !BUILD_SHA_RE.test(payload.build_sha) ||
    (expectedBuildSha !== null && payload.build_sha !== expectedBuildSha) ||
    (payload?.run_id !== undefined &&
      (typeof payload.run_id !== "string" || !RUN_ID_RE.test(payload.run_id)));
  if (bindingInvalid) return { status: "invalid_contract" };

  return {
    status: "valid",
    payload: classified.payload,
    binding: {
      executor: "cloud",
      proof_scope: "cloud_only",
      physical_proof: false,
      build_sha: payload.build_sha,
      run_id: payload.run_id ?? null,
    },
  };
}

/**
 * Prova o endereço de verdade: quatro endpoints do contrato, sem redirect,
 * HTTP 200 e build_sha idêntico ao assinado. Qualquer divergência bloqueia.
 */
export async function probeCloudRuntime(baseUrl, expectedBuildSha, fetchImpl = fetch) {
  const normalized = typeof baseUrl === "string" ? baseUrl.replace(/\/$/, "") : "";
  if (!allowedRuntimeUrl(normalized)) fail("cloud_locator_url_not_allowed");
  if (typeof expectedBuildSha !== "string" || !BUILD_SHA_RE.test(expectedBuildSha)) {
    fail("cloud_locator_build_sha_invalid");
  }
  let buildShaMatched = false;
  for (const endpoint of REQUIRED_ENDPOINTS) {
    let response;
    try {
      response = await fetchImpl(normalized + endpoint, {
        cache: "no-store",
        redirect: "error",
        signal: AbortSignal.timeout(10000),
        headers: { Accept: "application/json" },
      });
    } catch {
      fail("cloud_locator_probe_transport_error");
    }
    if (response.status !== 200) fail("cloud_locator_probe_http_error");
    if (endpoint === "/api/runtime/build-info") {
      let body;
      try {
        body = await response.json();
      } catch {
        fail("cloud_locator_probe_build_info_invalid");
      }
      const observed = body?.build_sha ?? body?.data?.build_sha;
      if (observed !== expectedBuildSha) fail("cloud_locator_probe_build_sha_mismatch");
      buildShaMatched = true;
    }
  }
  return {
    performed: true,
    endpoint_count: REQUIRED_ENDPOINTS.length,
    endpoints_ok: REQUIRED_ENDPOINTS.length,
    build_sha_matched: buildShaMatched,
  };
}

export async function runCloudProof({
  baseUrl,
  buildSha,
  ttlSeconds = 300,
  runId = null,
  probe = false,
  nowEpoch = Math.floor(Date.now() / 1000),
  fetchImpl = fetch,
} = {}) {
  const payload = buildCloudPayload({ baseUrl, buildSha, nowEpoch, ttlSeconds, runId });
  // Chave efêmera: nasce e morre neste processo; nunca escrita/logada.
  const { publicKey, privateKey } = generateKeyPairSync("ed25519");
  const publicKeyB64 = publicKey
    .export({ type: "spki", format: "der" })
    .subarray(-32)
    .toString("base64");
  const envelope = signEnvelope(payload, privateKey);

  const verified = verifyCloudEnvelope(envelope, {
    publicKeyB64,
    nowEpoch,
    expectedBuildSha: buildSha,
  });
  if (verified.status !== "valid") fail(`cloud_locator_${verified.status}`);

  // Controle negativo: o gate físico pinado tem de rejeitar a prova cloud.
  const physicalGate = classifyEnvelope(envelope, { nowEpoch });
  if (physicalGate.status === "valid") fail("cloud_locator_physical_gate_accepted_cloud");

  const probeResult = probe
    ? await probeCloudRuntime(payload.selected_url, buildSha, fetchImpl)
    : { performed: false, endpoint_count: 0, endpoints_ok: 0, build_sha_matched: false };

  return {
    schema_version: "1.0.0",
    contract: "reqsys-cloud-dev-signed-locator-proof",
    status: "resolved",
    environment: "dev",
    executor: "cloud",
    proof_scope: "cloud_only",
    physical_proof: false,
    build_sha: buildSha,
    run_id: runId,
    base_url: payload.selected_url,
    issued_at: payload.issued_at,
    expires_at: payload.expires_at,
    remaining_ttl_seconds: Math.max(0, payload.expires_at - nowEpoch),
    public_key_b64: publicKeyB64,
    envelope_sha256: createHash("sha256").update(envelope, "utf8").digest("hex"),
    signature_verified: true,
    physical_key_rejected: true,
    address_reachability_proven: probeResult.performed,
    probe: probeResult,
    additional_cost_brl: 0,
    production_touched: false,
    secrets_read: false,
    private_key_exported: false,
  };
}

function selfTest() {
  const now = 2_000_000_000;
  const buildSha = "a".repeat(40);
  const { publicKey, privateKey } = generateKeyPairSync("ed25519");
  const publicKeyB64 = publicKey
    .export({ type: "spki", format: "der" })
    .subarray(-32)
    .toString("base64");
  const payload = buildCloudPayload({
    baseUrl: "https://cloud-proof-example.trycloudflare.com",
    buildSha,
    nowEpoch: now,
    ttlSeconds: 300,
    runId: "self-test",
  });
  const envelope = signEnvelope(payload, privateKey);
  const check = (raw, options = {}) =>
    verifyCloudEnvelope(raw, { publicKeyB64, nowEpoch: now, ...options }).status;

  if (check(envelope, { expectedBuildSha: buildSha }) !== "valid") {
    fail("self_test_valid_cloud_envelope_rejected");
  }
  // Gate físico pinado rejeita a prova cloud (sem fallback silencioso).
  if (classifyEnvelope(envelope, { nowEpoch: now }).status === "valid") {
    fail("self_test_physical_gate_accepted_cloud");
  }
  if (PUBLIC_KEY_B64 === publicKeyB64) fail("self_test_ephemeral_key_collides_with_pinned");
  // Expirado, adulterado, host fora da allowlist, SHA divergente.
  const expired = signEnvelope({ ...payload, issued_at: now - 400, expires_at: now - 1 }, privateKey);
  if (check(expired) !== "expired") fail("self_test_expired_cloud_envelope_accepted");
  const tampered = JSON.parse(envelope);
  tampered.payload_b64 = Buffer.from('{"environment":"dev"}').toString("base64");
  if (check(JSON.stringify(tampered)) !== "invalid_signature") {
    fail("self_test_tampered_cloud_envelope_accepted");
  }
  const wrongHost = signEnvelope(
    { ...payload, selected_url: "https://example.invalid", urls: ["https://example.invalid"] },
    privateKey,
  );
  if (check(wrongHost) !== "invalid_contract") fail("self_test_wrong_host_accepted");
  if (check(envelope, { expectedBuildSha: "b".repeat(40) }) !== "invalid_contract") {
    fail("self_test_build_sha_mismatch_accepted");
  }
  // Payload físico (sem vínculo cloud) não passa no modo cloud.
  const physicalPayload = { ...payload };
  delete physicalPayload.executor;
  delete physicalPayload.proof_scope;
  delete physicalPayload.physical_proof;
  delete physicalPayload.build_sha;
  if (check(signEnvelope(physicalPayload, privateKey)) !== "invalid_contract") {
    fail("self_test_physical_payload_accepted_as_cloud");
  }
  // TTL e entradas inválidas bloqueiam antes de assinar.
  for (const bad of [
    { baseUrl: "https://example.invalid", buildSha, nowEpoch: now },
    { baseUrl: payload.selected_url, buildSha: "curto", nowEpoch: now },
    { baseUrl: payload.selected_url, buildSha, nowEpoch: now, ttlSeconds: 901 },
    { baseUrl: payload.selected_url, buildSha, nowEpoch: now, ttlSeconds: 59 },
  ]) {
    let blocked = false;
    try {
      buildCloudPayload(bad);
    } catch {
      blocked = true;
    }
    if (!blocked) fail("self_test_invalid_input_accepted");
  }
  process.stdout.write(JSON.stringify({ self_test: true, physical_proof: false }) + "\n");
}

function args(argv) {
  const parsed = { probe: false, ttlSeconds: 300, runId: null, output: "" };
  for (let index = 0; index < argv.length; index += 1) {
    const item = argv[index];
    if (item === "--self-test") parsed.selfTest = true;
    else if (item === "--probe") parsed.probe = true;
    else if (item === "--base-url") parsed.baseUrl = argv[++index] || "";
    else if (item === "--build-sha") parsed.buildSha = argv[++index] || "";
    else if (item === "--run-id") parsed.runId = argv[++index] || "";
    else if (item === "--output") parsed.output = argv[++index] || "";
    else if (item === "--ttl-seconds") parsed.ttlSeconds = Number(argv[++index]);
    else fail("cloud_locator_unknown_argument");
  }
  return parsed;
}

async function main() {
  const input = args(process.argv.slice(2));
  if (input.selfTest) {
    selfTest();
    return;
  }
  if (!input.baseUrl || !input.buildSha) fail("cloud_locator_arguments_missing");
  const evidence = await runCloudProof(input);
  const raw = JSON.stringify(evidence, null, 2) + "\n";
  if (input.output) writeFileSync(input.output, raw, "utf8");
  process.stdout.write(raw);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch((error) => {
    // Erro sanitizado: só o código, sem URL/payload/segredo.
    const code = error instanceof CloudLocatorError ? error.code : "cloud_locator_blocked";
    process.stderr.write(`CLOUD_LOCATOR_BLOCKED: ${code}\n`);
    process.exitCode = 2;
  });
}
