from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from scripts.audit_reqsys_dev_runner_pool import audit, proof_digest

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = ["self-hosted", "Windows", "X64", "reqsys-dev", "reqsys-dev-base-v1"]


NOW = datetime(2026, 12, 19, 23, 0, tzinfo=UTC)
REQSYS_SHA = "1f6d448b1a4bbc6c32c92c77dfbb6feae924a1c8"
ORCHESTRATOR_SHA = "7c764f1ccaa2e7dde9e790dba4e9bef722e75f97"


def policy() -> dict:
    return {
        "pool": "reqsys-dev-pc-pool-v1",
        "environment": "dev",
        "forbidden_environments": ["hml", "stg", "prod", "production"],
        "minimum_online_runners": 2,
        "monitor_profile": "base",
        "profiles": {"base": {"runner_labels": REQUIRED}},
        "external_host_proof": {
            "enabled": True,
            "authorized_repository": "ericson-j-santos/engineering-worker-pool",
            "authorized_workflow_path": ".github/workflows/reqsys-second-host-proof.yml",
            "artifact_name_prefix": "reqsys-second-host-proof-",
            "reqsys_repository": "ericson-j-santos/reqsys-v2-enterprise-real",
            "max_age_seconds": 3600,
            "authorized_head_branch": "main",
            "authorized_events": ["schedule", "workflow_dispatch"],
            "allowed_hosts": [
                {
                    "host_id": "host-noteri-opaque-1",
                    "runner_name": "noteri-private-runner",
                    "job_name": "ReqSys second host proof",
                    "required_labels": ["self-hosted", "reqsys-second-host"],
                }
            ],
        },
    }


def external_proof(**overrides) -> dict:
    issued = NOW - timedelta(minutes=10)
    proof = {
        "schema_version": 1,
        "proof_type": "second_host_execution",
        "orchestrator_repository": "ericson-j-santos/engineering-worker-pool",
        "orchestrator_sha": ORCHESTRATOR_SHA,
        "run_id": 50548347482,
        "job_name": "ReqSys second host proof",
        "runner_name": "noteri-private-runner",
        "host_id": "host-noteri-opaque-1",
        "reqsys_repository": "ericson-j-santos/reqsys-v2-enterprise-real",
        "reqsys_sha": REQSYS_SHA,
        "environment": "dev",
        "lease_id": "lease-20261219-001",
        "fencing_token": 42,
        "issued_at": issued.isoformat(),
        "expires_at": (issued + timedelta(minutes=30)).isoformat(),
    }
    proof.update(overrides)
    proof["evidence_sha256"] = proof_digest(proof)
    return proof


def external_run(**overrides) -> dict:
    run = {
        "id": 50548347482,
        "status": "completed",
        "conclusion": "success",
        "head_sha": ORCHESTRATOR_SHA,
        "path": ".github/workflows/reqsys-second-host-proof.yml",
        "head_branch": "main",
        "event": "schedule",
        "repository": {"full_name": "ericson-j-santos/engineering-worker-pool"},
    }
    run.update(overrides)
    return run


def external_jobs(**overrides) -> dict:
    job = {
        "name": "ReqSys second host proof",
        "runner_name": "noteri-private-runner",
        "status": "completed",
        "conclusion": "success",
        "run_id": 50548347482,
        "labels": ["self-hosted", "Windows", "X64", "reqsys-second-host"],
        "completed_at": (NOW - timedelta(minutes=9)).isoformat(),
    }
    job.update(overrides)
    return {"jobs": [job]}


def audit_with_proof(proof=None, run=None, jobs=None, local=None, **kwargs):
    return audit(
        policy(),
        {"jobs": local if local is not None else [probe(1, "desktop-954"), probe(2, "desktop-954")]},
        external_proof=proof if proof is not None else external_proof(),
        external_run=run if run is not None else external_run(),
        external_jobs=jobs if jobs is not None else external_jobs(),
        expected_sha=kwargs.pop("expected_sha", REQSYS_SHA),
        now=kwargs.pop("now", NOW),
        **kwargs,
    )


def probe(
    slot: int,
    runner_name: str | None,
    *,
    status: str = "completed",
    conclusion: str | None = "success",
    labels: list[str] | None = None,
) -> dict:
    return {
        "id": slot,
        "name": f"ReqSys DEV runner lease probe ({slot})",
        "status": status,
        "conclusion": conclusion,
        "runner_name": runner_name,
        "labels": labels or REQUIRED,
    }


def test_audit_passes_with_two_eligible_online_runners():
    result = audit(policy(), {"jobs": [probe(1, "one"), probe(2, "two")]})

    assert result["status"] == "passed"
    assert result["online_eligible_runners"] == 2
    assert result["monitored_profile"] == "base"
    assert result["findings"] == []
    assert result["mode"] == "report_only"
    assert result["mutated"] is False
    assert result["production_touched"] is False


def test_audit_reports_unassigned_and_label_drift_without_mutation():
    result = audit(
        policy(),
        {
            "jobs": [
                probe(1, "noteri"),
                probe(2, None, status="queued", conclusion=None, labels=REQUIRED[:-1]),
            ]
        },
    )

    assert result["status"] == "degraded"
    assert result["online_eligible_runners"] == 1
    assert {item["type"] for item in result["findings"]} == {
        "probe_unassigned",
        "probe_incomplete",
        "runner_labels_mismatch",
        "insufficient_online_runners",
    }
    assert result["deploy_performed"] is False
    assert result["production_touched"] is False


def test_audit_rejects_two_successful_leases_served_by_one_runner():
    result = audit(policy(), {"jobs": [probe(1, "one"), probe(2, "one")]})

    assert result["status"] == "degraded"
    assert result["online_eligible_runners"] == 1
    assert {item["type"] for item in result["findings"]} == {
        "probe_runner_reused",
        "insufficient_online_runners",
    }


