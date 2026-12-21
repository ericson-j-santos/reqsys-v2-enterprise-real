"""Testes de caminhos críticos — autenticação Azure PKCE e helpers."""

from unittest.mock import MagicMock, patch

import httpx
from fastapi.testclient import TestClient

from app.api.auth import _nome_from_email
from app.main import app
from app.services.role_resolution import resolver_papel

client = TestClient(app)


def test_resolvedor_papel_binding_admin_e_sem_mapeamento_nega():
    def segredo(nome, default=''):
        if nome == 'REQSYS_ROLE_BINDINGS':
            return '{"admin.teste@example.com":"admin"}'
        return default

    with patch('app.services.role_resolution.get_secret', side_effect=segredo):
        assert resolver_papel('ADMIN.TESTE@example.com').papel == 'admin'
        assert resolver_papel('joao.silva@empresa.com') is None


def test_nome_from_email_composto_e_mapeado():
    assert _nome_from_email("ericsonjosedossantos@empresa.com") == "Ericson Santos"
    assert _nome_from_email("maria.souza@empresa.com") == "Maria Souza"
    assert _nome_from_email("unico@empresa.com") == "Unico"


def test_demo_login_bloqueado_em_producao():
    from app.core.config import settings

    original_env = settings.app_environment
    original_public_env = settings.public_environment
    original_demo = settings.allow_demo_login
    settings.app_environment = "production"
    settings.public_environment = "production"
    settings.allow_demo_login = True
    try:
        res = client.post("/v1/auth/login", json={"email": "test@example.com"})
        assert res.status_code == 403
    finally:
        settings.app_environment = original_env
        settings.public_environment = original_public_env
        settings.allow_demo_login = original_demo


def test_azure_code_sem_configuracao_retorna_503():
    from app.core.config import settings

    original_tenant = settings.azure_tenant_id
    original_client = settings.azure_client_id
    settings.azure_tenant_id = ""
    settings.azure_client_id = ""
    try:
        res = client.post(
            "/v1/auth/azure-code",
            json={"code": "c", "verifier": "v", "redirectUri": "https://app.example/callback"},
        )
        assert res.status_code == 503
    finally:
        settings.azure_tenant_id = original_tenant
        settings.azure_client_id = original_client


def test_azure_code_falha_rede_retorna_502():
    from app.core.config import settings

    original_tenant = settings.azure_tenant_id
    original_client = settings.azure_client_id
    settings.azure_tenant_id = "tenant-teste"
    settings.azure_client_id = "client-teste"
    try:
        with patch("app.api.auth.httpx.post", side_effect=httpx.RequestError("timeout")):
            res = client.post(
                "/v1/auth/azure-code",
                json={"code": "c", "verifier": "v", "redirectUri": "https://app.example/callback"},
            )
        assert res.status_code == 502
    finally:
        settings.azure_tenant_id = original_tenant
        settings.azure_client_id = original_client


def test_azure_code_exchange_falho_retorna_401():
    from app.core.config import settings

    original_tenant = settings.azure_tenant_id
    original_client = settings.azure_client_id
    settings.azure_tenant_id = "tenant-teste"
    settings.azure_client_id = "client-teste"
    try:
        mock_response = MagicMock()
        mock_response.is_success = False
        mock_response.json.return_value = {"error_description": "code expirado"}
        mock_response.text = "code expirado"

        with patch("app.api.auth.httpx.post", return_value=mock_response):
            res = client.post(
                "/v1/auth/azure-code",
                json={"code": "c", "verifier": "v", "redirectUri": "https://app.example/callback"},
            )
        assert res.status_code == 401
    finally:
        settings.azure_tenant_id = original_tenant
        settings.azure_client_id = original_client


def test_azure_code_sem_id_token_retorna_401():
    from app.core.config import settings

    original_tenant = settings.azure_tenant_id
    original_client = settings.azure_client_id
    settings.azure_tenant_id = "tenant-teste"
    settings.azure_client_id = "client-teste"
    try:
        mock_response = MagicMock()
        mock_response.is_success = True
        mock_response.json.return_value = {"access_token": "sem-id-token"}

        with patch("app.api.auth.httpx.post", return_value=mock_response):
            res = client.post(
                "/v1/auth/azure-code",
                json={"code": "c", "verifier": "v", "redirectUri": "https://app.example/callback"},
            )
        assert res.status_code == 401
    finally:
        settings.azure_tenant_id = original_tenant
        settings.azure_client_id = original_client


