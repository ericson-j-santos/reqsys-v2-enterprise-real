from __future__ import annotations

import json
from pathlib import Path

from scripts.operational_alert_intelligence import classify_alert, build_payload
from scripts.unified_operational_event_bus import classify_event, build_payload as build_event_payload
from scripts.unified_operational_signal_consolidator import (
    build_evidence_gate_consolidated,
    build_snapshot,
    evaluate_alert_layer,
    evaluate_event_bus_layer,
    evaluate_mesh_layer,
)


def test_classify_alert_suppresses_informative_success() -> None:
    result = classify_alert("Operational Runtime Mesh Hub", "success")
    assert result["should_alert"] is False
    assert result["alert_type"] == "INFORMATIVE_EVIDENCE"


def test_classify_alert_high_on_failure() -> None:
    result = classify_alert("CI Enterprise Fast", "failure")
    assert result["alert_level"] == "HIGH"
    assert result["alert_type"] == "POTENTIAL_REGRESSION"


def test_classify_event_suppresses_informative_success() -> None:
    result = classify_event("Coordenador Status Consolidator", "success")
    assert result["should_emit"] is False
    assert result["event_class"] == "INFORMATIVE_EVIDENCE"


def test_classify_event_incident_on_failure() -> None:
    result = classify_event("CI Enterprise Fast", "failure")
    assert result["should_emit"] is True
    assert result["event_class"] == "OPERATIONAL_INCIDENT"
    assert result["routing_key"] == "ops.incident"


def test_mesh_layer_from_payload() -> None:
    payload = {
        "mesh": {"event_mesh": "ACTIVE", "operational_risk": "LOW"},
        "alert_intelligence": {"alert_level": "INFO", "action_policy": "OBSERVE"},
    }
    layer = evaluate_mesh_layer(payload)
    assert layer["available"] is True
    assert layer["state"] == "green"


