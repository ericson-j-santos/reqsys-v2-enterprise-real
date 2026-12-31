#!/usr/bin/env python3
"""Testes locais do contrato GENSPARK-001 (idempotência, retomada, três ciclos)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from genspark_001_auditor import (  # noqa: E402
    ConflitoEvento,
    abrir_ledger,
    consultar,
    derivar_chave,
    montar_evento,
    processar,
)


def evento_padrao(**kw):
    base = dict(
        demanda="GENSPARK-001",
        repositorio="ericson-j-santos/reqsys-v2-enterprise-real",
        revisao="1322787f0bc2b0df65ab05a3b5fd1d0fdd05e61d",
        escopo="auditoria",
        resultado={"resumo": "r1"},
        estado="PENDENTE",
    )
    base.update(kw)
    return montar_evento(**base)


def contagem(conn):
    it = conn.execute("SELECT count(*) FROM item").fetchone()[0]
    ev = conn.execute("SELECT count(*) FROM evento").fetchone()[0]
    return it, ev


def test_demanda_nova_cria_item(tmp_path):
    conn = abrir_ledger(tmp_path / "l.sqlite")
    r = processar(conn, evento_padrao())
    assert r["efeito"] == "criado"
    assert contagem(conn) == (1, 1)
    assert consultar(conn, r["idempotency_key"])["estado"] == "PENDENTE"


def test_replay_mesmo_event_id_nao_cria_nada(tmp_path):
    conn = abrir_ledger(tmp_path / "l.sqlite")
    ev = evento_padrao(event_id="ev-1")
    assert processar(conn, ev)["efeito"] == "criado"
    r2 = processar(conn, ev)
    assert r2["efeito"] == "replay_sem_escrita"
    assert contagem(conn) == (1, 1)


def test_novo_event_id_mesma_chave_atualiza_mesmo_item(tmp_path):
    conn = abrir_ledger(tmp_path / "l.sqlite")
    r1 = processar(conn, evento_padrao(event_id="ev-1"))
    r2 = processar(conn, evento_padrao(event_id="ev-2", ocorrido_em="2026-12-31T03:00:00+00:00"))
    assert r2["efeito"] == "atualizado"
    assert r2["idempotency_key"] == r1["idempotency_key"]
    assert contagem(conn) == (1, 2)


def test_nova_revisao_exige_nova_validacao(tmp_path):
    conn = abrir_ledger(tmp_path / "l.sqlite")
    r1 = processar(conn, evento_padrao(event_id="ev-1"))
    r2 = processar(conn, evento_padrao(event_id="ev-2", revisao="a" * 40))
    assert r2["idempotency_key"] != r1["idempotency_key"]
    assert r2["efeito"] == "criado"
    assert contagem(conn) == (2, 2)


def test_evento_invalido_rejeitado(tmp_path):
    conn = abrir_ledger(tmp_path / "l.sqlite")
    ev = evento_padrao()
    del ev["correlation_id"]
    with pytest.raises(ValueError, match="campos obrigatórios"):
        processar(conn, ev)
    with pytest.raises(ValueError, match="evidencia"):
        processar(conn, evento_padrao(estado="CONCLUÍDO"))


def test_conflito_mesmo_event_id_conteudo_diferente(tmp_path):
    conn = abrir_ledger(tmp_path / "l.sqlite")
    processar(conn, evento_padrao(event_id="ev-x"))
    with pytest.raises(ConflitoEvento):
        processar(conn, evento_padrao(event_id="ev-x", resultado={"resumo": "outro"}))


def test_lease_ocupado_e_retomada_apos_expiracao(tmp_path):
    conn = abrir_ledger(tmp_path / "l.sqlite")
    processar(conn, evento_padrao(event_id="ev-1"), agora=1000.0, worker="w1", lease_ttl=60.0)
    ocupado = processar(conn, evento_padrao(event_id="ev-2"), agora=1010.0, worker="w2")
    assert ocupado["efeito"] == "ocupado"
    assert ocupado["lease_owner"] == "w1"
    retomado = processar(conn, evento_padrao(event_id="ev-3"), agora=1065.0, worker="w2")
    assert retomado["efeito"] == "retomado"
    assert retomado["tentativas"] == 1


def test_tres_ciclos_consecutivos_efeito_unico(tmp_path):
    conn = abrir_ledger(tmp_path / "l.sqlite")
    for i, ts in enumerate(["2026-12-31T03:00:00+00:00", "2026-12-31T04:00:00+00:00", "2026-12-31T05:00:00+00:00"]):
        r = processar(conn, evento_padrao(event_id=f"ev-{i}", ocorrido_em=ts, resultado={"r": i}))
        assert r["efeito"] in ("criado", "atualizado")
    itens, eventos = contagem(conn)
    assert itens == 1
    assert eventos == 3
    assert consultar(conn, derivar_chave("ReqSys", "auditoria-GENSPARK-001",
        "ericson-j-santos/reqsys-v2-enterprise-real@1322787f0bc2b0df65ab05a3b5fd1d0fdd05e61d:auditoria"))["tentativas"] == 2


def test_conclusao_exige_evidencia(tmp_path):
    conn = abrir_ledger(tmp_path / "l.sqlite")
    ev = evento_padrao(estado="CONCLUÍDO")
    ev["todo"]["evidencia"] = "readback:issue#999 comentario 1"
    r = processar(conn, ev)
    assert r["efeito"] == "criado"
    assert consultar(conn, r["idempotency_key"])["estado"] == "CONCLUÍDO"
