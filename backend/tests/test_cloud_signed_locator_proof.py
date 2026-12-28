"""Prova cloud do locator DEV: mesmo contrato, executor parâmetro.

Cloud verde não declara prova física nem destrava TODO Global/IAM-009;
só prova assinatura/TTL/contrato/probes/evidência no executor cloud.

Fica em backend/tests/ porque é a lane que o CI hospedado executa
(Backend Tests + Coverage roda `pytest tests/` com working-directory
backend); em tests/ na raiz nenhuma lane do PR executava este arquivo.
"""

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "cloud_dev_locator_proof.mjs"
REQUIREMENTS = ROOT / ".sdd" / "specs" / "cloud-signed-locator-proof.requirements.md"
SPEC = ROOT / ".sdd" / "specs" / "cloud-signed-locator-proof.spec.json"
BUILD_SHA = "a" * 40
BASE_URL = "https://cloud-proof-example.trycloudflare.com"


def run_cli(*args):
    return subprocess.run(
        ["node", str(SCRIPT), *args],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )


def test_cloud_locator_self_test_proves_negative_cases():
    result = run_cli("--self-test")
    assert result.returncode == 0, result.stderr
    assert '"self_test":true' in result.stdout.replace(" ", "")
    assert '"physical_proof":false' in result.stdout.replace(" ", "")


def test_cloud_locator_cli_emits_sanitized_cloud_only_evidence():
    result = run_cli("--base-url", BASE_URL, "--build-sha", BUILD_SHA, "--run-id", "12345")
    assert result.returncode == 0, result.stderr
    evidence = json.loads(result.stdout)
    assert evidence["contract"] == "reqsys-cloud-dev-signed-locator-proof"
    assert evidence["executor"] == "cloud"
    assert evidence["proof_scope"] == "cloud_only"
    assert evidence["physical_proof"] is False
    assert evidence["signature_verified"] is True
    assert evidence["physical_key_rejected"] is True
    assert evidence["build_sha"] == BUILD_SHA
    assert evidence["base_url"] == BASE_URL
    assert evidence["additional_cost_brl"] == 0
    assert evidence["production_touched"] is False
    assert evidence["secrets_read"] is False
    assert evidence["private_key_exported"] is False
    # Sem probe, endereço alcançável não é declarado.
    assert evidence["address_reachability_proven"] is False
    assert evidence["probe"]["performed"] is False
    assert 0 < evidence["remaining_ttl_seconds"] <= 900
    for forbidden in ("payload_b64", "signature_b64", "PRIVATE"):
        assert forbidden not in result.stdout


def test_cloud_locator_cli_fails_closed_without_echoing_rejected_values():
    cases = [
        ("--base-url", "https://example.invalid", "--build-sha", BUILD_SHA),
        ("--base-url", BASE_URL, "--build-sha", "curto"),
        ("--base-url", BASE_URL, "--build-sha", BUILD_SHA, "--ttl-seconds", "901"),
        ("--base-url", BASE_URL, "--build-sha", BUILD_SHA, "--ttl-seconds", "59"),
    ]
    for args in cases:
        result = run_cli(*args)
        assert result.returncode == 2, (args, result.stdout, result.stderr)
        assert "CLOUD_LOCATOR_BLOCKED:" in result.stderr
        assert "example.invalid" not in result.stderr
        assert "example.invalid" not in result.stdout
        assert BASE_URL not in result.stderr


def test_cloud_locator_probe_requires_endpoints_and_same_build_sha():
    node_input = (
        "import { probeCloudRuntime } from './scripts/cloud_dev_locator_proof.mjs';\n"
        f"const sha = '{BUILD_SHA}';\n"
        "const okFetch = async (url) => ({\n"
        "  status: 200,\n"
        "  json: async () => ({ build_sha: sha }),\n"
        "});\n"
        f"const ok = await probeCloudRuntime('{BASE_URL}', sha, okFetch);\n"
        "if (!ok.build_sha_matched || ok.endpoints_ok !== 4) throw new Error('probe_ok_failed');\n"
        "const wrongShaFetch = async () => ({\n"
        "  status: 200,\n"
        "  json: async () => ({ data: { build_sha: 'b'.repeat(40) } }),\n"
        "});\n"
        "let blocked = '';\n"
        f"try {{ await probeCloudRuntime('{BASE_URL}', sha, wrongShaFetch); }}"
        " catch (error) { blocked = error.code; }\n"
        "if (blocked !== 'cloud_locator_probe_build_sha_mismatch') throw new Error('probe_sha_not_blocked');\n"
        "const httpFetch = async () => ({ status: 503, json: async () => ({}) });\n"
        "blocked = '';\n"
        f"try {{ await probeCloudRuntime('{BASE_URL}', sha, httpFetch); }}"
        " catch (error) { blocked = error.code; }\n"
        "if (blocked !== 'cloud_locator_probe_http_error') throw new Error('probe_http_not_blocked');\n"
        "process.stdout.write('probe_contract_ok\\n');\n"
    )
    result = subprocess.run(
        ["node", "--input-type=module"],
        cwd=ROOT,
        input=node_input,
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "probe_contract_ok\n"


def test_cloud_locator_reuses_physical_verifier_without_fork_or_secret():
    raw = SCRIPT.read_text(encoding="utf-8")
    # Mesmo verificador/contrato do locator físico; executor é parâmetro.
    assert 'from "./resolve_pc24x7_dev_locator.mjs"' in raw
    assert "classifyEnvelope" in raw
    assert "physical_proof: false" in raw
    # Chave efêmera nunca exportada/persistida.
    assert "privateKey.export" not in raw
    assert "pkcs8" not in raw.lower()
    requirements = REQUIREMENTS.read_text(encoding="utf-8")
    assert "physical_proof=false" in requirements
    assert "Não é fallback" in requirements
    assert "R$ 0,00" in requirements
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    assert spec["runtime"]["physical_proof"] is False
    assert spec["runtime"]["fallback_for_physical_consumers"] is False
    assert spec["risk"]["secret_provisioned"] is False
    assert "backend/tests/test_cloud_signed_locator_proof.py" in spec["sdd_gate"]["tests"]
