#!/usr/bin/env node
/**
 * Resolve o Quick Tunnel DEV vigente a partir do locator público assinado.
 *
 * Sem segredo: tópico e chave pública são, por contrato, material público.
 * Falha fechado para assinatura inválida, payload expirado, ambiente divergente
 * ou URL fora de https://*.trycloudflare.com.
 */
import { appendFileSync, writeFileSync } from "node:fs";
import {
  createPublicKey,
  generateKeyPairSync,
  sign,
  verify,
} from "node:crypto";
import { pathToFileURL } from "node:url";

export const TOPIC = "reqsys-dev-locator-1651e9182d6e1c939fa6672c1248c9d532716fe7";
export const PUBLIC_KEY_B64 = "Ox1kIxgrkNTG96NI69Obi/W+ZiZz2jxw3DLCQMvwMcM=";
export const TITLE = "reqsys-dev-locator";
export const ENDPOINT = `https://ntfy.sh/${TOPIC}/json?poll=1&since=1h`;
const ED25519_SPKI_PREFIX = Buffer.from("302a300506032b6570032100", "hex");

function b64(value) {
  return Buffer.from(value, "base64");
}

function rawPublicKey(publicKeyB64) {
  const raw = b64(publicKeyB64);
  if (raw.length !== 32) {
    throw new Error("locator_public_key_invalid_length");
  }
  return createPublicKey({
    key: Buffer.concat([ED25519_SPKI_PREFIX, raw]),
    format: "der",
    type: "spki",
  });
}

export function allowedRuntimeUrl(value) {
  try {
    const parsed = new URL(value);
    return (
      parsed.protocol === "https:" &&
      parsed.hostname.endsWith(".trycloudflare.com") &&
      parsed.username === "" &&
      parsed.password === "" &&
      parsed.port === ""
    );
  } catch {
    return false;
  }
}

export class LocatorResolutionError extends Error {
  constructor(code, diagnostic) {
    super(code);
    this.name = "LocatorResolutionError";
    this.code = code;
    // Diagnóstico sanitizado: contagens/categoria/status, sem URL/payload/tópico.
    this.diagnostic = diagnostic;
  }
}

function diagnosticFor(reason, counts = {}, httpStatus = null) {
  return {
    schema_version: "1.0.0",
    contract: "reqsys-pc24x7-dev-signed-locator-diagnostic",
    status: "blocked",
    environment: "dev",
    error_code: "no_valid_fresh_signed_locator",
    reason,
    message_count: counts.message_count ?? 0,
    expired_count: counts.expired_count ?? 0,
    invalid_signature_count: counts.invalid_signature_count ?? 0,
    invalid_contract_count: counts.invalid_contract_count ?? 0,
    http_status: httpStatus,
    production_touched: false,
    secrets_read: false,
  };
}

/**
 * Classifica um envelope sem expor payload/URL:
 * valid | expired | invalid_signature | invalid_contract.
 */