def test_valid_external_second_host_proof_counts():
    result = audit_with_proof()

    assert result["status"] == "passed"
    assert result["online_eligible_runners"] == 2
    assert result["external_host_proof"]["status"] == "accepted"
    assert result["external_host_proof"]["counted"] is True
    assert {item.get("source") for item in result["candidate_runners"]} == {None, "external_orchestrator"}


def test_external_proof_from_same_runner_does_not_count_twice():
    result = audit_with_proof(
        proof=external_proof(runner_name="desktop-954"),
        jobs=external_jobs(runner_name="desktop-954"),
    )

    assert result["status"] == "degraded"
    assert result["online_eligible_runners"] == 1
    assert result["external_host_proof"] == {
        "status": "rejected",
        "counted": False,
        "reason": "proof_host_runner_mismatch",
    }


def test_external_proof_with_divergent_sha_or_environment_is_refused():
    sha_result = audit_with_proof(proof=external_proof(reqsys_sha="0" * 40))
    env_result = audit_with_proof(proof=external_proof(environment="prod"))

    assert sha_result["external_host_proof"]["reason"] == "proof_reqsys_sha_mismatch"
    assert sha_result["online_eligible_runners"] == 1
    assert env_result["external_host_proof"]["reason"] == "proof_environment_mismatch"
    assert env_result["online_eligible_runners"] == 1


def test_expired_external_proof_is_refused():
    issued = NOW - timedelta(hours=2)
    proof = external_proof(
        issued_at=issued.isoformat(),
        expires_at=(issued + timedelta(minutes=30)).isoformat(),
    )
    result = audit_with_proof(proof=proof)

    assert result["status"] == "degraded"
    assert result["external_host_proof"]["reason"] == "proof_expired"
    assert result["online_eligible_runners"] == 1


def test_unauthorized_origin_or_host_is_refused():
    origin = audit_with_proof(
        run=external_run(repository={"full_name": "someone/else"}),
    )
    host = audit_with_proof(proof=external_proof(host_id="host-unknown"))

    assert origin["external_host_proof"]["reason"] == "proof_origin_unauthorized"
    assert origin["online_eligible_runners"] == 1
    assert host["external_host_proof"]["reason"] == "proof_host_not_allowlisted"
    assert host["online_eligible_runners"] == 1


def test_renamed_runner_on_same_pc_and_unauthorized_branch_are_refused():
    renamed = audit_with_proof(
        proof=external_proof(runner_name="desktop-954-private"),
        jobs=external_jobs(runner_name="desktop-954-private"),
    )
    branch = audit_with_proof(run=external_run(head_branch="feature/x"))
    labels = audit_with_proof(jobs=external_jobs(labels=["ubuntu"]))

    assert renamed["external_host_proof"]["reason"] == "proof_host_runner_mismatch"
    assert renamed["online_eligible_runners"] == 1
    assert branch["external_host_proof"]["reason"] == "proof_branch_unauthorized"
    assert labels["external_host_proof"]["reason"] == "proof_job_labels_mismatch"


def test_absent_external_proof_keeps_current_behavior():
    result = audit(policy(), {"jobs": [probe(1, "one"), probe(2, "one")]})

    assert result["status"] == "degraded"
    assert result["online_eligible_runners"] == 1
    assert result["external_host_proof"] == {"status": "absent", "counted": False}
    assert {item["type"] for item in result["findings"]} == {
        "probe_runner_reused",
        "insufficient_online_runners",
    }


def test_monitor_workflow_is_scheduled_read_only_and_evidence_backed():
    raw = (ROOT / ".github/workflows/self-hosted-runner-governance-guard.yml").read_text(encoding="utf-8")
    configured = json.loads((ROOT / "config/reqsys-dev-runner-pool.json").read_text(encoding="utf-8"))

    assert configured["minimum_online_runners"] == 2
    assert configured["monitor_profile"] == "base"
    assert configured["external_host_proof"]["authorized_repository"] == (
        "ericson-j-santos/engineering-worker-pool"
    )
    # Fail-closed until the owner pins the verified second-host identity.
    assert configured["external_host_proof"]["allowed_hosts"] == []
    assert 'cron: "*/30 * * * *"' in raw
    assert "actions: read" in raw
    assert "contents: read" in raw
    assert "issues: write" not in raw
    assert "ReqSys DEV runner lease probe" in raw
    assert "matrix:" in raw
    assert "slot: [1, 2]" in raw
    # Keep the existing portable lease monitor independent from admin inventory.
    lease_jobs = raw.split("\n  probe-pool:\n", 1)[1].split(
        "\n  runner-pool-label-reconcile:\n", 1)[0]
    assert "permission-administration: read" not in lease_jobs
    assert "GH_TOKEN: ${{ github.token }}" in raw
    assert "/actions/runs/${GITHUB_RUN_ID}/jobs?filter=latest" in raw
    assert "GH_PAT_ACTIONS" not in raw
    assert "audit_reqsys_dev_runner_pool.py" in raw
    assert "repositories: engineering-worker-pool" in raw
    assert "permission-actions: read" in raw
    assert "permission-administration: write" in raw  # only the pre-existing reconcile job
    assert raw.count("permission-administration: write") == 1
    assert "reqsys-second-host-proof.yml/runs?branch=main" in raw
    assert """if [ "$status" != "passed" ]; then
            echo "::error::ReqSys DEV runner pool is degraded; inspect the sanitized evidence artifact."
            exit 1
          fi""" in raw
    assert "Mode: `report_only`" in raw
    assert "Production touched: `false`" in raw
    assert "actions/upload-artifact@043fb46d1a93c77aae656e7c1c64a875d1fc6a0a" in raw
