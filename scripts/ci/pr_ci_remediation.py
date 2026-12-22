#!/usr/bin/env python3
"""Ciclo governado de tratamento de CI para pull requests.

Objetivos:
- localizar PRs abertos com workflows concluídos em falha;
- classificar falha transitória versus determinística/alto risco;
- reexecutar somente falhas transitórias explicitamente permitidas;
- limitar tentativas e impedir loops;
- registrar envelhecimento e estado operacional em relatório/labels.

O script não altera regra de negócio, segredos, banco, segurança nem faz merge.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

LABEL_COLORS = {
    "ci:falhou": "d73a4a",
    "ci:em-tratamento": "fbca04",
    "ci:recuperado": "0e8a16",
    "ci:intervencao-necessaria": "b60205",
    "ci:falha-transitoria": "1d76db",
    "ci:parado": "e99695",
}
MANAGED_LABELS = set(LABEL_COLORS)
SHA40_RE = re.compile(r"^[0-9a-f]{40}$")


@dataclass(frozen=True)
class PullRequest:
    number: int
    title: str
    html_url: str
    head_sha: str
    head_ref: str


@dataclass(frozen=True)
class WorkflowRun:
    id: int
    name: str
    status: str
    conclusion: str
    run_attempt: int
    html_url: str
    updated_at: str


@dataclass(frozen=True)
class RemediationDecision:
    pr_number: int
    pr_url: str
    head_sha: str
    workflow_name: str
    run_id: int
    run_url: str
    conclusion: str
    age_minutes: int
    state: str
    action: str
    reason: str
    rerun_executed: bool


class GitHubTransportError(RuntimeError):
    """Detalhe sanitizado: não carrega resposta HTTP, URL ou segredo."""

    def __init__(self, method: str, status: int | None = None):
        self.method = method if method in {"GET", "POST"} else "OTHER"
        self.status = status
        self.error_code = "github_http_error" if status is not None else "github_connection_error"
        super().__init__(self.error_code)


def github_request(method: str, url: str, token: str, payload: Any | None = None) -> Any:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
        },
    )
    try:
        with urlopen(req, timeout=30) as response:  # noqa: S310 - GitHub URL controlada.
            body = response.read().decode("utf-8")
            return json.loads(body) if body else {}
    except HTTPError as exc:
        raise GitHubTransportError(method, exc.code) from None
    except (URLError, TimeoutError):
        raise GitHubTransportError(method) from None


def api(repo: str, path: str) -> str:
    return f"https://api.github.com/repos/{repo}/{path.lstrip('/')}"


def load_policy(path: Path) -> dict[str, Any]:
    policy = json.loads(path.read_text(encoding="utf-8"))
    required = {"max_rerun_attempts", "age_thresholds_minutes", "transient_conclusions", "rerun_allowlist", "never_auto_remediate_keywords", "labels"}
    missing = required - set(policy)
    if missing:
        raise ValueError(f"Política incompleta: {sorted(missing)}")
    return policy


def parse_timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def age_minutes(updated_at: str, now: datetime | None = None) -> int:
    current = now or datetime.now(timezone.utc)
    return max(0, int((current - parse_timestamp(updated_at)).total_seconds() // 60))


def fetch_open_prs(repo: str, token: str) -> list[PullRequest]:
    payload = github_request("GET", api(repo, "pulls?state=open&per_page=100"), token)
    return [
        PullRequest(
            number=int(item["number"]),
            title=item.get("title") or "",
            html_url=item.get("html_url") or "",
            head_sha=item["head"]["sha"],
            head_ref=item["head"]["ref"],
        )
        for item in payload
        if item.get("head", {}).get("repo", {}).get("full_name") == repo
    ]


def fetch_pull_request(repo: str, token: str, pr_number: int) -> PullRequest | None:
    payload = github_request("GET", api(repo, f"pulls/{int(pr_number)}"), token)
    if payload.get("state") != "open":
        return None
    head = payload.get("head") or {}
    head_repo = head.get("repo") or {}
    if head_repo.get("full_name") != repo:
        return None
    return PullRequest(
        number=int(payload["number"]),
        title=payload.get("title") or "",
        html_url=payload.get("html_url") or "",
        head_sha=head["sha"],
        head_ref=head["ref"],
    )


def select_prs(
    repo: str,
    token: str,
    *,
    pr_number: int | None = None,
    expected_head_sha: str = "",
) -> tuple[list[PullRequest], str | None]:
    if pr_number is None:
        return fetch_open_prs(repo, token), None
    if pr_number <= 0:
        raise ValueError("pr_number_invalido")
    pr = fetch_pull_request(repo, token, pr_number)
    if pr is None:
        return [], "target_pr_not_open_or_same_repo"
    expected = expected_head_sha.strip().lower()
    if expected:
        if not SHA40_RE.fullmatch(expected):
            raise ValueError("head_sha_invalido")
        if pr.head_sha.lower() != expected:
            return [], "stale_workflow_event"
    return [pr], None


def fetch_runs_for_sha(repo: str, token: str, sha: str) -> list[WorkflowRun]:
    query = urlencode({"head_sha": sha, "event": "pull_request", "per_page": 100})
    payload = github_request("GET", api(repo, f"actions/runs?{query}"), token)
    runs: list[WorkflowRun] = []
    for item in payload.get("workflow_runs", []):
        conclusion = item.get("conclusion") or "unknown"
        runs.append(
            WorkflowRun(
                id=int(item["id"]),
                name=item.get("name") or "",
                status=item.get("status") or "unknown",
                conclusion=conclusion,
                run_attempt=int(item.get("run_attempt") or 1),
                html_url=item.get("html_url") or "",
                updated_at=item.get("updated_at") or item.get("created_at") or datetime.now(timezone.utc).isoformat(),
            )
        )
    return runs


def latest_by_workflow(runs: list[WorkflowRun]) -> list[WorkflowRun]:
    latest: dict[str, WorkflowRun] = {}
    for run in sorted(runs, key=lambda item: (item.updated_at, item.id), reverse=True):
        latest.setdefault(run.name, run)
    return list(latest.values())


def classify(run: WorkflowRun, policy: dict[str, Any], *, now: datetime | None = None) -> tuple[str, str, str, int]:
    age = age_minutes(run.updated_at, now)
    if run.status != "completed":
        return "CI_PENDENTE", "none", "workflow_pending", age
    lowered = run.name.lower()
    blocked = any(keyword.lower() in lowered for keyword in policy["never_auto_remediate_keywords"])
    allowlisted = run.name in set(policy["rerun_allowlist"])
    transient = run.conclusion in set(policy["transient_conclusions"])
    max_attempts = int(policy["max_rerun_attempts"])

    if run.conclusion in {"success", "neutral", "skipped"}:
        return "CI_OK", "none", "workflow_ok", age
    if blocked:
        return "INTERVENCAO_NECESSARIA", "escalate", "workflow_high_risk", age
    if run.run_attempt >= max_attempts:
        return "INTERVENCAO_NECESSARIA", "escalate", "max_attempts_reached", age
    if transient and allowlisted:
        return "CORRECAO_AUTOMATICA", "rerun_failed_jobs", "transient_allowlisted", age
    if transient:
        return "INTERVENCAO_NECESSARIA", "escalate", "transient_not_allowlisted", age
    return "INTERVENCAO_NECESSARIA", "escalate", "deterministic_or_unknown", age


def desired_labels(decisions: list[RemediationDecision], policy: dict[str, Any]) -> set[str]:
    if not decisions:
        return {policy["labels"]["recovered"]}
    labels = {policy["labels"]["failed"]}
    if any(item.action == "rerun_failed_jobs" for item in decisions):
        labels |= {policy["labels"]["handling"], policy["labels"]["transient"]}
    if any(item.action == "escalate" for item in decisions):
        labels.add(policy["labels"]["human"])
    stalled = int(policy["age_thresholds_minutes"]["stalled"])
    if any(item.age_minutes >= stalled for item in decisions):
        labels.add(policy["labels"]["stalled"])
    return labels


def ensure_labels(repo: str, token: str) -> None:
    for name, color in LABEL_COLORS.items():
        try:
            github_request("POST", api(repo, "labels"), token, {"name": name, "color": color})
        except GitHubTransportError as exc:
            if exc.status != 422:
                raise


def replace_managed_labels(repo: str, token: str, pr_number: int, desired: set[str]) -> None:
    issue = github_request("GET", api(repo, f"issues/{pr_number}"), token)
    current = {label["name"] for label in issue.get("labels", [])}
    next_labels = sorted((current - MANAGED_LABELS) | desired)
    github_request("POST", api(repo, f"issues/{pr_number}/labels"), token, {"labels": next_labels})


def rerun_failed_jobs(repo: str, token: str, run_id: int) -> None:
    github_request("POST", api(repo, f"actions/runs/{run_id}/rerun-failed-jobs"), token)


def build_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# PR CI Remediation",
        "",
        f"Gerado em: `{report['generated_at']}`",
        f"Modo execução: `{report['execute']}`",
        f"PRs analisados: `{report['prs_scanned']}`",
        f"PRs com falha: `{report['prs_with_failures']}`",
        f"Reexecuções disparadas: `{report['reruns_executed']}`",
        f"Intervenções necessárias: `{report['human_interventions']}`",
        "",
        "## Decisões",
        "",
    ]
    if not report["decisions"]:
        lines.append("- Nenhuma falha ativa encontrada.")
    for item in report["decisions"]:
        lines.append(
            f"- PR #{item['pr_number']} — `{item['workflow_name']}` — `{item['state']}` — "
            f"ação `{item['action']}` — idade `{item['age_minutes']} min` — {item['run_url']}"
        )
    return "\n".join(lines) + "\n"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Ciclo governado de tratamento de CI em PRs.")
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    parser.add_argument("--policy", default=".github/ci-remediation.json")
    parser.add_argument("--output-dir", default="artifacts/pr-ci-remediation")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--skip-labels", action="store_true")
    parser.add_argument("--pr-number", type=int)
    parser.add_argument("--head-sha", default="")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    token = os.environ.get("GITHUB_TOKEN")
    if not token or not args.repo:
        print("GITHUB_TOKEN e --repo/GITHUB_REPOSITORY são obrigatórios", file=sys.stderr)
        return 2

    try:
        return run_cycle(args, token)
    except GitHubTransportError as exc:
        report = {
            "schema_version": "1.0.0",
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "report_status": "transport_failed",
            "producer_run_id": producer_run_id(),
            "execute": bool(args.execute),
            "error_code": exc.error_code,
            "request_method": exc.method,
            "http_status": exc.status,
            "effects_verified": False,
            "reruns_executed": None,
        }
        persist_report(
            Path(args.output_dir), report,
            "# PR CI Remediation\n\nFalha de transporte: efeitos não verificados.\n",
        )
        print(json.dumps(report, sort_keys=True))
        return 2


def producer_run_id() -> int | None:
    value = os.environ.get("GITHUB_RUN_ID", "")
    return int(value) if value.isascii() and value.isdigit() and 0 < len(value) <= 20 and int(value) > 0 else None


def persist_report(output: Path, report: dict[str, Any], summary: str) -> None:
    output.mkdir(parents=True, exist_ok=True)
    target = output / "report.json"
    temporary = output / ".report.json.tmp"
    temporary.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(target)
    if json.loads(target.read_text(encoding="utf-8")) != report:
        raise RuntimeError("remediation_receipt_readback_mismatch")
    (output / "summary.md").write_text(summary, encoding="utf-8")


def run_cycle(args: argparse.Namespace, token: str) -> int:
    policy = load_policy(Path(args.policy))
    prs, skipped_reason = select_prs(
        args.repo,
        token,
        pr_number=args.pr_number,
        expected_head_sha=args.head_sha,
    )
    all_decisions: list[RemediationDecision] = []
    reruns = 0
    interventions = 0

    if args.execute and not args.skip_labels and prs:
        ensure_labels(args.repo, token)

    pending_prs = 0
    for pr in prs:
        latest_runs = latest_by_workflow(fetch_runs_for_sha(args.repo, token, pr.head_sha))
        pending_runs = [run for run in latest_runs if run.status != "completed"]
        if pending_runs:
            pending_prs += 1
        failed_runs = [
            run for run in latest_runs
            if run.status == "completed" and run.conclusion not in {"success", "neutral", "skipped"}
        ]
        pr_decisions: list[RemediationDecision] = []
        for run in failed_runs:
            state, action, reason, age = classify(run, policy)
            executed = False
            if args.execute and action == "rerun_failed_jobs":
                rerun_failed_jobs(args.repo, token, run.id)
                executed = True
                reruns += 1
            if action == "escalate":
                interventions += 1
            pr_decisions.append(
                RemediationDecision(
                    pr_number=pr.number,
                    pr_url=pr.html_url,
                    head_sha=pr.head_sha,
                    workflow_name=run.name,
                    run_id=run.id,
                    run_url=run.html_url,
                    conclusion=run.conclusion,
                    age_minutes=age,
                    state=state,
                    action=action,
                    reason=reason,
                    rerun_executed=executed,
                )
            )
        all_decisions.extend(pr_decisions)
        if args.execute and not args.skip_labels and not pending_runs:
            replace_managed_labels(args.repo, token, pr.number, desired_labels(pr_decisions, policy))

    report = {
        "schema_version": "1.0.0",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "report_status": "completed",
        "producer_run_id": producer_run_id(),
        "execute": bool(args.execute),
        "target_pr_number": args.pr_number,
        "target_head_sha": args.head_sha or None,
        "skipped_reason": skipped_reason,
        "prs_scanned": len(prs),
        "prs_pending": pending_prs,
        "prs_with_failures": len({item.pr_number for item in all_decisions}),
        "reruns_executed": reruns,
        "human_interventions": interventions,
        "decisions": [asdict(item) for item in all_decisions],
    }
    persist_report(Path(args.output_dir), report, build_markdown(report))
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