export function classifyEnvelope(
  rawMessage,
  { publicKeyB64 = PUBLIC_KEY_B64, nowEpoch = Math.floor(Date.now() / 1000) } = {},
) {
  let envelope;
  try {
    envelope = JSON.parse(rawMessage);
  } catch {
    return { status: "invalid_contract" };
  }
  if (
    envelope?.v !== 1 ||
    typeof envelope.payload_b64 !== "string" ||
    typeof envelope.signature_b64 !== "string"
  ) {
    return { status: "invalid_contract" };
  }

  let verified = false;
  try {
    verified = verify(
      null,
      Buffer.from(envelope.payload_b64, "ascii"),
      rawPublicKey(publicKeyB64),
      b64(envelope.signature_b64),
    );
  } catch {
    return { status: "invalid_signature" };
  }
  if (!verified) return { status: "invalid_signature" };

  let payload;
  try {
    payload = JSON.parse(b64(envelope.payload_b64).toString("utf8"));
  } catch {
    return { status: "invalid_contract" };
  }

  const contractInvalid =
    payload?.environment !== "dev" ||
    !Number.isInteger(payload.issued_at) ||
    !Number.isInteger(payload.expires_at) ||
    payload.issued_at > nowEpoch + 60 ||
    payload.expires_at - payload.issued_at > 900 ||
    payload.expires_at <= payload.issued_at ||
    !Array.isArray(payload.urls) ||
    payload.urls.length === 0 ||
    !payload.urls.includes(payload.selected_url) ||
    payload?.runtime_contract?.version !== "2.0.0" ||
    payload?.runtime_contract?.static_frontend_required !== true ||
    payload?.runtime_contract?.vite_hmr_forbidden !== true ||
    !Array.isArray(payload?.runtime_contract?.required_endpoints) ||
    !["/api/health", "/api/runtime/health", "/api/runtime/readiness", "/api/runtime/build-info"].every(
      (endpoint) => payload.runtime_contract.required_endpoints.includes(endpoint),
    ) ||
    !allowedRuntimeUrl(payload.selected_url) ||
    !payload.urls.every(allowedRuntimeUrl);
  if (contractInvalid) return { status: "invalid_contract" };
  if (payload.expires_at <= nowEpoch) return { status: "expired" };

  return {
    status: "valid",
    payload: {
      environment: "dev",
      issued_at: payload.issued_at,
      expires_at: payload.expires_at,
      selected_url: payload.selected_url.replace(/\/$/, ""),
      urls: [...new Set(payload.urls.map((item) => item.replace(/\/$/, "")))],
      runtime_contract: {
        version: payload.runtime_contract.version,
        required_endpoints: [...payload.runtime_contract.required_endpoints],
        static_frontend_required: true,
        vite_hmr_forbidden: true,
      },
    },
  };
}

export function verifyEnvelope(rawMessage, options = {}) {
  const classified = classifyEnvelope(rawMessage, options);
  return classified.status === "valid" ? classified.payload : null;
}

export function resolveRowsDetailed(text, options = {}) {
  const messages = [];
  for (const line of text.split(/\r?\n/).filter(Boolean)) {
    try {
      const item = JSON.parse(line);
      // Mensagens com título divergente são ignoradas por contrato; se só
      // houver essas, o diagnóstico é no_messages (não invalid_contract).
      if (item?.event === "message" && item?.title === TITLE && typeof item.message === "string") {
        messages.push(item);
      }
    } catch {
      // Linha inválida não pode invalidar uma mensagem posterior assinada.
    }
  }

  // Contagens sobre todas as mensagens da janela, em sucesso ou falha.
  const counts = {
    message_count: messages.length,
    expired_count: 0,
    invalid_signature_count: 0,
    invalid_contract_count: 0,
  };
  let newestStatus = null;
  let validPayload = null;
  for (const item of [...messages].reverse()) {
    const classified = classifyEnvelope(item.message, options);
    if (newestStatus === null) newestStatus = classified.status;
    if (classified.status === "valid") {
      if (validPayload === null) validPayload = classified.payload;
    } else if (classified.status === "expired") counts.expired_count += 1;
    else if (classified.status === "invalid_signature") counts.invalid_signature_count += 1;
    else counts.invalid_contract_count += 1;
  }
  if (validPayload !== null) return { payload: validPayload, counts };
  const reason =
    messages.length === 0
      ? "no_messages"
      : newestStatus === "expired"
        ? "locator_expired"
        : newestStatus;
  // Código principal preservado para consumidores existentes.
  throw new LocatorResolutionError(
    "no_valid_fresh_signed_locator",
    diagnosticFor(reason, counts),
  );
}

export function resolveRows(text, options = {}) {
  return resolveRowsDetailed(text, options).payload;
}

