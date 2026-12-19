#!/usr/bin/env python3
"""Build sanitized evidence from portable ReqSys DEV runner lease probes."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any


class PoolAuditError(RuntimeError):
    pass


def load_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise PoolAuditError(f"json_object_required:{path}")
    return value


def _labels(runner: dict[str, Any]) -> list[str]:
    result: list[str] = []
    for item in runner.get("labels") or []:
        name = item.get("name") if isinstance(item, dict) else item
        if isinstance(name, str) and name.strip():
            result.append(name.strip())
    return sorted(set(result), key=str.casefold)


PROBE_NAME_PREFIX = "ReqSys DEV runner lease probe"

_SHA40 = re.compile(r"^[0-9a-f]{40}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_CLOCK_SKEW = timedelta(seconds=300)


def proof_digest(proof: dict[str, Any]) -> str:
    """SHA-256 of the canonical proof body, excluding the digest field itself.

    This is an integrity check against transport corruption only. Authenticity
    comes from the audit fetching the run, jobs and artifact from the GitHub
    API of the authorized private orchestrator repository, never from the
    proof file alone.
    """
    body = {key: value for key, value in proof.items() if key != "evidence_sha256"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def validate_external_proof(
    policy: dict[str, Any],
    proof: dict[str, Any] | None,
    run: dict[str, Any] | None,
    jobs_payload: dict[str, Any] | None,
    *,
    expected_sha: str | None,
    local_runner_names: set[str],
    now: datetime,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Validate second-host proof emitted by the private orchestrator.

    Fail-closed: any missing, expired, mismatched or unauthorized element
    rejects the proof and it does not count as capacity. Absence of proof is
    not an error; it preserves the local-only behavior.
    """
    summary: dict[str, Any] = {"status": "absent", "counted": False}
    if proof is None:
        return None, summary

    def reject(reason: str) -> tuple[None, dict[str, Any]]:
        summary.update({"status": "rejected", "reason": reason})
        return None, summary

    contract = policy.get("external_host_proof")
    if not isinstance(contract, dict) or contract.get("enabled") is not True:
        return reject("external_proof_not_enabled")
    if not isinstance(proof, dict) or proof.get("schema_version") != 1 or isinstance(proof.get("schema_version"), bool):
        return reject("proof_schema_invalid")
    if proof.get("proof_type") != "second_host_execution":
        return reject("proof_type_invalid")
    digest = proof.get("evidence_sha256")
    if not isinstance(digest, str) or not _SHA256.match(digest) or digest != proof_digest(proof):
        return reject("proof_digest_mismatch")

    authorized_repo = contract.get("authorized_repository")
    authorized_workflow = contract.get("authorized_workflow_path")
    if not isinstance(run, dict):
        return reject("orchestrator_run_missing")
    repository = run.get("repository")
    repo_name = repository.get("full_name") if isinstance(repository, dict) else None
    if repo_name != authorized_repo or run.get("path") != authorized_workflow:
        return reject("proof_origin_unauthorized")
    if run.get("status") != "completed" or run.get("conclusion") != "success":
        return reject("orchestrator_run_not_successful")
    if run.get("head_branch") != contract.get("authorized_head_branch"):
        return reject("proof_branch_unauthorized")
    authorized_events = contract.get("authorized_events")
    if not isinstance(authorized_events, list) or run.get("event") not in authorized_events:
        return reject("proof_event_unauthorized")
    if proof.get("orchestrator_repository") != authorized_repo:
        return reject("proof_origin_unauthorized")
    if proof.get("run_id") != run.get("id") or not isinstance(proof.get("run_id"), int):
        return reject("proof_run_mismatch")
    orchestrator_sha = proof.get("orchestrator_sha")
    if (
        not isinstance(orchestrator_sha, str)
        or not _SHA40.match(orchestrator_sha)
        or run.get("head_sha") != orchestrator_sha
    ):
        return reject("proof_orchestrator_sha_mismatch")

    if proof.get("reqsys_repository") != contract.get("reqsys_repository"):
        return reject("proof_reqsys_repository_mismatch")
    if not expected_sha or not _SHA40.match(expected_sha):
        return reject("expected_sha_missing")
    if proof.get("reqsys_sha") != expected_sha:
        return reject("proof_reqsys_sha_mismatch")
    environment = str(proof.get("environment") or "").casefold()
    forbidden = {str(item).casefold() for item in policy.get("forbidden_environments") or []}
    if environment != str(policy.get("environment") or "dev").casefold() or environment in forbidden:
        return reject("proof_environment_mismatch")

    host_id = proof.get("host_id")
    allowed_hosts = contract.get("allowed_hosts")
    if not isinstance(host_id, str) or not host_id.strip():
        return reject("proof_host_missing")
    pinned = None
    if isinstance(allowed_hosts, list):
        for entry in allowed_hosts:
            if isinstance(entry, dict) and entry.get("host_id") == host_id:
                pinned = entry
                break
    if pinned is None:
        return reject("proof_host_not_allowlisted")
    runner_name = str(proof.get("runner_name") or "").strip()
    if not runner_name:
        return reject("proof_runner_missing")
    if runner_name != pinned.get("runner_name") or proof.get("job_name") != pinned.get("job_name"):
        return reject("proof_host_runner_mismatch")
    if runner_name.casefold() in local_runner_names or host_id.casefold() in local_runner_names:
        return reject("proof_host_reused")

    if not str(proof.get("lease_id") or "").strip():
        return reject("proof_lease_missing")
    fencing = proof.get("fencing_token")
    if not isinstance(fencing, int) or isinstance(fencing, bool) or fencing <= 0:
        return reject("proof_fencing_invalid")

    max_age = contract.get("max_age_seconds")
    if not isinstance(max_age, int) or isinstance(max_age, bool) or max_age <= 0 or max_age > 3600:
        return reject("external_proof_max_age_invalid")
    issued = _parse_time(proof.get("issued_at"))
    expires = _parse_time(proof.get("expires_at"))
    if issued is None or expires is None or expires <= issued:
        return reject("proof_window_invalid")
    if (expires - issued).total_seconds() > max_age:
        return reject("proof_window_too_long")
    if now < issued - _CLOCK_SKEW:
        return reject("proof_not_yet_valid")
    if now > expires or (now - issued).total_seconds() > max_age:
        return reject("proof_expired")

    jobs = jobs_payload.get("jobs") if isinstance(jobs_payload, dict) else None
    if not isinstance(jobs, list):
        return reject("orchestrator_jobs_missing")
    job_name = proof.get("job_name")
    matched = None
    for raw in jobs:
        if not isinstance(raw, dict):
            continue
        if raw.get("name") == job_name and str(raw.get("runner_name") or "").strip() == runner_name:
            matched = raw
            break
    if matched is None or matched.get("run_id") != run.get("id"):
        return reject("proof_job_mismatch")
    required_labels = pinned.get("required_labels")
    job_label_keys = {item.casefold() for item in _labels(matched)}
    if (
        not isinstance(required_labels, list)
        or not required_labels
        or not all(isinstance(item, str) and item.casefold() in job_label_keys for item in required_labels)
    ):
        return reject("proof_job_labels_mismatch")
    if matched.get("status") != "completed" or matched.get("conclusion") != "success":
        return reject("proof_job_not_successful")
    completed = _parse_time(matched.get("completed_at"))
    if completed is None or completed < issued - _CLOCK_SKEW or completed > expires + _CLOCK_SKEW:
        return reject("proof_job_window_mismatch")
    # Freshness is anchored on the API-reported job completion, not only on
    # timestamps asserted by the emitter.
    if completed > now + _CLOCK_SKEW or (now - completed).total_seconds() > max_age:
        return reject("proof_expired")

    host_hash = hashlib.sha256(host_id.encode("utf-8")).hexdigest()[:16]
    candidate = {
        "name": "external-second-host",
        "jobs": [str(job_name)],
        "status": "completed",
        "conclusion": "success",
        "labels": [],
        "missing_labels": [],
        "eligible": True,
        "source": "external_orchestrator",
        "host_id_sha256_16": host_hash,
        "run_id": proof["run_id"],
    }
    summary.update(
        {
            "status": "accepted",
            "counted": True,
            "host_id_sha256_16": host_hash,
            "run_id": proof["run_id"],
            "orchestrator_repository": authorized_repo,
            "expires_at": proof.get("expires_at"),
        }
    )
    return candidate, summary


