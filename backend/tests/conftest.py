import os

# Testes nunca dependem de identidade privilegiada hardcoded no código de produção.
# O binding é explícito, local ao processo de testes e não contém segredo.
os.environ.setdefault(
    'REQSYS_ROLE_BINDINGS',
    '{"ericsonjosedossantos@tieri659.onmicrosoft.com":"admin"}',
)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.db import Base


@pytest.fixture(scope="module")
def client():
    # A API real só é carregada por testes que solicitam o cliente HTTP.
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def token(client):
    resp = client.post("/v1/auth/login", json={"email": "ericsonjosedossantos@tieri659.onmicrosoft.com", "senha": "admin123"})
    assert resp.status_code == 200
    return resp.json()["data"]["access_token"]


@pytest.fixture(scope="module")
def auth_headers(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def correlation_id():
    return "corr-test-00001"


@pytest.fixture
def db_session():
    from app import models  # noqa: F401 - registra os modelos reais no metadata

    # StaticPool: sem ele, cada thread recebe uma conexão própria e, no
    # SQLite em memória, um banco vazio — a thread do TestClient não
    # enxergaria as tabelas criadas aqui (ex.: auditoria_eventos).
    engine = create_engine(
        'sqlite:///:memory:',
        connect_args={'check_same_thread': False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
