import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


supervisor = load("pc24x7_dev_runtime_supervisor", "scripts/pc24x7_dev_runtime_supervisor.py")
installer = load("pc24x7_dev_runtime_supervisor_install", "scripts/pc24x7_dev_runtime_supervisor_install.py")


def test_supervisor_targets_only_dev_gateway():
    assert supervisor.LOCAL_GATEWAY == "http://127.0.0.1:8083"
    assert "prod" not in supervisor.LOCAL_GATEWAY.lower()
    assert "stg" not in supervisor.LOCAL_GATEWAY.lower()


def test_supervisor_discovers_only_canonical_project_by_labels():
    assert supervisor.EXPECTED_PROJECT == "wt-pc24x7-piloto"
    assert supervisor.SERVICES == ("api", "frontend", "nginx")
    raw = (ROOT / "scripts" / "pc24x7_dev_runtime_supervisor.py").read_text(encoding="utf-8")
    assert "reqsys-live" not in raw
    assert "label=com.docker.compose.project=" in raw
    assert "label=com.docker.compose.service=" in raw


def test_installer_uses_user_level_recurring_task_and_persistent_copy():
    assert installer.TASK_NAME == "ReqSys-Dev-Runtime-Supervisor"
    assert installer.PERSISTENT_SUPERVISOR.name == "pc24x7_dev_runtime_supervisor.py"
    assert "RuntimeSupervisor" in str(installer.PERSISTENT_SUPERVISOR)
    assert set(installer.SOURCE_SCRIPTS) == {
        "pc24x7_dev_runtime_supervisor.py",
        "self_hosted_dev_maintenance.py",
        "self_hosted_dev_candidate_control.py",
        "reqsys_self_hosted_dev_publish.py",
        "pc24x7_public_dev_tunnel.py",
        "pc24x7_dev_locator_publisher.py",
    }
    assert installer.RUNTIME_PYTHON.name == "python.exe"
    assert "RuntimeSupervisor" in str(installer.RUNTIME_PYTHON)
    assert installer.RUNTIME_PYTHON_PACKAGES == (
        "cryptography==50.0.0",
        "pywin32==312",
    )


