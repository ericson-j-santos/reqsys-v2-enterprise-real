#!/usr/bin/env python3
"""Supervisor idempotente do runtime público DEV no PC24x7.

Mantém containers, Cloudflare Quick Tunnels e o locator público assinado.
Política econômica: custo adicional zero; Tailscale, DuckDNS e NPort não
fazem parte da rota crítica.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

try:
    from scripts import self_hosted_dev_maintenance as portable_dev
except ModuleNotFoundError:
    import self_hosted_dev_maintenance as portable_dev

ROOT = Path(__file__).resolve().parents[1]
PUBLIC_TUNNEL = ROOT / "scripts" / "pc24x7_public_dev_tunnel.py"
LOCATOR_PUBLISHER = ROOT / "scripts" / "pc24x7_dev_locator_publisher.py"
LOCAL_GATEWAY = "http://127.0.0.1:8083"
EXPECTED_PROJECT = "wt-pc24x7-piloto"
SERVICES = ("api", "frontend", "nginx")
# Binding configurado esperado por serviço (container_port -> host_port).
EXPECTED_BINDINGS = {"api": ("8000/tcp", "8210"), "nginx": ("80/tcp", "8083")}


def run(args: list[str], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        # Sem stdout/stderr crus: chamadores registram código sanitizado.
        return subprocess.CompletedProcess(args, 124, stdout="", stderr="")
    except OSError:
        return subprocess.CompletedProcess(args, 127, stdout="", stderr="")


def probe(url: str, timeout: float = 15.0) -> dict[str, Any]:
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "ReqSysDevSupervisor/2.0"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return {"ok": True, "status": int(response.status)}
    except urllib.error.HTTPError as exc:
        return {"ok": False, "status": int(exc.code), "error": repr(exc)}
    except (OSError, urllib.error.URLError) as exc:
        return {"ok": False, "error": repr(exc)}


def _normalize_working_dir(value: str) -> str:
    return value.strip().replace("\\", "/").rstrip("/").casefold()


def _binding_matches(port_bindings: Any, service: str) -> bool:
    if service == "frontend":
        # Compose só expõe 5173 (expose), sem publicar porta no host.
        return port_bindings is None or port_bindings == {}
    expected = EXPECTED_BINDINGS.get(service)
    if expected is None:
        return False
    container_port, host_port = expected
    if not isinstance(port_bindings, dict) or set(port_bindings) != {container_port}:
        return False
    entries = port_bindings.get(container_port)
    if not isinstance(entries, list) or not entries:
        return False
    return all(
        isinstance(entry, dict)
        and str(entry.get("HostPort") or "") == host_port
        and str(entry.get("HostIp") or "") in {"", "0.0.0.0", "::"}
        for entry in entries
    )


def _discover_service(service: str) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Descobre um serviço só por labels Compose; evidência sem ID/nome/caminho."""
    item: dict[str, Any] = {
        "service": service,
        "candidate_count": 0,
        "running_count": 0,
        "stopped_count": 0,
        "running_before": False,
        "start_attempted": False,
        "running_after": False,
        "error_code": None,
    }
    listed = run(
        [
            "docker", "ps", "-a",
            "--filter", f"label=com.docker.compose.project={EXPECTED_PROJECT}",
            "--filter", f"label=com.docker.compose.service={service}",
            "--format", "{{.ID}}",
        ],
        timeout=30,
    )
    if listed.returncode != 0:
        item["error_code"] = "docker_discovery_failed"
        return item, None
    ids = [line.strip() for line in listed.stdout.splitlines() if line.strip()]
    item["candidate_count"] = len(ids)
    if not ids:
        item["error_code"] = "service_container_missing"
        return item, None
    if len(ids) > 1:
        item["error_code"] = "service_container_ambiguous"
        return item, None

    inspected = run(["docker", "inspect", ids[0]], timeout=30)
    try:
        payload = json.loads(inspected.stdout) if inspected.returncode == 0 else None
        container = payload[0] if isinstance(payload, list) and payload else None
    except json.JSONDecodeError:
        container = None
    if not isinstance(container, dict):
        item["error_code"] = "service_container_inspect_failed"
        return item, None

    config = container.get("Config")
    labels = config.get("Labels") if isinstance(config, dict) else None
    if not isinstance(labels, dict):
        item["error_code"] = "service_container_inspect_failed"
        return item, None
    state = container.get("State")
    running = bool(state.get("Running")) if isinstance(state, dict) else False
    item["running_before"] = running
    item["running_after"] = running
    item["running_count"] = 1 if running else 0
    item["stopped_count"] = 0 if running else 1
    working_dir = str(labels.get("com.docker.compose.project.working_dir") or "")
    if (
        labels.get("com.docker.compose.project") != EXPECTED_PROJECT
        or labels.get("com.docker.compose.service") != service
        or not working_dir.strip()
    ):
        item["error_code"] = "service_identity_not_proven"
        return item, None
    host_config = container.get("HostConfig")
    if not isinstance(host_config, dict):
        item["error_code"] = "service_container_inspect_failed"
        return item, None
    port_bindings = host_config.get("PortBindings")
    if not _binding_matches(port_bindings, service):
        item["error_code"] = "service_binding_mismatch"
        return item, None
    return item, {"id": ids[0], "working_dir": _normalize_working_dir(working_dir)}


