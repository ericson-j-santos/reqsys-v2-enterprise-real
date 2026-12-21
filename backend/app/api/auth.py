import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.correlation import obter_correlation_id
from app.core.envelope import ok
from app.core.pii_masking import mascarar_email
from app.core.security import criar_token, get_current_user, require_admin
from app.db import get_db
from app.services.auditoria import registrar_evento
from app.services.azure_auth import extrair_usuario, validar_token_azure
from app.services.certificate_auth import (
    CertificateAuthError,
    criar_desafio,
    validar_login_certificado,
)
from app.services.rbac import permissoes
from app.services.role_resolution import PapelResolvido, resolver_papel
from app.services.session_management import invalidate_all, snapshot

logger = logging.getLogger('reqsys.security')

router = APIRouter(prefix='/v1/auth', tags=['Auth'])

_NOMES: dict[str, str] = {
    'ericsonjosedossantos': 'Ericson Santos',
    'admin': 'Administrador',
}


def _nome_from_email(email: str) -> str:
    prefix = email.split('@')[0]
    if prefix in _NOMES:
        return _NOMES[prefix]
    parts = prefix.replace('.', ' ').replace('_', ' ').replace('-', ' ').split()
    return ' '.join(p.capitalize() for p in parts) if len(parts) > 1 else prefix.capitalize()


_PAPEIS_AUTORIZADOS = frozenset({'admin', 'analista', 'auditor', 'gestor'})
_FONTES_PAPEL_AUTORIZADAS = frozenset({'configured_identity', 'entra_app_role', 'demo_login'})


def _usuario_autorizado(
    email: str,
    nome: str,
    *,
    entra_roles=None,
    extras: dict | None = None,
    db: Session | None = None,
    demo: bool = False,
) -> tuple[dict, str]:
    resolucao = resolver_papel(email, entra_roles=entra_roles)
    if resolucao is None and demo:
        # Demo isolada: só o endpoint demo (já bloqueado em produção por
        # `_demo_login_is_enabled`) concede o papel mínimo, com origem própria.
        # Azure/certificado nunca passam por aqui.
        resolucao = PapelResolvido('analista', 'demo_login')
    if resolucao is None:
        # IAM-009: autenticado sem autorização explícita não recebe papel nem
        # token. A tentativa é auditada de forma persistente, sem PII em claro.
        identidade_mascarada = mascarar_email(email)
        logger.warning('login_negado_sem_autorizacao motivo=sem_autorizacao_explicita')
        if db is not None:
            registrar_evento(
                db,
                obter_correlation_id(),
                identidade_mascarada,
                'LOGIN_NEGADO_SEM_AUTORIZACAO',
                'usuario',
                identidade_mascarada,
                payload_minimo='{"motivo":"sem_autorizacao_explicita"}',
            )
        raise HTTPException(
            403,
            'Usuário autenticado sem autorização de acesso ao ReqSys. '
            'Solicite a concessão de um papel ao administrador.',
        )
    state = snapshot()
    usuario = {
        'email': email,
        'nome': nome,
        'papel': resolucao.papel,
        'permissoes': permissoes(resolucao.papel),
        'role_source': resolucao.origem,
        'session_epoch': state.session_epoch,
        'authz_version': state.authz_version,
    }
    if extras:
        usuario.update(extras)
    return usuario, resolucao.papel


def _demo_login_is_enabled() -> bool:
    """Resolve o gate pelo ambiente público efetivo, preservando bloqueio em produção."""
    return bool(
        settings.allow_demo_login
        and settings.normalized_public_environment != 'producao'
    )


def _session_confirmation_phrase() -> str:
    return 'INVALIDAR-SESSOES-PROD' if settings.is_production else 'INVALIDAR-SESSOES-DEV'


def _masked_actor(value: str | None) -> str:
    actor = (value or 'admin').strip()
    return mascarar_email(actor) if '@' in actor else actor[:80]


def _session_status_payload() -> dict:
    state = snapshot()
    return {
        'environment': settings.normalized_environment,
        'session_epoch': state.session_epoch,
        'authz_version': state.authz_version,
        'invalidated_at': state.invalidated_at.isoformat() if state.invalidated_at else None,
        'invalidated_by': state.invalidated_by,
        'invalidation_reason': state.invalidation_reason,
        'correlation_id': state.correlation_id,
        'required_confirmation': _session_confirmation_phrase(),
        'production_touched': settings.is_production,
        'active_session_inventory': 'stateless_not_enumerated',
    }