def test_azure_code_sucesso_com_mock():
    from app.core.config import settings

    original_tenant = settings.azure_tenant_id
    original_client = settings.azure_client_id
    settings.azure_tenant_id = "tenant-teste"
    settings.azure_client_id = "client-teste"
    try:
        mock_response = MagicMock()
        mock_response.is_success = True
        mock_response.json.return_value = {"id_token": "mock.id.token"}

        claims_mock = {
            "sub": "pkce-user",
            "upn": "usuario.admin@example.com",
            "name": "Usuario Admin",
            "roles": ["ReqSys.Admin"],
        }
        with patch("app.api.auth.httpx.post", return_value=mock_response):
            with patch("app.api.auth.validar_token_azure", return_value=claims_mock):
                res = client.post(
                    "/v1/auth/azure-code",
                    json={"code": "c", "verifier": "v", "redirectUri": "https://app.example/callback"},
                )

        assert res.status_code == 200
        data = res.json()["data"]
        assert data["usuario"]["papel"] == "admin"
        assert data["usuario"]["role_source"] == "entra_app_role"
        assert "access_token" in data
    finally:
        settings.azure_tenant_id = original_tenant
        settings.azure_client_id = original_client


def test_login_azure_sucesso_com_mock():
    from app.core.config import settings

    original_tenant = settings.azure_tenant_id
    original_client = settings.azure_client_id
    settings.azure_tenant_id = "tenant-teste"
    settings.azure_client_id = "client-teste"
    try:
        claims_mock = {
            "sub": "azure-user",
            "upn": "analista@tieri659.onmicrosoft.com",
            "name": "Ana Silva",
            "roles": ["ReqSys.Analyst"],
        }
        with patch("app.api.auth.validar_token_azure", return_value=claims_mock):
            res = client.post("/v1/auth/azure", json={"id_token": "mock.token.valido"})

        assert res.status_code == 200
        data = res.json()["data"]
        assert data["usuario"]["email"] == "analista@tieri659.onmicrosoft.com"
        assert data["usuario"]["papel"] == "analista"
        assert data["usuario"]["role_source"] == "entra_app_role"
    finally:
        settings.azure_tenant_id = original_tenant
        settings.azure_client_id = original_client


def _azure_settings():
    from app.core.config import settings

    original = (settings.azure_tenant_id, settings.azure_client_id)
    settings.azure_tenant_id = "tenant-teste"
    settings.azure_client_id = "client-teste"
    return settings, original


def test_login_azure_sem_autorizacao_retorna_403_sem_token_e_audita_mascarado():
    settings, original = _azure_settings()
    try:
        claims_mock = {
            "sub": "azure-user-sem-papel",
            "upn": "sem.papel@example.com",
            "name": "Sem Papel",
            "roles": [],
        }
        with patch("app.api.auth.validar_token_azure", return_value=claims_mock):
            with patch("app.api.auth.registrar_evento") as mock_auditoria:
                res = client.post("/v1/auth/azure", json={"id_token": "mock.token.valido"})

        assert res.status_code == 403
        assert "access_token" not in res.text
        mock_auditoria.assert_called_once()
        args = mock_auditoria.call_args[0]
        assert args[3] == "LOGIN_NEGADO_SEM_AUTORIZACAO"
        assert "sem.papel@example.com" not in str(mock_auditoria.call_args)
        assert args[2] == "s***@example.com"
    finally:
        settings.azure_tenant_id, settings.azure_client_id = original


def test_login_azure_papel_desconhecido_retorna_403_sem_token():
    settings, original = _azure_settings()
    try:
        claims_mock = {
            "sub": "azure-user-papel-desconhecido",
            "upn": "desconhecido@example.com",
            "name": "Desconhecido",
            "roles": ["ReqSys.SuperAdmin"],
        }
        with patch("app.api.auth.validar_token_azure", return_value=claims_mock):
            with patch("app.api.auth.registrar_evento"):
                res = client.post("/v1/auth/azure", json={"id_token": "mock.token.valido"})

        assert res.status_code == 403
        assert "access_token" not in res.text
    finally:
        settings.azure_tenant_id, settings.azure_client_id = original