def ensure_containers() -> dict[str, Any]:
    """Inicia somente o projeto canônico, após provar os três serviços.

    Qualquer ausência, ambiguidade, identidade/binding divergente ou
    working_dir inconsistente falha fechado sem iniciar nenhum container.
    """
    results: list[dict[str, Any]] = []
    discovered: dict[str, dict[str, Any]] = {}
    for service in SERVICES:
        item, candidate = _discover_service(service)
        results.append(item)
        if candidate is not None:
            discovered[service] = candidate

    error_code = next(
        (item["error_code"] for item in results if item["error_code"]), None
    )
    if error_code is None and len(
        {candidate["working_dir"] for candidate in discovered.values()}
    ) != 1:
        error_code = "working_dir_mismatch"
        for item in results:
            item["error_code"] = item["error_code"] or error_code

    changed = False
    if error_code is None:
        for item in results:
            if item["running_before"]:
                continue
            item["start_attempted"] = True
            started = run(
                ["docker", "start", discovered[item["service"]]["id"]], timeout=60
            )
            item["start_returncode"] = started.returncode
            changed = changed or started.returncode == 0
            if started.returncode != 0:
                item["error_code"] = "service_start_failed"
            verify = run(
                [
                    "docker", "inspect", "-f", "{{.State.Running}}",
                    discovered[item["service"]]["id"],
                ],
                timeout=15,
            )
            item["running_after"] = (
                verify.returncode == 0
                and verify.stdout.strip().lower() == "true"
            )
            if not item["running_after"] and item["error_code"] is None:
                item["error_code"] = "service_start_unverified"
            if item["error_code"] is not None:
                # Fail-fast: não iniciar os serviços seguintes; o parcial
                # fica registrado nos itens (start_attempted/running_after).
                break
        error_code = next(
            (item["error_code"] for item in results if item["error_code"]), None
        )

    return {
        "changed": changed,
        "project": EXPECTED_PROJECT,
        "start_attempted_count": sum(
            1 for item in results if item["start_attempted"]
        ),
        "services": results,
        "error_code": error_code,
        "ready": error_code is None
        and all(item["running_after"] for item in results),
    }


def run_json_script(path: Path, *args: str, timeout: int = 150) -> dict[str, Any]:
    completed = run([sys.executable, str(path), *args], timeout=timeout)
    payload: dict[str, Any] = {
        "returncode": completed.returncode,
        "stderr": completed.stderr.strip(),
    }
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    if lines:
        try:
            payload["result"] = json.loads(lines[-1])
        except json.JSONDecodeError:
            payload["stdout_tail"] = completed.stdout[-3000:]
    return payload