class AzureLoginInput(BaseModel):
    id_token: str


class CertificateVerifyInput(BaseModel):
    certificate_pem: str
    challenge: str
    signature_base64: str


class InvalidateAllSessionsInput(BaseModel):
    confirmacao: str = Field(min_length=1, max_length=100)
    motivo: str = Field(min_length=8, max_length=1000)


@router.post('/azure')
def login_azure(body: AzureLoginInput, request: Request, db: Session = Depends(get_db)):
    """Login via Azure AD — valida ID token emitido pelo Microsoft Entra ID."""
    if not settings.azure_configured:
        raise HTTPException(503, 'Azure AD não configurado (AZURE_TENANT_ID / AZURE_CLIENT_ID ausentes)')

    try:
        claims = validar_token_azure(body.id_token, settings.azure_tenant_id, settings.azure_client_id)
    except Exception as exc:
        logger.warning('azure_login_falhou ip=%s erro=%s', request.client.host if request.client else '?', exc)
        raise HTTPException(401, f'Token Azure AD inválido: {exc}')

    info = extrair_usuario(claims)
    email = info['email']
    nome = info['nome']
    usuario, papel = _usuario_autorizado(email, nome, entra_roles=claims.get('roles', []), db=db)

    logger.info(
        'azure_login ip=%s email=%s papel=%s role_source=%s',
        request.client.host if request.client else '?',
        mascarar_email(email),
        papel,
        usuario['role_source'],
    )
    registrar_evento(db, obter_correlation_id(), email, 'LOGIN_AZURE', 'usuario', email)
    token = criar_token({'sub': email, 'papel': papel, 'role_source': usuario['role_source'], 'entra_roles': list(claims.get('roles') or [])})
    return ok({'access_token': token, 'token_type': 'bearer', 'usuario': usuario})


class AzureCodeInput(BaseModel):
    code: str
    verifier: str
    redirectUri: str


_TOKEN_URL = 'https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token'


@router.post('/azure-code')
def login_azure_code(body: AzureCodeInput, request: Request, db: Session = Depends(get_db)):
    """Recebe o authorization code do PKCE flow e faz o exchange com Azure AD."""
    if not settings.azure_configured:
        raise HTTPException(503, 'Azure AD não configurado')

    url = _TOKEN_URL.format(tenant=settings.azure_tenant_id)
    try:
        resp = httpx.post(url, data={
            'client_id': settings.azure_client_id,
            'code': body.code,
            'code_verifier': body.verifier,
            'redirect_uri': body.redirectUri,
            'grant_type': 'authorization_code',
            'scope': 'openid profile email',
        }, timeout=15)
    except httpx.RequestError as exc:
        logger.error('azure_code_exchange_network_error: %s', exc)
        raise HTTPException(502, 'Falha de rede ao contactar Azure AD')

    if not resp.is_success:
        err = resp.json().get('error_description') or resp.text
        logger.warning(
            'azure_code_exchange_failed ip=%s err=%s',
            request.client.host if request.client else '?',
            err,
        )
        raise HTTPException(401, f'Falha na troca do token de acesso: {err}')

    tokens = resp.json()
    id_token_raw = tokens.get('id_token')
    if not id_token_raw:
        raise HTTPException(401, 'id_token ausente na resposta do Azure AD')

    try:
        claims = validar_token_azure(id_token_raw, settings.azure_tenant_id, settings.azure_client_id)
    except Exception as exc:
        raise HTTPException(401, f'ID token inválido: {exc}')

    info = extrair_usuario(claims)
    email = info['email']
    nome = info['nome']
    usuario, papel = _usuario_autorizado(email, nome, entra_roles=claims.get('roles', []), db=db)

    logger.info(
        'azure_pkce_login ip=%s email=%s papel=%s role_source=%s',
        request.client.host if request.client else '?',
        mascarar_email(email),
        papel,
        usuario['role_source'],
    )
    registrar_evento(db, obter_correlation_id(), email, 'LOGIN_AZURE_PKCE', 'usuario', email)
    token = criar_token({'sub': email, 'papel': papel, 'role_source': usuario['role_source'], 'entra_roles': list(claims.get('roles') or [])})
    return ok({'access_token': token, 'token_type': 'bearer', 'usuario': usuario})