export async function resolveRemoteDetailed(options = {}) {
  let response;
  let text;
  try {
    response = await fetch(options.endpoint || ENDPOINT, {
      cache: "no-store",
      headers: { Accept: "application/x-ndjson,text/plain" },
    });
    if (response.ok) text = await response.text();
  } catch {
    throw new LocatorResolutionError(
      "no_valid_fresh_signed_locator",
      diagnosticFor("transport_error"),
    );
  }
  if (!response.ok) {
    throw new LocatorResolutionError(
      "no_valid_fresh_signed_locator",
      diagnosticFor("http_error", {}, response.status),
    );
  }
  const { payload, counts } = resolveRowsDetailed(text, options);
  return { payload, counts, httpStatus: response.status };
}

export async function resolveRemote(options = {}) {
  return (await resolveRemoteDetailed(options)).payload;
}

function envelopeForTest(payload, privateKey) {
  const payloadB64 = Buffer.from(
    JSON.stringify(payload),
    "utf8",
  ).toString("base64");
  return JSON.stringify({
    v: 1,
    payload_b64: payloadB64,
    signature_b64: sign(null, Buffer.from(payloadB64, "ascii"), privateKey).toString("base64"),
  });
}

function selfTest() {
  const { publicKey, privateKey } = generateKeyPairSync("ed25519");
  const der = publicKey.export({ type: "spki", format: "der" });
  const publicKeyB64 = der.subarray(-32).toString("base64");
  const now = 2_000_000_000;
  const validPayload = {
    environment: "dev",
    issued_at: now - 10,
    expires_at: now + 300,
    selected_url: "https://valid-example.trycloudflare.com",
    urls: ["https://valid-example.trycloudflare.com"],
    runtime_contract: {
      version: "2.0.0",
      required_endpoints: ["/api/health", "/api/runtime/health", "/api/runtime/readiness", "/api/runtime/build-info"],
      static_frontend_required: true,
      vite_hmr_forbidden: true,
    },
  };

  const good = verifyEnvelope(envelopeForTest(validPayload, privateKey), {
    publicKeyB64,
    nowEpoch: now,
  });
  if (!good || good.selected_url !== validPayload.selected_url) {
    throw new Error("self_test_valid_signature_failed");
  }

  const expired = { ...validPayload, expires_at: now - 1 };
  if (verifyEnvelope(envelopeForTest(expired, privateKey), { publicKeyB64, nowEpoch: now })) {
    throw new Error("self_test_expired_locator_accepted");
  }

  const legacyContract = { ...validPayload };
  delete legacyContract.runtime_contract;
  if (verifyEnvelope(envelopeForTest(legacyContract, privateKey), { publicKeyB64, nowEpoch: now })) {
    throw new Error("self_test_legacy_locator_accepted");
  }

  const wrongHost = {
    ...validPayload,
    selected_url: "https://example.invalid",
    urls: ["https://example.invalid"],
  };
  if (verifyEnvelope(envelopeForTest(wrongHost, privateKey), { publicKeyB64, nowEpoch: now })) {
    throw new Error("self_test_wrong_host_accepted");
  }

  const tampered = JSON.parse(envelopeForTest(validPayload, privateKey));
  tampered.payload_b64 = Buffer.from('{"environment":"dev"}').toString("base64");
  if (verifyEnvelope(JSON.stringify(tampered), { publicKeyB64, nowEpoch: now })) {
    throw new Error("self_test_invalid_signature_accepted");
  }

  const row = (message) =>
    JSON.stringify({ event: "message", title: TITLE, message });
  const diagnosticReason = (text) => {
    try {
      resolveRows(text, { publicKeyB64, nowEpoch: now });
    } catch (error) {
      if (error.message !== "no_valid_fresh_signed_locator") throw error;
      return error.diagnostic;
    }
    throw new Error("self_test_diagnostic_missing");
  };
  const otherTitle = JSON.stringify({
    event: "message",
    title: "outro-titulo",
    message: envelopeForTest(validPayload, privateKey),
  });
  if (diagnosticReason(otherTitle).reason !== "no_messages") {
    throw new Error("self_test_divergent_title_diagnostic_failed");
  }
  if (diagnosticReason("").reason !== "no_messages") {
    throw new Error("self_test_no_messages_diagnostic_failed");
  }
  const expiredDiagnostic = diagnosticReason(
    row(envelopeForTest(expired, privateKey)),
  );
  if (
    expiredDiagnostic.reason !== "locator_expired" ||
    expiredDiagnostic.expired_count !== 1 ||
    JSON.stringify(expiredDiagnostic).includes("trycloudflare")
  ) {
    throw new Error("self_test_expired_diagnostic_failed");
  }
  if (
    diagnosticReason(row(JSON.stringify(tampered))).reason !== "invalid_signature"
  ) {
    throw new Error("self_test_invalid_signature_diagnostic_failed");
  }
  if (
    diagnosticReason(row(envelopeForTest(legacyContract, privateKey))).reason !==
    "invalid_contract"
  ) {
    throw new Error("self_test_invalid_contract_diagnostic_failed");
  }

  process.stdout.write(JSON.stringify({ self_test: true }) + "\n");
}

