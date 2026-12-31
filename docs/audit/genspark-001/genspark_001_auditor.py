#!/usr/bin/env python3
"""Integração parametrizável GENSPARK-001 → ReqSys (somente leitura, custo zero, offline).

Contrato de entrada (demanda), contrato de saída (resultado), idempotência e
retenção de reserva (lease) em SQLite local. Não faz rede, não abre issue, não
comita, não dispara workflow — apenas prepara e registra o resultado para envio
manual pelo responsável.

Uso:
    python genspark_001_auditor.py --entrada demanda.json --ledger ledger.sqlite
    python genspark_001_auditor.py --entrada demanda.json --ledger ledger.sqlite --auto
    python genspark_001_auditor.py --auto
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0"
ESTADOS = {"PENDENTE", "EM ANDAMENTO", "BLOQUEADO", "CONCLUÍDO", "CANCELADO"}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS item (
  idempotency_key TEXT PRIMARY KEY,
  projeto TEXT NOT NULL,
  tipo TEXT NOT NULL,
  external_id TEXT NOT NULL,
  estado TEXT NOT NULL,
  revisao TEXT,
  correlation_id TEXT,
  event_id_atual TEXT,
  tentativas INTEGER NOT NULL DEFAULT 0,
  lease_owner TEXT,
  lease_expira_em REAL,
  resultado_json TEXT,
  criado_em TEXT NOT NULL,
  atualizado_em TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evento (
  event_id TEXT PRIMARY KEY,
  idempotency_key TEXT NOT NULL,
  payload_sha TEXT NOT NULL,
  correlation_id TEXT NOT NULL,
  recebido_em TEXT NOT NULL,
  efeito TEXT NOT NULL
);
"""


def agora_iso(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts if ts is not None else time.time(), timezone.utc).isoformat()


def derivar_chave(projeto: str, tipo: str, external_id: str) -> str:
    """Mesma regra do TodoEvent v1: SHA-256(projeto|tipo|external_id)."""
    raw = f"{projeto.strip().lower()}|{tipo.strip().lower()}|{external_id.strip().lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def derivar_external_id(repositorio: str, revisao: str, escopo: str) -> str:
    """Mesma demanda + mesma revisão reutilizam; nova revisão exigem nova validação."""
    return f"{repositorio.strip().lower()}@{revisao.strip().lower()}:{escopo.strip().lower()}"


def montar_evento(
    demanda: str,
    repositorio: str,
    revisao: str,
    escopo: str,
    resultado: dict[str, Any] | None = None,
    event_id: str | None = None,
    correlation_id: str | None = None,
    estado: str = "PENDENTE",
    ocorrido_em: str | None = None,
) -> dict[str, Any]:
    """Monta um TodoEvent v1 para a auditoria (contrato de entrada)."""
    external_id = derivar_external_id(repositorio, revisao, escopo)
    idempotency_key = derivar_chave("reqsys", f"auditoria-{demanda}", external_id)
    ev_id = event_id or hashlib.sha256(
        f"{demanda}|{external_id}|{ocorrido_em or ''}".encode("utf-8")
    ).hexdigest()[:32]
    return {
        "schema_version": SCHEMA_VERSION,
        "event_id": ev_id,
        "event_type": "todo.created" if resultado is None else "todo.evidence.updated",
        "occurred_at": ocorrido_em or agora_iso(),
        "correlation_id": correlation_id or ev_id,
        "idempotency_key": idempotency_key,
        "project": "ReqSys",
        "todo": {
            "demanda": demanda,
            "repositorio": repositorio,
            "revisao": revisao,
            "escopo": escopo,
            "status": estado,
        },
        "resultado": resultado,
    }