def test_login_azure_identidade_ausente_retorna_403_sem_token():
    settings, original = _azure_settings()
    try:
        claims_mock = {"sub": "azure-user-sem-identidade", "name": "Sem Identidade", "roles": ["ReqSys.Admin"]}
        with patch("app.api.auth.validar_token_azure", return_value=claims_mock):
            with patch("app.api.auth.registrar_evento"):
                res = client.post("/v1/auth/azure", json={"id_token": "mock.token.valido"})

        assert res.status_code == 403
        assert "access_token" not in res.text
    finally:
        settings.azure_tenant_id, settings.azure_client_id = original


def test_demo_isolado_concede_analista_com_origem_propria():
    from app.core.config import settings

    original = (settings.app_environment, settings.public_environment, settings.allow_demo_login)
    settings.app_environment = "development"
    settings.public_environment = "development"
    settings.allow_demo_login = True
    try:
        with patch("app.api.auth.registrar_evento"):
            res = client.post("/v1/auth/login", json={"email": "comum.demo@example.com"})
        assert res.status_code == 200
        usuario = res.json()["data"]["usuario"]
        assert usuario["papel"] == "analista"
        assert usuario["role_source"] == "demo_login"
    finally:
        settings.app_environment, settings.public_environment, settings.allow_demo_login = original