def test_build_snapshot_integrated_chain(tmp_path: Path) -> None:
    mesh_dir = tmp_path / "artifacts/operational-runtime-mesh-hub"
    mesh_dir.mkdir(parents=True)
    (mesh_dir / "operational-runtime-mesh-hub.json").write_text(
        json.dumps(
            {
                "mesh": {"event_mesh": "ACTIVE", "operational_risk": "LOW"},
                "alert_intelligence": {"alert_level": "INFO", "action_policy": "OBSERVE"},
            }
        ),
        encoding="utf-8",
    )

    alert_dir = tmp_path / "artifacts/operational-alert-intelligence"
    alert_dir.mkdir(parents=True)
    (alert_dir / "operational-alert-intelligence.json").write_text(
        json.dumps(
            {
                "should_alert": False,
                "alert_level": "INFO",
                "alert_type": "INFORMATIVE_EVIDENCE",
                "action_policy": "OBSERVE",
            }
        ),
        encoding="utf-8",
    )

    bus_dir = tmp_path / "artifacts/unified-operational-event-bus"
    bus_dir.mkdir(parents=True)
    (bus_dir / "unified-operational-event.json").write_text(
        json.dumps(
            {
                "should_emit": False,
                "event_class": "INFORMATIVE_EVIDENCE",
                "severity": "INFO",
                "routing_key": "ops.informative",
            }
        ),
        encoding="utf-8",
    )

    validation_dir = tmp_path / "artifacts/runtime-validation-consolidator"
    validation_dir.mkdir(parents=True)
    (validation_dir / "runtime-validation-snapshot.json").write_text(
        json.dumps(
            {
                "validation_score": 88,
                "overall_state": "green",
                "domains": {
                    "evidence_gate": {
                        "state": "green",
                        "score": 100,
                        "available": True,
                        "detail": "strict gate passed",
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    snapshot = build_snapshot("owner/repo", "main", root=tmp_path)
    assert snapshot["mesh_integrated"] is True
    assert snapshot["evidence_gate_consolidated"]["consolidated"] is True
    assert snapshot["overall_state"] == "green"


def test_evidence_gate_consolidated_requires_two_layers() -> None:
    mesh = evaluate_mesh_layer(
        {"mesh": {"event_mesh": "ACTIVE", "operational_risk": "LOW"}, "alert_intelligence": {}}
    )
    alert = evaluate_alert_layer(None)
    event = evaluate_event_bus_layer(None)
    runtime = {
        "domains": {
            "evidence_gate": {
                "state": "green",
                "score": 100,
                "available": True,
                "detail": "ok",
            }
        }
    }
    result = build_evidence_gate_consolidated(runtime, mesh, alert, event)
    assert result["consolidated"] is True
    assert result["layers_available"] >= 2


def test_event_payload_contract_fields() -> None:
    payload = build_event_payload("manual", "success", commit="abc123")
    for field in ("generated_at", "source", "status", "confidence_level", "maturity_percent", "operational_risk"):
        assert field in payload


def _write_runtime_validation_snapshot(root: Path, **overrides: object) -> None:
    payload: dict[str, object] = {
        "generated_at": "2026-06-29T21:44:54Z",
        "validation_score": 91,
        "overall_state": "yellow",
        "public_runtime_ready": True,
        "post_merge_ready": False,
        "domains": {
            "evidence_gate": {
                "state": "green",
                "score": 100,
                "available": True,
                "detail": "strict gate passed",
            }
        },
    }
    payload.update(overrides)
    validation_dir = root / "artifacts/runtime-validation-consolidator"
    validation_dir.mkdir(parents=True, exist_ok=True)
    (validation_dir / "runtime-validation-snapshot.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )


def test_checked_in_runtime_validation_without_provenance_is_not_republished(
    tmp_path: Path,
) -> None:
    # Regression for #663: the checked-in June snapshot carries
    # public_runtime_ready=true; without transport provenance for this
    # execution it must be discarded, never republished as current.
    _write_runtime_validation_snapshot(tmp_path)

    snapshot = build_snapshot("owner/repo", "main", root=tmp_path)

    meta = snapshot["sources"]["runtime_validation"]
    assert meta["available"] is False
    assert meta["reason"] == "current_independent_evidence_unverified"
    assert snapshot["evidence_gate_consolidated"]["public_runtime_ready"] is not True
    assert snapshot["evidence_gate_consolidated"]["post_merge_ready"] is not True


def test_runtime_validation_with_provenance_is_used(tmp_path: Path) -> None:
    _write_runtime_validation_snapshot(tmp_path)
    provenance = {
        "runtime_validation": {
            "workflow": "runtime-validation-consolidator.yml",
            "run_id": 123456,
            "run_number": 42,
            "head_sha": "a" * 40,
            "artifact": "runtime-validation-evidence",
        }
    }

    snapshot = build_snapshot("owner/repo", "main", root=tmp_path, provenance=provenance)

    meta = snapshot["sources"]["runtime_validation"]
    assert meta["available"] is True
    assert meta["provenance"]["run_id"] == 123456
    assert meta["provenance"]["artifact"] == "runtime-validation-evidence"
    assert snapshot["evidence_gate_consolidated"]["public_runtime_ready"] is True


def test_runtime_validation_with_invalid_provenance_is_discarded(tmp_path: Path) -> None:
    _write_runtime_validation_snapshot(tmp_path)

    snapshot = build_snapshot(
        "owner/repo",
        "main",
        root=tmp_path,
        provenance={"runtime_validation": {"run_id": 0}},
    )

    assert snapshot["sources"]["runtime_validation"]["available"] is False
    assert snapshot["evidence_gate_consolidated"]["public_runtime_ready"] is not True


def test_checked_in_coordenador_and_observability_without_provenance_are_discarded(
    tmp_path: Path,
) -> None:
    coord_dir = tmp_path / "artifacts/coordenador-status"
    coord_dir.mkdir(parents=True)
    (coord_dir / "coordenador-status.json").write_text(
        json.dumps({"state": "green"}), encoding="utf-8"
    )
    hub_dir = tmp_path / "artifacts/operational-observability-hub"
    hub_dir.mkdir(parents=True)
    (hub_dir / "operational-observability-hub.json").write_text(
        json.dumps({"operational_risk": "low"}), encoding="utf-8"
    )

    snapshot = build_snapshot("owner/repo", "main", root=tmp_path)

    assert snapshot["sources"]["coordenador_status"]["available"] is False
    assert snapshot["sources"]["observability_hub"]["available"] is False
    assert snapshot["cross_runtime_analytics"]["coordenador_state"] is None