def validar_evento(evento: dict[str, Any]) -> None:
    obrigatorios = (
        "schema_version",
        "event_id",
        "event_type",
        "occurred_at",
        "correlation_id",
        "idempotency_key",
        "project",
        "todo",
    )
    faltando = [c for c in obrigatorios if c not in evento]
    if faltando:
        raise ValueError("campos obrigatórios ausentes: " + ", ".join(faltando))
    if evento["schema_version"] != SCHEMA_VERSION:
        raise ValueError("schema_version deve ser 1.0")
    todo = evento["todo"]
    status = todo.get("status")
    if status not in ESTADOS:
        raise ValueError(f"estado inválido: {status}")
    if status == "CONCLUÍDO":
        if not todo.get("evidencia"):
            raise ValueError("CONCLUÍDO exige evidencia")
    if status == "BLOQUEADO":
        if not todo.get("causa") or not todo.get("proxima_acao"):
            raise ValueError("BLOQUEADO exige causa e proxima_acao")
    if "repositorio" not in todo or "revisao" not in todo:
        raise ValueError("todo exige repositorio e revisao")


def abrir_ledger(caminho: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(caminho))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA_SQL)
    conn.commit()
    return conn


def _payload_sha(evento: dict[str, Any]) -> str:
    base = {k: v for k, v in evento.items() if k != "occurred_at"}
    return hashlib.sha256(json.dumps(base, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def processar(
    conn: sqlite3.Connection,
    evento: dict[str, Any],
    agora: float | None = None,
    worker: str = "genspark-001",
    lease_ttl: float = 60.0,
) -> dict[str, Any]:
    """Processa um evento com idempotência e reserva (lease).

    Devolve o efeito: criado | atualizado | replay_sem_escrita | ocupado | conflito.
    Levanta ValueError para evento inválido e ConflitoEvento para event_id repetido
    com conteúdo diferente.
    """
    validar_evento(evento)
    ts = agora if agora is not None else time.time()
    agora_txt = agora_iso(ts)
    chave = evento["idempotency_key"]
    ev_id = evento["event_id"]
    sha = _payload_sha(evento)

    linha_ev = conn.execute(
        "SELECT payload_sha, efeito FROM evento WHERE event_id = ?", (ev_id,)
    ).fetchone()
    if linha_ev is not None:
        if linha_ev[0] != sha:
            raise ConflitoEvento(f"event_id {ev_id} já persistido com conteúdo diferente")
        return {"efeito": "replay_sem_escrita", "event_id": ev_id, "idempotency_key": chave}

    item = conn.execute(
        "SELECT estado, lease_owner, lease_expira_em, tentativas, event_id_atual FROM item WHERE idempotency_key = ?",
        (chave,),
    ).fetchone()

    efeito = "criado"
    tentativas = 0
    if item is not None:
        estado_ant, lease_owner, lease_exp, tentativas, ev_ant = item
        if lease_owner and lease_owner != worker and lease_exp and lease_exp > ts:
            return {
                "efeito": "ocupado",
                "event_id": ev_id,
                "idempotency_key": chave,
                "lease_owner": lease_owner,
                "lease_expira_em": lease_exp,
            }
        # mesma sessão que já detém o lease continua o item; outra sessão só
        # retoma depois que o lease expira (caso acima já devolveu "ocupado").
        efeito = "retomado" if (lease_owner and lease_owner != worker) else "atualizado"
        tentativas = tentativas + 1

    todo = evento["todo"]
    resultado_json = json.dumps(evento.get("resultado") or {}, ensure_ascii=False)
    lease_expira = ts + lease_ttl if efeito in ("criado", "atualizado", "retomado") else None

    conn.execute(
        """
        INSERT INTO item (idempotency_key, projeto, tipo, external_id, estado, revisao,
                          correlation_id, event_id_atual, tentativas, lease_owner,
                          lease_expira_em, resultado_json, criado_em, atualizado_em)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(idempotency_key) DO UPDATE SET
          estado = excluded.estado,
          revisao = excluded.revisao,
          correlation_id = excluded.correlation_id,
          event_id_atual = excluded.event_id_atual,
          tentativas = excluded.tentativas,
          lease_owner = excluded.lease_owner,
          lease_expira_em = excluded.lease_expira_em,
          resultado_json = excluded.resultado_json,
          atualizado_em = excluded.atualizado_em
        """,
        (
            chave,
            evento["project"],
            f"auditoria-{todo.get('demanda', '')}",
            derivar_external_id(todo["repositorio"], todo["revisao"], todo.get("escopo", "")),
            todo["status"],
            todo["revisao"],
            evento["correlation_id"],
            ev_id,
            tentativas,
            worker,
            lease_expira,
            resultado_json,
            agora_txt,
            agora_txt,
        ),
    )
    conn.execute(
        "INSERT INTO evento (event_id, idempotency_key, payload_sha, correlation_id, recebido_em, efeito) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (ev_id, chave, sha, evento["correlation_id"], agora_txt, efeito),
    )
    conn.commit()
    return {"efeito": efeito, "event_id": ev_id, "idempotency_key": chave, "tentativas": tentativas}


class ConflitoEvento(ValueError):
    """Mesmo event_id com conteúdo diferente (semântica 409 do runtime)."""


def liberar_lease(conn: sqlite3.Connection, idempotency_key: str, worker: str) -> bool:
    cur = conn.execute(
        "UPDATE item SET lease_owner = NULL, lease_expira_em = NULL, atualizado_em = ? "
        "WHERE idempotency_key = ? AND lease_owner = ?",
        (agora_iso(), idempotency_key, worker),
    )
    conn.commit()
    return cur.rowcount == 1


def consultar(conn: sqlite3.Connection, idempotency_key: str) -> dict[str, Any] | None:
    linha = conn.execute(
        "SELECT estado, revisao, event_id_atual, tentativas, lease_owner, lease_expira_em, resultado_json "
        "FROM item WHERE idempotency_key = ?",
        (idempotency_key,),
    ).fetchone()
    if linha is None:
        return None
    return {
        "estado": linha[0],
        "revisao": linha[1],
        "event_id_atual": linha[2],
        "tentativas": linha[3],
        "lease_owner": linha[4],
        "lease_expira_em": linha[5],
        "resultado": json.loads(linha[6]) if linha[6] else None,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Integração parametrizável GENSPARK-001")
    ap.add_argument("--entrada", help="arquivo JSON com a demanda")
    ap.add_argument("--saida", help="arquivo JSON de saída")
    ap.add_argument("--ledger", default="ledger.sqlite")
    ap.add_argument("--worker", default="genspark-001")
    ap.add_argument("--auto", action="store_true", help="usa a demanda padrão de exemplo")
    args = ap.parse_args(argv)

    if args.entrada:
        dados = json.loads(Path(args.entrada).read_text(encoding="utf-8"))
    elif args.auto:
        dados = {
            "demanda": "GENSPARK-001",
            "repositorio": "ericson-j-santos/reqsys-v2-enterprise-real",
            "revisao": "1322787f0bc2b0df65ab05a3b5fd1d0fdd05e61d",
            "escopo": "auditoria",
            "estado": "PENDENTE",
        }
    else:
        ap.error("informe --entrada ou --auto")

    evento = montar_evento(
        demanda=dados.get("demanda", "GENSPARK-001"),
        repositorio=dados["repositorio"],
        revisao=dados["revisao"],
        escopo=dados.get("escopo", "auditoria"),
        resultado=dados.get("resultado"),
        estado=dados.get("estado", "PENDENTE"),
        event_id=dados.get("event_id"),
        correlation_id=dados.get("correlation_id"),
    )
    conn = abrir_ledger(args.ledger)
    efeito = processar(conn, evento, worker=args.worker)
    saida = {
        "efeito": efeito,
        "evento": evento,
        "item": consultar(conn, evento["idempotency_key"]),
    }
    texto = json.dumps(saida, ensure_ascii=False, indent=2)
    if args.saida:
        Path(args.saida).write_text(texto, encoding="utf-8")
    print(texto)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