def test_installer_wrapper_uses_dedicated_runtime_python(monkeypatch, tmp_path):
    monkeypatch.setattr(installer, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(installer, "WRAPPER", tmp_path / "logs" / "run.cmd")
    monkeypatch.setattr(installer, "PERSISTENT_SUPERVISOR", tmp_path / "supervisor.py")
    monkeypatch.setattr(installer, "RUNTIME_DIR", tmp_path / "runtime")
    runtime_python = tmp_path / "runtime-python" / "python.exe"

    installer.write_wrapper(runtime_python)

    wrapper = installer.WRAPPER.read_text(encoding="utf-8")
    assert str(runtime_python) in wrapper
    assert f'cd /d "{installer.RUNTIME_DIR}"' in wrapper
    assert "-m scripts.pc24x7_dev_runtime_supervisor --apply" in wrapper
    assert str(installer.PERSISTENT_SUPERVISOR) not in wrapper
    assert str(Path(installer.sys.executable)) not in wrapper


def test_task_hardening_uses_dedicated_runtime_python(monkeypatch, tmp_path):
    calls = []
    expected = {
        "DisallowStartIfOnBatteries": False,
        "StopIfGoingOnBatteries": False,
        "StartWhenAvailable": True,
        "ExecutionTimeLimit": "PT10M",
        "LogonType": 3,
        "InteractiveSessionRequired": True,
    }

    def fake_run(args):
        calls.append(args)
        return SimpleNamespace(returncode=0, stdout=json.dumps(expected), stderr="")

    monkeypatch.setattr(installer.os, "name", "nt")
    monkeypatch.setattr(installer, "run", fake_run)
    runtime_python = tmp_path / "runtime-python" / "python.exe"

    assert installer.harden_task_settings(runtime_python) == expected
    assert calls[0][0] == str(runtime_python)
    assert "import win32com.client" in calls[0][2]
    assert "registered.Definition.Principal.LogonType" in calls[0][2]
    assert calls[0][-1] == installer.TASK_NAME


def test_installer_keeps_scheduled_publication_under_ntfy_anonymous_daily_budget():
    assert installer.SUPERVISOR_INTERVAL_MINUTES == 6
    assert installer.LOCATOR_TTL_MINUTES == 15
    assert installer.MISSED_CYCLE_TOLERANCE == 1
    assert installer.MAX_SCHEDULED_PUBLICATIONS_PER_DAY == 240
    assert installer.NTFY_ANONYMOUS_DAILY_MESSAGE_LIMIT == 250
    assert (
        installer.MAX_SCHEDULED_PUBLICATIONS_PER_DAY
        < installer.NTFY_ANONYMOUS_DAILY_MESSAGE_LIMIT
    )

    raw = (ROOT / "scripts" / "pc24x7_dev_runtime_supervisor_install.py").read_text(
        encoding="utf-8"
    )
    assert '"/MO", str(SUPERVISOR_INTERVAL_MINUTES)' in raw


def test_installer_cadence_tolerates_one_missed_cycle_before_locator_expiry():
    renewal_after_one_missed_cycle = (
        installer.SUPERVISOR_INTERVAL_MINUTES
        * (installer.MISSED_CYCLE_TOLERANCE + 1)
    )
    assert renewal_after_one_missed_cycle < installer.LOCATOR_TTL_MINUTES
    assert installer.LOCATOR_TTL_MINUTES - renewal_after_one_missed_cycle >= 3


def test_supervisor_has_no_tailscale_or_nport_critical_dependency():
    assert supervisor.PUBLIC_TUNNEL.name == "pc24x7_public_dev_tunnel.py"
    assert supervisor.LOCATOR_PUBLISHER.name == "pc24x7_dev_locator_publisher.py"
    raw = (ROOT / "scripts" / "pc24x7_dev_runtime_supervisor.py").read_text(encoding="utf-8").lower()
    assert "tailscale_funnel" not in raw
    assert "pc24x7_nport_tunnel.py" not in raw


def test_supervisor_requires_runtime_health_and_build_info_before_publication():
    raw = (ROOT / "scripts" / "pc24x7_dev_runtime_supervisor.py").read_text(encoding="utf-8")
    assert '"/api/runtime/health"' in raw
    assert '"/api/runtime/build-info"' in raw
    assert '"local_runtime_contract_failed"' in raw
    assert '"/api/runtime/readiness"' in raw
    assert '"/@vite/client"' in raw
    assert 'for key in ("frontend", "health", "runtime_health", "runtime_readiness", "build_info")' in raw
    assert 'payload["local_after"]["vite_client"].get("status") == 404' in raw
    assert 'locator_ready if args.apply else True' in raw


def _run_installer_case(monkeypatch, capsys, *, create_rc=0, trigger_rc=0, logon_type=3):
    """Simula apenas o Schtasks; nunca toca a tarefa real ou a identidade DPAPI."""
    calls = []
    monkeypatch.setattr(installer, "materialize_runtime", lambda: {})
    monkeypatch.setattr(installer, "ensure_runtime_python", lambda: Path("C:/runtime/python.exe"))
    monkeypatch.setattr(installer, "write_wrapper", lambda _: None)
    monkeypatch.setattr(
        installer,
        "harden_task_settings",
        lambda _: {"LogonType": logon_type, "InteractiveSessionRequired": logon_type == 3},
    )

    def fake_run(args):
        calls.append(args)
        assert args[0] == "schtasks"
        if "/Create" in args:
            code = create_rc
        elif "/Run" in args:
            code = trigger_rc
        else:
            raise AssertionError("unexpected schtasks command")
        return SimpleNamespace(returncode=code, stdout="", stderr="")

    monkeypatch.setattr(installer, "run", fake_run)
    exit_code = installer.install()
    output = capsys.readouterr()
    payload = json.loads(output.out) if output.out.strip() else None
    return exit_code, payload, output.err, calls


def test_installer_trigger_failure_must_not_be_reported_as_success(monkeypatch, capsys):
    code, payload, _, calls = _run_installer_case(
        monkeypatch, capsys, trigger_rc=5,
    )
    assert code == 2
    assert payload["status"] == "trigger_failed"
    assert payload["trigger_returncode"] == 5
    assert payload["trigger_accepted"] is False
    assert payload["task_registered"] is True
    assert payload["runtime_verified"] is False
    assert len(calls) == 2
    # Controle negativo: implementação antiga retornava 0 e status=installed.
    assert payload["status"] != "installed"


def test_installer_accepted_trigger_is_registration_only(monkeypatch, capsys):
    code, payload, _, calls = _run_installer_case(monkeypatch, capsys)
    assert code == 0
    assert payload["status"] == "registered_pending_runtime_verification"
    assert payload["trigger_accepted"] is True
    assert payload["runtime_verified"] is False
    assert payload["independent_of_user_logon"] is False
    assert payload["requires_interactive_session"] is True
    assert len(calls) == 2


def test_installer_mismatched_logon_mode_fails_before_trigger(monkeypatch, capsys):
    code, payload, stderr, calls = _run_installer_case(
        monkeypatch, capsys, logon_type=2,
    )
    assert code == 2
    assert payload is None
    assert "task_logon_mode_readback_mismatch" in stderr
    assert len(calls) == 1
    assert "/Run" not in calls[0]


def test_installer_create_failure_prevents_start_and_success(monkeypatch, capsys):
    code, payload, _, calls = _run_installer_case(
        monkeypatch, capsys, create_rc=7,
    )
    assert code == 2
    assert payload is None
    assert len(calls) == 1
    assert "/Create" in calls[0]


def test_installer_decision_replay_does_not_create_new_effect(monkeypatch, capsys):
    first = _run_installer_case(monkeypatch, capsys, trigger_rc=5)
    second = _run_installer_case(monkeypatch, capsys, trigger_rc=5)
    assert first[:3] == second[:3]
    assert first[3] == second[3]
    assert all(call[0] == "schtasks" for call in first[3])


def _supervisor_case(monkeypatch, *, overrides=None):
    """Containers falsos por serviço; nenhum Docker real é tocado."""
    working = "C:/runtime/piloto"
    containers = {
        "api": [{
            "id": "api-secret-id", "running": False, "working_dir": working,
            "bindings": {"8000/tcp": [{"HostIp": "0.0.0.0", "HostPort": "8210"}]},
        }],
        "frontend": [{
            "id": "frontend-secret-id", "running": True, "working_dir": working,
            "bindings": {},
        }],
        "nginx": [{
            "id": "nginx-secret-id", "running": True, "working_dir": working,
            "bindings": {"80/tcp": [{"HostIp": "0.0.0.0", "HostPort": "8083"}]},
        }],
    }
    for service, value in (overrides or {}).items():
        containers[service] = value
    by_id = {
        item["id"]: (service, item)
        for service, items in containers.items() for item in items
    }
    calls = []

    def fake_run(args, timeout=120):
        calls.append(args)
        if args[1] == "ps":
            assert "-a" in args
            assert (
                "label=com.docker.compose.project=wt-pc24x7-piloto" in args
            ), args
            service = next(
                a.rsplit("=", 1)[-1] for a in args
                if a.startswith("label=com.docker.compose.service=")
            )
            ids = [item["id"] for item in containers[service]]
            return SimpleNamespace(
                returncode=0, stdout="".join(f"{i}\n" for i in ids), stderr=""
            )
        if args[1] == "inspect" and "-f" in args:
            _service, item = by_id[args[-1]]
            return SimpleNamespace(
                returncode=0,
                stdout="true\n" if item["running"] else "false\n",
                stderr="",
            )
        if args[1] == "inspect":
            service, item = by_id[args[-1]]
            payload = [{
                "Config": {"Labels": {
                    "com.docker.compose.project": item.get(
                        "project", "wt-pc24x7-piloto"
                    ),
                    "com.docker.compose.service": service,
                    "com.docker.compose.project.working_dir": item["working_dir"],
                }},
                "State": {"Running": item["running"]},
                "HostConfig": {"PortBindings": item["bindings"]},
            }]
            return SimpleNamespace(returncode=0, stdout=json.dumps(payload), stderr="")
        if args[1] == "start":
            by_id[args[-1]][1]["running"] = True
            return SimpleNamespace(returncode=0, stdout=args[-1], stderr="")
        raise AssertionError(args)

    monkeypatch.setattr(supervisor, "run", fake_run)
    return containers, calls


def test_supervisor_starts_stopped_canonical_api_by_label(monkeypatch):
    _containers, calls = _supervisor_case(monkeypatch)

    result = supervisor.ensure_containers()

    assert result["ready"] is True
    assert result["changed"] is True
    assert result["error_code"] is None
    assert ["docker", "start", "api-secret-id"] in calls
    evidence = json.dumps(result)
    assert "secret-id" not in evidence
    assert "C:/runtime" not in evidence


def test_supervisor_ambiguity_fails_closed_without_any_start(monkeypatch):
    duplicate = [
        {"id": "api-a", "running": True, "working_dir": "C:/runtime/piloto",
         "bindings": {"8000/tcp": [{"HostIp": "", "HostPort": "8210"}]}},
        {"id": "api-b", "running": False, "working_dir": "C:/runtime/piloto",
         "bindings": {"8000/tcp": [{"HostIp": "", "HostPort": "8210"}]}},
    ]
    _containers, calls = _supervisor_case(monkeypatch, overrides={"api": duplicate})

    result = supervisor.ensure_containers()

    assert result["ready"] is False
    assert result["error_code"] == "service_container_ambiguous"
    assert result["services"][0]["candidate_count"] == 2
    assert not any(args[1] == "start" for args in calls)


def test_supervisor_missing_service_fails_closed_without_any_start(monkeypatch):
    _containers, calls = _supervisor_case(monkeypatch, overrides={"nginx": []})

    result = supervisor.ensure_containers()

    assert result["ready"] is False
    assert result["error_code"] == "service_container_missing"
    assert not any(args[1] == "start" for args in calls)


def test_supervisor_working_dir_mismatch_fails_closed_without_any_start(monkeypatch):
    other = [{
        "id": "nginx-x", "running": False, "working_dir": "C:/outro/checkout",
        "bindings": {"80/tcp": [{"HostIp": "", "HostPort": "8083"}]},
    }]
    _containers, calls = _supervisor_case(monkeypatch, overrides={"nginx": other})

    result = supervisor.ensure_containers()

    assert result["ready"] is False
    assert result["error_code"] == "working_dir_mismatch"
    assert "C:/outro" not in json.dumps(result)
    assert not any(args[1] == "start" for args in calls)


def test_supervisor_binding_mismatch_fails_closed_without_any_start(monkeypatch):
    wrong = [{
        "id": "api-x", "running": False, "working_dir": "C:/runtime/piloto",
        "bindings": {"8000/tcp": [{"HostIp": "", "HostPort": "9999"}]},
    }]
    _containers, calls = _supervisor_case(monkeypatch, overrides={"api": wrong})

    result = supervisor.ensure_containers()

    assert result["ready"] is False
    assert result["error_code"] == "service_binding_mismatch"
    assert not any(args[1] == "start" for args in calls)


def test_supervisor_frontend_published_port_fails_closed(monkeypatch):
    published = [{
        "id": "frontend-x", "running": False, "working_dir": "C:/runtime/piloto",
        "bindings": {"5173/tcp": [{"HostIp": "", "HostPort": "5173"}]},
    }]
    _containers, calls = _supervisor_case(
        monkeypatch, overrides={"frontend": published}
    )

    result = supervisor.ensure_containers()

    assert result["ready"] is False
    assert result["error_code"] == "service_binding_mismatch"
    assert not any(args[1] == "start" for args in calls)


def test_supervisor_docker_timeout_becomes_sanitized_code(monkeypatch):
    def raising_run(args, **_kwargs):
        raise supervisor.subprocess.TimeoutExpired(args, 30)

    monkeypatch.setattr(supervisor.subprocess, "run", raising_run)

    result = supervisor.ensure_containers()

    assert result["ready"] is False
    assert result["error_code"] == "docker_discovery_failed"
    assert all(
        item["error_code"] == "docker_discovery_failed"
        for item in result["services"]
    )


def test_supervisor_docker_spawn_failure_becomes_sanitized_code(monkeypatch):
    def raising_run(args, **_kwargs):
        raise OSError("docker ausente em C:/caminho/secreto")

    monkeypatch.setattr(supervisor.subprocess, "run", raising_run)

    result = supervisor.ensure_containers()

    assert result["error_code"] == "docker_discovery_failed"
    assert "secreto" not in json.dumps(result)


def test_supervisor_malformed_inspect_becomes_sanitized_code(monkeypatch):
    def fake_run(args, timeout=120):
        if args[1] == "ps":
            return SimpleNamespace(returncode=0, stdout="api-id\n", stderr="")
        return SimpleNamespace(returncode=0, stdout="not-json", stderr="")

    monkeypatch.setattr(supervisor, "run", fake_run)

    result = supervisor.ensure_containers()

    assert result["ready"] is False
    assert result["error_code"] == "service_container_inspect_failed"


def test_supervisor_start_failure_is_fail_fast_with_partial_record(monkeypatch):
    working = "C:/runtime/piloto"
    overrides = {
        "frontend": [{
            "id": "frontend-x", "running": False, "working_dir": working,
            "bindings": {},
        }],
        "nginx": [{
            "id": "nginx-x", "running": False, "working_dir": working,
            "bindings": {"80/tcp": [{"HostIp": "", "HostPort": "8083"}]},
        }],
    }
    containers, calls = _supervisor_case(monkeypatch, overrides=overrides)
    real_run = supervisor.run

    def failing_frontend_start(args, timeout=120):
        if args[1] == "start" and args[-1] == "frontend-x":
            calls.append(args)
            return SimpleNamespace(returncode=1, stdout="", stderr="erro cru")
        return real_run(args, timeout=timeout)

    monkeypatch.setattr(supervisor, "run", failing_frontend_start)

    result = supervisor.ensure_containers()

    assert result["ready"] is False
    assert result["error_code"] == "service_start_failed"
    by_service = {item["service"]: item for item in result["services"]}
    assert by_service["api"]["start_attempted"] is True
    assert by_service["api"]["running_after"] is True
    assert by_service["frontend"]["start_attempted"] is True
    assert by_service["nginx"]["start_attempted"] is False
    assert result["start_attempted_count"] == 2
    assert result["changed"] is True
    assert "erro cru" not in json.dumps(result)
    assert not any(
        args[1] == "start" and args[-1] == "nginx-x" for args in calls
    )