def audit(
    policy: dict[str, Any],
    jobs_payload: dict[str, Any],
    *,
    external_proof: dict[str, Any] | None = None,
    external_run: dict[str, Any] | None = None,
    external_jobs: dict[str, Any] | None = None,
    expected_sha: str | None = None,
    now: datetime | None = None,
    external_fetch_failed: bool = False,
) -> dict[str, Any]:
    profile_name = policy.get("monitor_profile")
    profiles = policy.get("profiles")
    if not isinstance(profile_name, str) or not isinstance(profiles, dict):
        raise PoolAuditError("monitor_profile_invalid")
    profile = profiles.get(profile_name)
    if not isinstance(profile, dict):
        raise PoolAuditError("monitor_profile_invalid")
    required = profile.get("runner_labels")
    if not isinstance(required, list) or not required or not all(isinstance(item, str) and item for item in required):
        raise PoolAuditError("profile_runner_labels_invalid")
    minimum = policy.get("minimum_online_runners")
    if not isinstance(minimum, int) or minimum < 2:
        raise PoolAuditError("minimum_online_runners_invalid")
    jobs = jobs_payload.get("jobs")
    if not isinstance(jobs, list):
        raise PoolAuditError("workflow_jobs_invalid")

    required_by_key = {item.casefold(): item for item in required}
    candidates_by_name: dict[str, dict[str, Any]] = {}
    findings: list[dict[str, Any]] = []
    probe_jobs: list[dict[str, Any]] = []

    for raw in jobs:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "")
        if not name.startswith(f"{PROBE_NAME_PREFIX} ("):
            continue
        probe_jobs.append(raw)

    if len(probe_jobs) < minimum:
        findings.append(
            {
                "type": "probe_jobs_missing",
                "observed": len(probe_jobs),
                "required": minimum,
            }
        )

    assigned_probe_jobs = 0
    successful_probe_jobs = 0
    for raw in probe_jobs:
        job_name = str(raw.get("name") or "unknown")
        runner_name = str(raw.get("runner_name") or "").strip()
        labels = _labels(raw)
        label_keys = {item.casefold() for item in labels}
        missing = [label for key, label in required_by_key.items() if key not in label_keys]
        status = str(raw.get("status") or "unknown").casefold()
        conclusion = str(raw.get("conclusion") or "").casefold()
        if runner_name:
            assigned_probe_jobs += 1
        else:
            findings.append({"type": "probe_unassigned", "job": job_name, "status": status})
        if status != "completed":
            findings.append({"type": "probe_incomplete", "job": job_name, "status": status})
        elif conclusion != "success":
            findings.append({"type": "probe_failed", "job": job_name, "conclusion": conclusion or "unknown"})
        runner = {
            "name": runner_name or "unassigned",
            "jobs": [job_name],
            "status": status,
            "conclusion": conclusion or None,
            "labels": labels,
            "missing_labels": missing,
            "eligible": bool(runner_name) and status == "completed" and conclusion == "success" and not missing,
        }
        if missing:
            findings.append(
                {
                    "type": "runner_labels_mismatch",
                    "runner": runner["name"],
                    "job": job_name,
                    "missing_labels": missing,
                }
            )
        if runner["eligible"]:
            successful_probe_jobs += 1
            key = runner_name.casefold()
            existing = candidates_by_name.get(key)
            if existing is None:
                candidates_by_name[key] = runner
            else:
                existing["jobs"].append(job_name)

    candidates = sorted(candidates_by_name.values(), key=lambda item: item["name"].casefold())
    local_eligible = len(candidates)
    external_candidate, external_summary = validate_external_proof(
        policy,
        external_proof,
        external_run,
        external_jobs,
        expected_sha=expected_sha,
        local_runner_names={name.casefold() for name in candidates_by_name},
        now=now or datetime.now(UTC),
    )
    if external_candidate is not None:
        candidates.append(external_candidate)
    elif external_proof is None and external_fetch_failed:
        external_summary = {"status": "fetch_failed", "counted": False}
    online_eligible = len(candidates)
    if successful_probe_jobs >= minimum and local_eligible < minimum and online_eligible < minimum:
        findings.append(
            {
                "type": "probe_runner_reused",
                "successful_probe_jobs": successful_probe_jobs,
                "distinct_runners": online_eligible,
            }
        )
    if online_eligible < minimum:
        findings.append(
            {
                "type": "insufficient_online_runners",
                "observed": online_eligible,
                "required": minimum,
            }
        )

    return {
        "schema_version": 1,
        "generated_at": datetime.now(UTC).isoformat(),
        "pool": policy.get("pool"),
        "environment": "dev",
        "monitored_profile": profile_name,
        "status": "passed" if not findings else "degraded",
        "minimum_online_runners": minimum,
        "online_eligible_runners": online_eligible,
        "probe_jobs_observed": len(probe_jobs),
        "probe_jobs_assigned": assigned_probe_jobs,
        "probe_jobs_successful": successful_probe_jobs,
        "candidate_runners": candidates,
        "external_host_proof": external_summary,
        "findings": findings,
        "mode": "report_only",
        "mutated": False,
        "deploy_performed": False,
        "production_touched": False,
    }


