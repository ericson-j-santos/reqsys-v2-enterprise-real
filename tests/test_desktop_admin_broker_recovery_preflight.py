"""Regressão de controle do preflight do reparador do Desktop."""
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "desktop_admin_broker_recovery_preflight.py"
SPEC = importlib.util.spec_from_file_location("desktop_broker_probe", SCRIPT)
assert SPEC and SPEC.loader
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)

SHA = "a" * 40


def stage(base: Path, *, tamper: bool = False) -> None:
    for _, leaf, _ in probe.TASKS.values():
        root = base / "ReqSys" / leaf
        release = root / "releases" / SHA
        release.mkdir(parents=True)
        (root / "run.py").write_text("# staged launcher", encoding="utf-8")
        python = root / "python.exe"
        python.write_bytes(b"staged-binary-placeholder")
        metadata = {
            "host": probe.HOST, "source_sha": SHA,
            "runtime_root": str(root), "release_root": str(release),
            "python_executable": str(python),
        }
        if tamper and leaf == "DesktopAdminBroker":
            metadata["release_root"] = str(base / "outside" / SHA)
        (root / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")


def task_xml(base: Path, leaf: str, runlevel: str, *, logon: str = "S4U") -> str:
    root = base / "ReqSys" / leaf
    return f"""<?xml version="1.0"?>
<Task xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <Triggers><BootTrigger><Enabled>true</Enabled></BootTrigger></Triggers>
  <Principals><Principal><LogonType>{logon}</LogonType><RunLevel>{runlevel}</RunLevel></Principal></Principals>
  <Actions><Exec><Command>{root / 'python.exe'}</Command><Arguments>"{root / 'run.py'}"</Arguments><WorkingDirectory>{root}</WorkingDirectory></Exec></Actions>
</Task>"""


def run_probe(base: Path, *, elevated: bool, auth: bool = True,
              missing: str | None = None, bad_s4u: bool = False) -> dict:
    task_data = {}
    for key, (name, leaf, runlevel) in probe.TASKS.items():
        task_data[name] = None if key == missing else task_xml(
            base, leaf, runlevel, logon=("Password" if bad_s4u and key == "broker" else "S4U")
        )
    return probe.inspect(
        base=base, host="DESKTOP-PDQK954", platform="nt",
        elevated=elevated, gh_authenticated=auth,
        query_xml=task_data.get,
    )


def test_healthy_existing_tasks_and_gh_auth(tmp_path: Path) -> None:
    stage(tmp_path)
    result = run_probe(tmp_path, elevated=False)
    assert result["status"] == "EXISTING_TASKS_AND_AUTH_READY"
    assert result["preflight_completed"] is True
    assert result["task_contract"] == {"broker": True, "watchdog": True}
    assert result["task_created_or_modified"] is False
    assert result["repaired"] is False


def test_missing_broker_task_eligible_only_if_elevated(tmp_path: Path) -> None:
    stage(tmp_path)
    ready = run_probe(tmp_path, elevated=True, missing="broker")
    blocked = run_probe(tmp_path, elevated=False, missing="broker")
    assert ready["status"] == "NATIVE_REPAIR_ELIGIBLE_NOT_EXECUTED"
    assert blocked["status"] == "BLOCKED_ADMIN_ELEVATION_REQUIRED"
    assert ready["task_contract"]["broker"] is False


def test_invalid_persistent_metadata_fails_closed(tmp_path: Path) -> None:
    stage(tmp_path, tamper=True)
    result = run_probe(tmp_path, elevated=True)
    assert result["status"] == "BLOCKED_PERSISTENT_RUNTIME_INVALID"
    assert result["runtime_contract"]["broker"] is False


def test_logon_type_drift_blocks_readiness(tmp_path: Path) -> None:
    stage(tmp_path)
    result = run_probe(tmp_path, elevated=False, bad_s4u=True)
    assert result["status"] == "BLOCKED_ADMIN_ELEVATION_REQUIRED"
    assert result["task_contract"]["broker"] is False
    assert result["task_contract_checks"]["broker"]["logon_s4u"] is False


@pytest.mark.parametrize(
    ("old", "new", "failed_check"),
    [
        ("LeastPrivilege", "HighestAvailable", "runlevel_expected"),
        ("python.exe", "other.exe", "command_matches"),
        ("run.py", "other.py", "arguments_match"),
        ("</WorkingDirectory>", "-other</WorkingDirectory>", "working_dir_matches"),
    ],
)
def test_watchdog_drift_is_identified_without_exposing_task_data(
    tmp_path: Path, old: str, new: str, failed_check: str,
) -> None:
    stage(tmp_path)
    task_data = {
        name: task_xml(tmp_path, leaf, runlevel).replace(old, new)
        if key == "watchdog" else task_xml(tmp_path, leaf, runlevel)
        for key, (name, leaf, runlevel) in probe.TASKS.items()
    }
    result = probe.inspect(
        base=tmp_path, host=probe.HOST, platform="nt", elevated=False,
        gh_authenticated=True, query_xml=task_data.get,
    )
    checks = result["task_contract_checks"]["watchdog"]
    assert result["task_contract"] == {"broker": True, "watchdog": False}
    assert checks[failed_check] is False
    assert sum(not value for value in checks.values()) == 1
    assert str(tmp_path) not in json.dumps(result)
    assert "<Task" not in json.dumps(result)


def test_invalid_task_xml_fails_closed_with_sanitized_checks(tmp_path: Path) -> None:
    stage(tmp_path)
    result = probe.inspect(
        base=tmp_path, host=probe.HOST, platform="nt", elevated=False,
        gh_authenticated=True, query_xml=lambda _: "<Task>private-data",
    )
    assert result["task_contract"] == {"broker": False, "watchdog": False}
    assert result["task_contract_checks"]["watchdog"]["xml_valid"] is False
    assert "private-data" not in json.dumps(result)


def test_local_gh_auth_is_separate_precondition(tmp_path: Path) -> None:
    stage(tmp_path)
    result = run_probe(tmp_path, elevated=True, auth=False)
    assert result["status"] == "BLOCKED_GH_LOCAL_AUTH_UNAVAILABLE"


def test_foreign_host_is_rejected_before_task_query(tmp_path: Path) -> None:
    def never_called(_: str) -> str | None:
        pytest.fail("Task Scheduler must not be queried on a foreign host")
    result = probe.inspect(
        base=tmp_path, host="Noteri", platform="nt",
        elevated=True, gh_authenticated=True, query_xml=never_called,
    )
    assert result["status"] == "BLOCKED_WRONG_HOST_OR_PLATFORM"
    assert result["preflight_completed"] is False


def test_probe_cannot_modify_tasks_or_expose_secrets() -> None:
    raw = SCRIPT.read_text(encoding="utf-8").casefold()
    assert '"/query"' in raw
    for dangerous in (
        '"/run"', '"/create"', '"/change"', "registertaskdefinition",
        "start-process", "invoke-restmethod", "invoke-webrequest", "read-host",
    ):
        assert dangerous not in raw
    assert "capture_output=true" in raw
    assert "secrets_logged" in raw


def test_workflow_gate_is_owner_only_and_read_only() -> None:
    workflow = (ROOT / ".github/workflows/noteri-desktop-admin-broker-kick.yml").read_text(encoding="utf-8")
    gateway = (ROOT / ".github/workflows/reqsys-authorized-actions-gateway.yml").read_text(encoding="utf-8")
    policy = json.loads((ROOT / ".github/self-hosted-runner-policy.json").read_text(encoding="utf-8"))
    assert "runs-on: [self-hosted, Windows, X64, pc24x7, reqsys-dev]" in workflow
    assert "session_launcher.py" in workflow
    assert "command_gateway.py" in workflow
    assert '"--risk", "1"' in workflow
    assert "NATIVE_REPAIR_ELIGIBLE_NOT_EXECUTED" in SCRIPT.read_text(encoding="utf-8")
    assert "/reqsys run desktop-admin-broker-recovery-preflight" in gateway
    assert "target='noteri-desktop-admin-broker-kick.yml'" in gateway
    assert "-f mode=preflight" in gateway
    assert ".github/workflows/noteri-desktop-admin-broker-kick.yml" in policy["approved_workflows"]
    assert ".github/workflows/desktop-admin-broker-recovery-preflight.yml" not in policy["approved_workflows"]



# ---------------------------------------------------------------------------
# Preflight nativo: operação recover-reqsys-dev-native (demanda #123)
# ---------------------------------------------------------------------------

NOW = datetime(2026, 12, 27, tzinfo=timezone.utc)
SYSTEM_IDENTIFIER = "1234567890123456789"
ARCHIVE_SHA256 = "b" * 64
LSCLUSTERS_OK = (
    "15 main 5432 online postgres /var/lib/postgresql/15/main "
    "/var/log/postgresql/postgresql-15-main.log\n"
)
UNIT_SHOW_OK = "LoadState=loaded\nActiveState=active\nUnitFileState=enabled\n"


def valid_receipt(**overrides) -> dict:
    data = {
        "contract": probe.RECEIPT_CONTRACT,
        "host": probe.HOST,
        "source_sha": SHA,
        "cluster": "15/main",
        "port": 5432,
        "database": "reqsys",
        "role": "reqsys_app",
        "system_identifier": SYSTEM_IDENTIFIER,
        "archive_sha256": ARCHIVE_SHA256,
        "backup_verified": True,
        "restore_verified": True,
        "captured_at": "2026-12-20T12:00:00+00:00",
    }
    data.update(overrides)
    return data


def fake_wsl(lsclusters: str = LSCLUSTERS_OK):
    mapping = {
        ("/usr/bin/pg_lsclusters", "-h"): (0, lsclusters),
        ("/bin/cat", "/proc/1/comm"): (0, "systemd\n"),
        ("/usr/bin/systemctl", "is-system-running"): (1, "running\n"),
        ("/usr/bin/test", "-x", "/usr/bin/psql"): (0, ""),
        ("/usr/bin/test", "-x", "/usr/bin/pg_ctlcluster"): (0, ""),
        (
            "/usr/bin/systemctl", "show", "postgresql.service", "--no-pager",
            "--property=LoadState", "--property=ActiveState",
            "--property=UnitFileState",
        ): (0, UNIT_SHOW_OK),
    }
    return mapping.get


def stage_native(
    base: Path, *, receipt: dict | None = None, write_receipt: bool = True,
    lsclusters: str = LSCLUSTERS_OK, skip_files: frozenset = frozenset(),
):
    stage(base)
    root = base / "ReqSys" / "DesktopAdminBroker"
    scripts = root / "releases" / SHA / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    staged_files = {
        probe.RECOVERY_SCRIPT: "# staged recovery script",
        "desktop_admin_broker.py": "# broker\nOPERATION = 'recover-reqsys-dev-native'\n",
    }
    for module in probe.COLLECTOR_MODULES:
        staged_files[module] = "# staged collector"
    for name, text in staged_files.items():
        if name not in skip_files:
            (scripts / name).write_text(text, encoding="utf-8")
    if write_receipt:
        evidence = root / "evidence"
        evidence.mkdir(parents=True, exist_ok=True)
        payload = valid_receipt() if receipt is None else receipt
        (evidence / probe.RECEIPT_FILE).write_text(
            json.dumps(payload), encoding="utf-8"
        )
    broker_name, broker_leaf, broker_runlevel = probe.TASKS["broker"]
    task_data = {broker_name: task_xml(base, broker_leaf, broker_runlevel)}
    return probe.inspect_native_recovery(
        base=base, host=probe.HOST, platform="nt",
        query_xml=task_data.get, wsl_exec=fake_wsl(lsclusters), now=NOW,
    )


def test_native_recovery_all_prerequisites_ready(tmp_path: Path) -> None:
    result = stage_native(tmp_path)
    assert result["status"] == "NATIVE_RECOVERY_PREREQUISITES_READY"
    assert result["prerequisites"]
    assert all(result["prerequisites"].values())
    assert result["blocked_reasons"] == {}
    assert result["receipt_checks"]
    assert all(result["receipt_checks"].values())
    for flag in (
        "started_anything", "database_started", "configuration_changed",
        "production_touched", "secrets_logged", "receipt_contents_logged",
    ):
        assert result[flag] is False
    serialized = json.dumps(result)
    assert SYSTEM_IDENTIFIER not in serialized
    assert ARCHIVE_SHA256 not in serialized


def test_native_recovery_receipt_missing_blocks(tmp_path: Path) -> None:
    result = stage_native(tmp_path, write_receipt=False)
    assert result["status"] == "BLOCKED_NATIVE_RECOVERY_PREREQUISITES"
    assert result["prerequisites"]["backup_restore_receipt_valid"] is False
    assert (
        result["blocked_reasons"]["backup_restore_receipt"]
        == "backup_restore_receipt_missing"
    )
    assert result["receipt_checks"]["present"] is False


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"contract": "outro-contrato/v9"}, "backup_restore_receipt_contract_mismatch"),
        ({"restore_verified": False}, "restore_not_verified"),
        (
            {"captured_at": "2027-01-01T00:00:00+00:00"},
            "backup_restore_receipt_captured_at_invalid",
        ),
        ({"source_sha": "c" * 40}, "backup_restore_receipt_sha_mismatch"),
    ],
    ids=["contract", "restore_not_verified", "captured_at_future", "sha_mismatch"],
)
def test_native_recovery_invalid_receipt_blocks_with_named_code(
    tmp_path: Path, overrides: dict, code: str,
) -> None:
    result = stage_native(tmp_path, receipt=valid_receipt(**overrides))
    assert result["status"] == "BLOCKED_NATIVE_RECOVERY_PREREQUISITES"
    assert result["prerequisites"]["backup_restore_receipt_valid"] is False
    assert result["blocked_reasons"]["backup_restore_receipt"] == code