def test_refresh_com_papel_desconhecido_retorna_403_sem_token():
    from app.core.security import criar_token

    token = criar_token({"sub": "usuario@example.com", "papel": "superadmin"})
    res = client.post("/v1/auth/session/refresh", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 403
    assert "access_token" not in res.text


def test_refresh_demo_bloqueado_quando_demo_desabilitado():
    from app.core.config import settings
    from app.core.security import criar_token

    original = (settings.app_environment, settings.public_environment, settings.allow_demo_login)
    settings.app_environment = "production"
    settings.public_environment = "production"
    settings.allow_demo_login = True
    try:
        token = criar_token(
            {"sub": "comum.demo@example.com", "papel": "analista", "role_source": "demo_login"}
        )
        res = client.post("/v1/auth/session/refresh", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 403
        assert "access_token" not in res.text
    finally:
        settings.app_environment, settings.public_environment, settings.allow_demo_login = original


def test_refresh_apos_invalidate_all_retorna_401_sem_token():
    # Token emitido antes de um invalidate_all carrega session_epoch anterior
    # ao vigente. Sem mutar o estado global compartilhado da suite.
    from datetime import datetime, timedelta, timezone

    import jwt

    from app.core.config import settings
    from app.services.session_management import snapshot

    agora = datetime.now(timezone.utc)
    payload = {
        "sub": "usuario@example.com",
        "papel": "analista",
        "role_source": "entra_app_role",
        "entra_roles": ["ReqSys.Analyst"],
        "iat": agora,
        "exp": agora + timedelta(minutes=30),
        "session_epoch": snapshot().session_epoch - 1,
    }
    if settings.jwt_issuer:
        payload["iss"] = settings.jwt_issuer
    if settings.jwt_audience:
        payload["aud"] = settings.jwt_audience
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    res = client.post("/v1/auth/session/refresh", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 401
    assert "access_token" not in res.text


def test_refresh_com_binding_removido_retorna_403_sem_token():
    from app.core.security import criar_token

    token = criar_token(
        {"sub": "removido@example.com", "papel": "analista", "role_source": "configured_identity"}
    )
    res = client.post("/v1/auth/session/refresh", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 403
    assert "access_token" not in res.text


def test_refresh_entra_com_role_valida_renova_com_papel_resolvido():
    from app.core.security import criar_token

    token = criar_token(
        {"sub": "usuario@example.com", "papel": "admin", "role_source": "entra_app_role",
         "entra_roles": ["ReqSys.Analyst"]}
    )
    res = client.post("/v1/auth/session/refresh", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200
    assert res.json()["data"]["usuario"]["papel"] == "analista"


def test_refresh_legado_sem_role_source_retorna_403_sem_token():
    # Token emitido antes do IAM-009 (ex.: pelo antigo papel padrão) não tem
    # role_source: renovar perpetuaria acesso sem autorização explícita.
    from app.core.security import criar_token

    for payload in (
        {"sub": "legado@example.com", "papel": "analista"},
        {"sub": "legado@example.com", "papel": "analista", "role_source": "default_fail_closed"},
        {"sub": "legado@example.com", "papel": "analista", "role_source": "origem_desconhecida"},
    ):
        token = criar_token(payload)
        res = client.post("/v1/auth/session/refresh", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 403
        assert "access_token" not in res.text


def test_refresh_grava_origem_re_resolvida(monkeypatch):
    # Binding explícito atual tem precedência sobre a App Role do token antigo:
    # o novo token grava papel e role_source re-resolvidos, não os antigos.
    import jwt

    from app.core.security import criar_token

    monkeypatch.setenv("REQSYS_ROLE_BINDINGS", '{"usuario@example.com":"gestor"}')
    token = criar_token(
        {"sub": "usuario@example.com", "papel": "analista", "role_source": "entra_app_role",
         "entra_roles": ["ReqSys.Analyst"]}
    )
    res = client.post("/v1/auth/session/refresh", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200
    assert res.json()["data"]["usuario"]["papel"] == "gestor"
    novo = jwt.decode(
        res.json()["data"]["access_token"],
        options={
            "verify_signature": False,
            "verify_aud": False,
            "verify_iss": False,
            "verify_exp": False,
        },
    )
    assert novo["papel"] == "gestor"
    assert novo["role_source"] == "configured_identity"


def test_refresh_demo_habilitado_fora_producao_renova():
    from app.core.config import settings
    from app.core.security import criar_token

    original = (settings.app_environment, settings.public_environment, settings.allow_demo_login)
    settings.app_environment = "development"
    settings.public_environment = "development"
    settings.allow_demo_login = True
    try:
        # Mesmo com papel privilegiado no token apresentado, a renovação
        # demo é forçada para analista.
        token = criar_token(
            {"sub": "comum.demo@example.com", "papel": "admin", "role_source": "demo_login"}
        )
        res = client.post("/v1/auth/session/refresh", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 200
        assert res.json()["data"]["usuario"]["papel"] == "analista"
    finally:
        settings.app_environment, settings.public_environment, settings.allow_demo_login = original


def test_login_azure_code_sem_autorizacao_retorna_403_sem_token():
    settings, original = _azure_settings()
    try:
        mock_response = MagicMock()
        mock_response.is_success = True
        mock_response.json.return_value = {"id_token": "mock.id.token"}
        claims_mock = {
            "sub": "pkce-sem-papel",
            "upn": "sem.papel.pkce@example.com",
            "name": "Sem Papel",
            "roles": [],
        }
        with patch("app.api.auth.httpx.post", return_value=mock_response):
            with patch("app.api.auth.validar_token_azure", return_value=claims_mock):
                with patch("app.api.auth.registrar_evento"):
                    res = client.post(
                        "/v1/auth/azure-code",
                        json={"code": "c", "verifier": "v", "redirectUri": "https://app.example/callback"},
                    )
        assert res.status_code == 403
        assert "access_token" not in res.text
    finally:
        settings.azure_tenant_id, settings.azure_client_id = original


def test_login_azure_sem_autorizacao_auditoria_persistida_com_correlation_id(db_session):
    # A7: persistência real (DB de teste), correlation_id do header, sem PII.
    from app.db import get_db
    from app.models.auditoria import AuditoriaEvento

    settings, original = _azure_settings()

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        claims_mock = {
            "sub": "azure-user-sem-papel-db",
            "upn": "sem.papel.db@example.com",
            "name": "Sem Papel",
            "roles": [],
        }
        with patch("app.api.auth.validar_token_azure", return_value=claims_mock):
            res = client.post(
                "/v1/auth/azure",
                json={"id_token": "mock.token.valido"},
                headers={"X-Correlation-ID": "corr-iam009-negacao-001"},
            )
        assert res.status_code == 403
        assert "access_token" not in res.text
        eventos = (
            db_session.query(AuditoriaEvento)
            .filter(AuditoriaEvento.acao == "LOGIN_NEGADO_SEM_AUTORIZACAO")
            .all()
        )
        assert len(eventos) == 1
        evento = eventos[0]
        assert evento.correlation_id == "corr-iam009-negacao-001"
        assert evento.usuario == "s***@example.com"
        assert "sem.papel.db@example.com" not in evento.usuario
        assert "sem.papel.db@example.com" not in evento.entidade_id
        assert "sem.papel.db@example.com" not in (evento.payload_minimo or "")
    finally:
        app.dependency_overrides.pop(get_db, None)
        settings.azure_tenant_id, settings.azure_client_id = original