function args(argv) {
  const parsed = { output: "", diagnosticOutput: "" };
  for (let index = 0; index < argv.length; index += 1) {
    const item = argv[index];
    if (item === "--self-test") parsed.selfTest = true;
    else if (item === "--output") parsed.output = argv[++index] || "";
    else if (item === "--diagnostic-output") parsed.diagnosticOutput = argv[++index] || "";
    else throw new Error(`unknown_argument:${item}`);
  }
  return parsed;
}

async function main() {
  const input = args(process.argv.slice(2));
  if (input.selfTest) {
    selfTest();
    return;
  }
  let result;
  let detailed;
  try {
    detailed = await resolveRemoteDetailed();
    result = detailed.payload;
  } catch (error) {
    if (input.diagnosticOutput) {
      const diagnostic =
        error?.diagnostic ||
        diagnosticFor("invalid_contract");
      writeFileSync(
        input.diagnosticOutput,
        JSON.stringify(diagnostic, null, 2) + "\n",
        "utf8",
      );
    }
    throw error;
  }
  if (input.diagnosticOutput) {
    writeFileSync(
      input.diagnosticOutput,
      JSON.stringify(
        {
          schema_version: "1.0.0",
          contract: "reqsys-pc24x7-dev-signed-locator-diagnostic",
          status: "resolved",
          environment: "dev",
          error_code: null,
          reason: "valid_fresh_signed_locator",
          message_count: detailed.counts.message_count,
          expired_count: detailed.counts.expired_count,
          invalid_signature_count: detailed.counts.invalid_signature_count,
          invalid_contract_count: detailed.counts.invalid_contract_count,
          http_status: detailed.httpStatus,
          production_touched: false,
          secrets_read: false,
        },
        null,
        2,
      ) + "\n",
      "utf8",
    );
  }
  const evidence = {
    schema_version: "1.0.0",
    contract: "reqsys-pc24x7-dev-signed-locator-resolution",
    ...result,
    locator_transport: "ntfy_signed_ed25519",
    signature_verified: true,
    rdc_required: false,
    production_touched: false,
    secrets_read: false,
  };
  const raw = JSON.stringify(evidence, null, 2) + "\n";
  if (input.output) writeFileSync(input.output, raw, "utf8");
  process.stdout.write(raw);
  if (process.env.GITHUB_OUTPUT) {
    appendFileSync(process.env.GITHUB_OUTPUT, `base_url=${result.selected_url}\n`);
    appendFileSync(process.env.GITHUB_OUTPUT, `frontend_url=${result.selected_url}\n`);
    appendFileSync(process.env.GITHUB_OUTPUT, `issued_at=${result.issued_at}\n`);
    appendFileSync(process.env.GITHUB_OUTPUT, `expires_at=${result.expires_at}\n`);
    appendFileSync(
      process.env.GITHUB_OUTPUT,
      `remaining_ttl_seconds=${Math.max(0, result.expires_at - Math.floor(Date.now() / 1000))}\n`,
    );
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch((error) => {
    process.stderr.write(`SIGNED_LOCATOR_BLOCKED: ${error.message}\n`);
    process.exitCode = 2;
  });
}
