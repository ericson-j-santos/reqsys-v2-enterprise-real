"""IAM-009: papel só com autorização explícita; sem default que conceda acesso."""

from unittest.mock import patch

import pytest

from app.services.role_resolution import resolver_papel


def _segredo(bindings=None, entra_map=None, default_role=None):
    def segredo(nome, default=''):
        if nome == 'REQSYS_ROLE_BINDINGS' and bindings is not None:
            return bindings
        if nome == 'REQSYS_ENTRA_ROLE_MAP' and entra_map is not None:
            return entra_map
        if nome == 'REQSYS_DEFAULT_ROLE' and default_role is not None:
            return default_role
        return default

    return segredo


@pytest.mark.parametrize('papel', ['admin', 'analista', 'auditor', 'gestor'])
def test_binding_explicito_concede_cada_papel_legitimo(papel):
    bindings = '{"usuario@example.com":"%s"}' % papel
    with patch('app.services.role_resolution.get_secret', side_effect=_segredo(bindings=bindings)):
        resolucao = resolver_papel('USUARIO@example.com')

    assert resolucao is not None
    assert resolucao.papel == papel
    assert resolucao.origem == 'configured_identity'


@pytest.mark.parametrize(
    ('role', 'papel'),
    [
        ('ReqSys.Admin', 'admin'),
        ('ReqSys.Analyst', 'analista'),
        ('ReqSys.Auditor', 'auditor'),
        ('ReqSys.Manager', 'gestor'),
    ],
)
def test_role_entra_mapeada_concede_papel_sem_depender_do_email(role, papel):
    with patch('app.services.role_resolution.get_secret', side_effect=_segredo()):
        resolucao = resolver_papel('usuario@example.com', entra_roles=[role])

    assert resolucao is not None
    assert resolucao.papel == papel
    assert resolucao.origem == 'entra_app_role'


def test_usuario_nao_mapeado_nao_recebe_papel():
    with patch('app.services.role_resolution.get_secret', side_effect=_segredo()):
        assert resolver_papel('nao-mapeado@example.com') is None


@pytest.mark.parametrize('identidade', ['', '   ', None])
def test_identidade_ausente_nao_recebe_papel(identidade):
    with patch('app.services.role_resolution.get_secret', side_effect=_segredo()):
        assert resolver_papel(identidade, entra_roles=['ReqSys.Admin']) is None


@pytest.mark.parametrize('default_role', ['analista', 'admin', 'gestor', 'desconhecido'])
def test_default_role_configurado_nao_concede_acesso(default_role):
    with patch(
        'app.services.role_resolution.get_secret',
        side_effect=_segredo(default_role=default_role),
    ):
        assert resolver_papel('nao-mapeado@example.com') is None


def test_papel_entra_desconhecido_sem_outra_autorizacao_nao_concede():
    with patch('app.services.role_resolution.get_secret', side_effect=_segredo()):
        assert resolver_papel('usuario@example.com', entra_roles=['ReqSys.SuperAdmin']) is None
        assert resolver_papel('usuario@example.com', entra_roles=[]) is None


def test_papel_entra_desconhecido_com_binding_valido_usa_binding():
    bindings = '{"usuario@example.com":"auditor"}'
    with patch('app.services.role_resolution.get_secret', side_effect=_segredo(bindings=bindings)):
        resolucao = resolver_papel('usuario@example.com', entra_roles=['ReqSys.SuperAdmin'])

    assert resolucao is not None
    assert resolucao.papel == 'auditor'
    assert resolucao.origem == 'configured_identity'


def test_binding_com_papel_invalido_nao_concede():
    bindings = '{"usuario@example.com":"superadmin"}'
    with patch('app.services.role_resolution.get_secret', side_effect=_segredo(bindings=bindings)):
        assert resolver_papel('usuario@example.com') is None


def test_configuracao_json_invalida_nao_concede():
    with patch('app.services.role_resolution.get_secret', return_value='{invalido'):
        assert resolver_papel('usuario@example.com') is None
        assert resolver_papel('usuario@example.com', entra_roles=['ReqSys.Admin']) is None


def test_mapa_entra_customizado_com_papel_invalido_nao_concede():
    entra_map = '{"ReqSys.Admin":"superadmin"}'
    with patch('app.services.role_resolution.get_secret', side_effect=_segredo(entra_map=entra_map)):
        assert resolver_papel('usuario@example.com', entra_roles=['ReqSys.Admin']) is None