@router.post('/certificate/challenge')
def certificate_challenge():
    """Emite desafio curto para assinatura local com certificado digital."""
    if not settings.certificate_login_enabled:
        raise HTTPException(503, 'Login com certificado digital nao configurado')
    return ok(criar_desafio(settings.certificate_challenge_ttl_seconds))


@router.post('/certificate/verify')
def certificate_verify(body: CertificateVerifyInput, request: Request, db: Session = Depends(get_db)):
    """Valida certificado + assinatura do desafio e emite JWT interno ReqSys."""
    if not settings.certificate_login_enabled:
        raise HTTPException(503, 'Login com certificado digital nao configurado')

    try:
        identidade = validar_login_certificado(
            certificate_pem=body.certificate_pem,
            challenge=body.challenge,
            signature_base64=body.signature_base64,
            allowed_issuers=settings.certificate_allowed_issuers,
            trust_store_path=settings.certificate_trust_store_path,
        )
    except CertificateAuthError as exc:
        logger.warning('certificate_login_falhou ip=%s erro=%s', request.client.host if request.client else '?', exc)
        raise HTTPException(401, str(exc))

    email = identidade.reqsys_email
    usuario, papel = _usuario_autorizado(
        email,
        identidade.display_name,
        db=db,
        extras={
            'auth_provider': 'certificate',
            'certificate_subject': identidade.subject,
            'certificate_issuer': identidade.issuer,
        },
    )
    logger.info(
        'certificate_login ip=%s email=%s papel=%s role_source=%s',
        request.client.host if request.client else '?',
        mascarar_email(email),
        papel,
        usuario['role_source'],
    )
    registrar_evento(db, obter_correlation_id(), email, 'LOGIN_CERTIFICADO', 'usuario', email)
    token = criar_token({'sub': email, 'papel': papel, 'role_source': usuario['role_source'], 'auth_provider': 'certificate'})
    return ok({'access_token': token, 'token_type': 'bearer', 'usuario': usuario})


@router.get('/config')
def auth_config():
    """Retorna configuração pública do Azure AD para o frontend, sem expor segredo."""
    azure_enabled = settings.azure_configured
    missing_fields = settings.azure_missing_fields
    redirect_uri = settings.azure_expected_redirect_uri
    return ok({
        'azure_enabled': azure_enabled,
        'azure_tenant_id': settings.azure_tenant_id or None,
        'azure_client_id': settings.azure_client_id or None,
        'certificate_enabled': bool(settings.certificate_login_enabled),
        'certificate_mode': 'challenge-signature',
        'demo_login_enabled': _demo_login_is_enabled(),
        'environment': settings.normalized_public_environment,
        'expected_redirect_uri': redirect_uri or None,
        'auth_status': 'ready' if azure_enabled else 'misconfigured',
        'missing_fields': missing_fields,
        'operator_action': None if azure_enabled else 'Configure AZURE_TENANT_ID e AZURE_CLIENT_ID no ambiente e registre o expected_redirect_uri no Microsoft Entra ID.',
    })


class LoginInput(BaseModel):
    email: EmailStr = 'ericsonjosedossantos@tieri659.onmicrosoft.com'
    senha: str | None = None


@router.post('/login')
def login(body: LoginInput, request: Request, db: Session = Depends(get_db)):
    """Login demo — permitido quando ALLOW_DEMO_LOGIN=true e o ambiente público não é produção."""
    if not _demo_login_is_enabled():
        logger.warning(
            'demo_login_bloqueado ip=%s app_environment=%s public_environment=%s',
            request.client.host if request.client else '?',
            settings.app_environment,
            settings.normalized_public_environment,
        )
        raise HTTPException(403, 'Login demo desabilitado neste ambiente')

    email = str(body.email)
    usuario, papel = _usuario_autorizado(email, _nome_from_email(email), db=db, demo=True)
    logger.info(
        'demo_login ip=%s email=%s papel=%s role_source=%s',
        request.client.host if request.client else '?',
        mascarar_email(email),
        papel,
        usuario['role_source'],
    )
    registrar_evento(db, obter_correlation_id(), email, 'LOGIN_DEMO', 'usuario', email)
    token = criar_token({'sub': email, 'papel': papel, 'role_source': usuario['role_source']})
    return ok({'access_token': token, 'token_type': 'bearer', 'usuario': usuario})