def load_external(path: Path | None) -> dict[str, Any] | None:
    """Malformed external evidence is rejected by the audit, with evidence
    still generated, instead of crashing before the report exists."""
    if path is None:
        return None
    try:
        return load_object(path)
    except Exception:  # noqa: BLE001 - rejected downstream as invalid schema.
        return {"schema_version": 0}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--policy", type=Path, default=Path("config/reqsys-dev-runner-pool.json"))
    parser.add_argument("--jobs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--external-proof", type=Path)
    parser.add_argument("--external-run", type=Path)
    parser.add_argument("--external-jobs", type=Path)
    parser.add_argument("--expected-sha")
    parser.add_argument("--external-fetch-failed", action="store_true")
    args = parser.parse_args()
    try:
        result = audit(
            load_object(args.policy),
            load_object(args.jobs),
            external_proof=load_external(args.external_proof),
            external_run=load_external(args.external_run),
            external_jobs=load_external(args.external_jobs),
            expected_sha=args.expected_sha,
            external_fetch_failed=args.external_fetch_failed,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({"status": result["status"], "online_eligible_runners": result["online_eligible_runners"]}))
        return 0
    except Exception as exc:  # noqa: BLE001 - CLI must fail closed on malformed external inventory.
        print(json.dumps({"status": "blocked", "reason": str(exc)[:500], "production_touched": False}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
