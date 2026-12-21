from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "teams-commit-notification.yml"


class TeamsCommitNotificationFallbackContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = WORKFLOW.read_text(encoding="utf-8")

    def test_gateway_assinado_permanece_rota_primaria(self) -> None:
        self.assertIn("resolve_pc24x7_dev_locator.mjs --self-test", self.text)
        self.assertIn("steps.locator.outputs.base_url", self.text)
        self.assertIn('delivery_mode=gateway', self.text)
        self.assertIn('"scripts/notificar_teams.py"', self.text)
        self.assertIn('"flow_bot"', self.text)
        self.assertIn('"--strict"', self.text)
        self.assertNotIn("vars.TEAMS_GATEWAY_BASE_URL", self.text)
        self.assertNotIn("fly.io", self.text)
        self.assertNotIn("fly.dev", self.text)

    def test_webhook_governado_e_fallback_pre_envio(self) -> None:
        self.assertIn("locator_rc=$?", self.text)
        self.assertIn('echo "resolved=false"', self.text)
        self.assertIn("if: steps.locator.outputs.resolved == 'true'", self.text)
        self.assertIn("TEAMS_WEBHOOK_URL: ${{ secrets.TEAMS_WEBHOOK_URL }}", self.text)
        self.assertIn("TEAMS_WEBHOOK_RECIPIENT: ${{ secrets.TEAMS_WEBHOOK_RECIPIENT }}", self.text)
        self.assertIn('elif [[ "$LOCATOR_RESOLVED" != "true"', self.text)
        self.assertIn('delivery_mode=webhook_fallback', self.text)
        self.assertIn('if delivery_mode == "gateway"', self.text)
        self.assertIn('"tools/geradores/teams_graph_gateway_autocontido.py"', self.text)
        self.assertIn('"send-webhook"', self.text)
        self.assertIn('"--adaptive-card-file"', self.text)
        self.assertIn('"commit-notification-fallback"', self.text)

    def test_dupla_indisponibilidade_permanece_fail_closed(self) -> None:
        self.assertIn('delivery_mode=unavailable', self.text)
        self.assertIn("Nenhuma rota Teams governada disponível", self.text)
        self.assertIn("Teams não confirmou envio pela rota", self.text)
        self.assertIn('output.write(f"delivery_route={delivery_mode}\\n")', self.text)
        self.assertNotIn("continue-on-error:", self.text)
        self.assertNotIn("concurrency:", self.text)

    def test_evidencia_entrega_sanitizada_com_delivery_state(self) -> None:
        self.assertIn("def write_delivery_evidence(result):", self.text)
        self.assertIn('"delivery_state": delivery_state', self.text)
        self.assertIn('"provider_accepted"', self.text)
        self.assertIn('"unverified"', self.text)
        self.assertIn('"message_id": message_id', self.text)
        self.assertIn('"run_id": int(os.environ["RUN_ID"])', self.text)
        self.assertIn('"sha": os.environ["SHA"]', self.text)
        self.assertIn('"environment": "dev"', self.text)
        self.assertIn('"route": delivery_mode', self.text)
        self.assertIn('"independent_receipt": False', self.text)
        self.assertIn(
            "artifacts/teams-commit-notification/delivery-evidence.json", self.text
        )
        self.assertIn("teams-commit-notification-delivery-", self.text)
        self.assertIn("delivery_state=", self.text)
        self.assertNotIn("entregue/aceito", self.text)
        # Log sanitizado: nunca stdout/stderr/result crus do envio.
        notify_job = self.text.split("  notify-teams:", 1)[1]
        self.assertNotIn("print(completed.stdout)", notify_job)
        self.assertNotIn("print(completed.stderr", notify_job)
        self.assertNotIn("{result}", notify_job)
        # message_id só explícito, sem fallback id genérico.
        self.assertIn("def sanitized_message_id(value):", self.text)
        self.assertNotIn('provider.get("id")', self.text)
        self.assertNotIn('response.get("id")', self.text)
        # Evidence preservada em falha/JSON inválido.
        self.assertIn("except (OSError, json.JSONDecodeError):", self.text)
        self.assertIn("def parsed_status_code(value):", self.text)
        self.assertIn("não declarar entregue", self.text)
        evidence_block = self.text.split("def write_delivery_evidence", 1)[1].split(
            "completed = subprocess.run", 1
        )[0]
        for forbidden in (
            "TEAMS_GATEWAY_DESTINO_ID",
            "TEAMS_WEBHOOK_URL",
            "TEAMS_WEBHOOK_RECIPIENT",
            '"destino"',
            '"url"',
            '"token"',
            '"message":',
            '"texto"',
        ):
            self.assertNotIn(forbidden, evidence_block)

    def test_download_de_artefato_remove_auth_em_redirect_externo(self) -> None:
        self.assertIn("class StripAuthorizationOnCrossHostRedirect", self.text)
        self.assertIn("urlsplit(req.full_url).netloc.casefold()", self.text)
        self.assertIn('redirected.remove_header("Authorization")', self.text)
        self.assertIn("artifact_opener = build_opener", self.text)
        self.assertIn("artifact_opener.open(request, timeout=30)", self.text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