@pytest.mark.parametrize(
    ("lsclusters", "code", "prerequisite"),
    [
        (
            "14 main 5433 online postgres /var/lib/postgresql/14/main "
            "/var/log/postgresql/postgresql-14-main.log\n",
            "cluster_absent", "cluster_present",
        ),
        (
            "15 main 5433 online postgres /var/lib/postgresql/15/main "
            "/var/log/postgresql/postgresql-15-main.log\n",
            "cluster_port_mismatch", "cluster_port_matches",
        ),
        (
            "15 main 5432 unknown-state postgres /var/lib/postgresql/15/main "
            "/var/log/postgresql/postgresql-15-main.log\n",
            "cluster_state_unknown", "cluster_state_known",
        ),
    ],
    ids=["absent", "port_mismatch", "state_unknown"],
)
def test_native_recovery_unqualified_cluster_blocks(
    tmp_path: Path, lsclusters: str, code: str, prerequisite: str,
) -> None:
    result = stage_native(tmp_path, lsclusters=lsclusters)
    assert result["status"] == "BLOCKED_NATIVE_RECOVERY_PREREQUISITES"
    assert result["prerequisites"][prerequisite] is False
    assert code in result["blocked_reasons"].values()


def test_native_recovery_missing_recovery_script_blocks(tmp_path: Path) -> None:
    result = stage_native(
        tmp_path, skip_files=frozenset({probe.RECOVERY_SCRIPT})
    )
    assert result["status"] == "BLOCKED_NATIVE_RECOVERY_PREREQUISITES"
    assert result["prerequisites"]["recovery_script_present"] is False


def test_native_recovery_foreign_host_never_probes(tmp_path: Path) -> None:
    def never_query(_: str) -> str | None:
        pytest.fail("query_xml must not be called on a foreign host")

    def never_wsl(argv) -> None:
        pytest.fail("wsl_exec must not be called on a foreign host")

    result = probe.inspect_native_recovery(
        base=tmp_path, host="Noteri", platform="nt",
        query_xml=never_query, wsl_exec=never_wsl, now=NOW,
    )
    assert result["status"] == "BLOCKED_WRONG_HOST_OR_PLATFORM"
    assert result["prerequisites"] == {}
    assert result["blocked_reasons"] == {
        "host_or_platform": "wrong_host_or_platform"
    }


def test_legacy_inspect_has_no_native_recovery_key(tmp_path: Path) -> None:
    stage(tmp_path)
    result = run_probe(tmp_path, elevated=False)
    assert "native_recovery" not in result