def state_file() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home()
    return base / "ReqSys" / "PublicRuntime" / "dev-supervisor.json"


def main() -> int:
    parser = argparse.ArgumentParser(description="Supervisor ReqSys DEV no PC24x7")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        portable = portable_dev.control_if_active(apply=args.apply, publish=args.apply)
    except portable_dev.PortableRuntimeError as exc:
        print(json.dumps({
            "ready": False, "runtime_provider": "self_hosted_dev",
            "maintenance_verified": False, "usable": False,
            "error": exc.code, "legacy_runtime_touched": False,
            "production_touched": False, "secrets_read": False,
        }, sort_keys=True))
        return 2
    if portable is not None:
        print(json.dumps({**portable, "ready": portable.get("local_runtime_contract_ready") is True
                          and (portable.get("published") is True if args.apply else True),
                          "apply": args.apply, "legacy_supervision_deferred": False}, sort_keys=True))
        return 0

    payload: dict[str, Any] = {
        "schema_version": "2.0.0",
        "environment": "dev",
        "apply": args.apply,
        "timestamp_epoch": int(time.time()),
        "cost_policy": "zero_additional_cost",
        "transport": "cloudflare_quick_tunnel",
        "locator": "github_pages_plus_signed_ntfy",
    }

    payload["local_before"] = {
        "frontend": probe(LOCAL_GATEWAY + "/task-console"),
        "health": probe(LOCAL_GATEWAY + "/api/health"),
        "runtime_health": probe(LOCAL_GATEWAY + "/api/runtime/health"),
        "runtime_readiness": probe(LOCAL_GATEWAY + "/api/runtime/readiness"),
        "build_info": probe(LOCAL_GATEWAY + "/api/runtime/build-info"),
        "vite_client": probe(LOCAL_GATEWAY + "/@vite/client"),
    }
    payload["runtime"] = ensure_containers() if args.apply else {"changed": False}
    payload["local_after"] = {
        "frontend": probe(LOCAL_GATEWAY + "/task-console"),
        "health": probe(LOCAL_GATEWAY + "/api/health"),
        "runtime_health": probe(LOCAL_GATEWAY + "/api/runtime/health"),
        "runtime_readiness": probe(LOCAL_GATEWAY + "/api/runtime/readiness"),
        "build_info": probe(LOCAL_GATEWAY + "/api/runtime/build-info"),
        "vite_client": probe(LOCAL_GATEWAY + "/@vite/client"),
    }

    local_ready = (
        all(
            payload["local_after"][key].get("status") == 200
            for key in ("frontend", "health", "runtime_health", "runtime_readiness", "build_info")
        )
        and payload["local_after"]["vite_client"].get("status") == 404
    )

    payload["cloudflare"] = run_json_script(
        PUBLIC_TUNNEL,
        *(("--apply",) if args.apply else ()),
    )

    if args.apply and local_ready:
        payload["public_locator"] = run_json_script(LOCATOR_PUBLISHER)
    elif args.apply:
        payload["public_locator"] = {
            "deferred": True,
            "reason": "local_runtime_contract_failed",
        }
    else:
        payload["public_locator"] = {"deferred": True}

    cloudflare_ready = (payload.get("cloudflare", {}).get("result") or {}).get("ready") is True
    locator_result = payload.get("public_locator", {}).get("result") or {}
    locator_ready = (
        locator_result.get("published") is True
        and int(locator_result.get("healthy_url_count") or 0) > 0
    )
    payload["local_runtime_contract_ready"] = local_ready
    payload["locator_ready"] = locator_ready
    payload["human_blocker"] = None
    payload["ready"] = local_ready and cloudflare_ready and (locator_ready if args.apply else True)

    path = state_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return 0 if payload["ready"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