@router.get('/session')
def current_session(user: dict = Depends(get_current_user)):
    state = snapshot()
    papel = str(user.get('papel') or '')
    return ok({
        'papel': papel,
        'permissoes': permissoes(papel),
        'session_epoch': state.session_epoch,
        'authz_version': state.authz_version,
        'auth_provider': user.get('auth_provider'),
    })


@router.post('/session/refresh')
def refresh_session(user: dict = Depends(get_current_user)):
    # `get_current_user` já valida epoch/authz_version (revogação global).
    # A renovação também não pode ressuscitar papel desconhecido nem sessão
    # demo depois que o login demo foi desabilitado (ex.: produção).
    papel = str(user.get('papel') or '')
    if not user.get('sub') or papel not in _PAPEIS_AUTORIZADOS:
        raise HTTPException(403, 'Sessão sem papel autorizado; autentique-se novamente')
    # IAM-009: token legado sem `role_source` (ex.: emitido pelo antigo papel
    # padrão) ou com origem desconhecida não renova — perpetuaria acesso sem
    # autorização explícita. Exige novo login, que re-resolve a autorização.
    role_source = user.get('role_source')
    if role_source not in _FONTES_PAPEL_AUTORIZADAS:
        raise HTTPException(403, 'Sessão sem origem de papel autorizada; autentique-se novamente')
    if role_source == 'demo_login':
        if not _demo_login_is_enabled():
            raise HTTPException(403, 'Login demo desabilitado neste ambiente')
        # Sessão demo nunca carrega papel privilegiado, mesmo se o token
        # apresentado trouxer outro papel: renovação demo é sempre analista.
        papel = 'analista'
    if role_source in ('configured_identity', 'entra_app_role'):
        # Re-resolve a autorização atual: binding removido ou mapa Entra
        # alterado desde a emissão não é contornado pela renovação. O novo
        # token grava a origem re-resolvida, não a antiga do token anterior.
        # Resíduo: `entra_roles` vem do token; revogação da atribuição no
        # Entra só é capturada em novo login (ver doc IAM-009).
        resolucao = resolver_papel(str(user.get('sub')), entra_roles=user.get('entra_roles'))
        if resolucao is None:
            raise HTTPException(403, 'Autorização revogada; autentique-se novamente')
        papel = resolucao.papel
        role_source = resolucao.origem
    token_payload = {'sub': user.get('sub'), 'papel': papel, 'role_source': role_source}
    if user.get('entra_roles'):
        token_payload['entra_roles'] = user.get('entra_roles')
    if user.get('auth_provider'):
        token_payload['auth_provider'] = user.get('auth_provider')

    access_token = criar_token(token_payload)
    state = snapshot()
    return ok({
        'access_token': access_token,
        'token_type': 'bearer',
        'usuario': {
            'papel': papel,
            'permissoes': permissoes(papel),
            'session_epoch': state.session_epoch,
            'authz_version': state.authz_version,
        },
    })


@router.get('/sessions/admin/status')
def sessions_admin_status(_: dict = Depends(require_admin)):
    return ok(_session_status_payload())


@router.post('/sessions/admin/invalidate-all')
def sessions_admin_invalidate_all(
    body: InvalidateAllSessionsInput,
    user: dict = Depends(require_admin),
    db: Session = Depends(get_db),
):
    expected = _session_confirmation_phrase()
    if body.confirmacao != expected:
        raise HTTPException(status_code=409, detail=f'Confirmação inválida. Informe exatamente {expected}.')

    correlation_id = obter_correlation_id()
    actor = _masked_actor(user.get('sub'))
    state = invalidate_all(
        actor=actor,
        reason=body.motivo,
        correlation_id=correlation_id,
        db=db,
    )
    registrar_evento(
        db,
        correlation_id,
        actor,
        'INVALIDAR_TODAS_SESSOES',
        'security_session_state',
        str(state.session_epoch),
    )
    payload = _session_status_payload()
    payload['decision'] = 'all_human_sessions_invalidated'
    return ok(payload)
