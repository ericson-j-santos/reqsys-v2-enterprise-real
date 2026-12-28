#!/usr/bin/env python3
"""Somente diagnostica se o reparo nativo fixo do Desktop pode ser executado.

Sem mutações, sem elevação/UAC, sem token em logs e sem comando arbitrário.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import locale
import os
import re
import shutil
import socket
import subprocess
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

HOST = "DESKTOP-PDQK954"
CONFIRM = "PROBE-DESKTOP-ADMIN-BROKER-REPAIR"
TASKS = {
    "broker": (r"\Automation\ReqSysDesktopAdminBroker", "DesktopAdminBroker", "HighestAvailable"),
    "watchdog": (r"\Automation\ReqSysDesktopControlPlaneWatchdog", "DesktopControlPlaneWatchdog", "LeastPrivilege"),
}
HEX_SHA = re.compile(r"^[a-f0-9]{40}$")
SHA40 = HEX_SHA
SHA256 = re.compile(r"^[a-f0-9]{64}$")
RECOVERY_SCRIPT = "recover_reqsys_dev_native.py"
RECEIPT_FILE = "reqsys-dev-native-backup-restore-receipt.json"
RECEIPT_CONTRACT = "reqsys-dev-native-backup-restore-receipt/v1"
COLLECTOR_MODULES = (
    "native_wsl_pg_cluster_probe.py",
    "native_wsl_pg_qualification.py",
    "native_windows_pg_inventory.py",
)
TARGET_CLUSTER = ("15", "main", 5432)
CLUSTER_STATES = {"online", "online,recovery", "down", "down,demoted"}
SYSTEMD_VERIFIED_STATES = {"running", "degraded", "maintenance", "starting", "stopping"}
MAX_RECEIPT_BYTES = 16384


def path_equal(left: object, right: object) -> bool:
    """Compara caminhos sem executar o conteúdo de metadata não confiável."""
    if not isinstance(left, str) or not left:
        return False
    try:
        a = os.path.normcase(str(Path(left).resolve(strict=False)))
        b = os.path.normcase(str(Path(right).resolve(strict=False)))
    except (OSError, ValueError, TypeError):
        return False
    return a == b


def installed_runtime(base: Path, leaf: str) -> dict:
    root = base / "ReqSys" / leaf
    metadata_path = root / "metadata.json"
    outcome: dict = {"valid": False, "source_sha": None}
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8-sig"))
        if not isinstance(metadata, dict) or str(metadata.get("host", "")).casefold() != HOST.casefold():
            return outcome
        sha = str(metadata.get("source_sha") or "").lower()
        if not HEX_SHA.fullmatch(sha):
            return outcome
        release = root / "releases" / sha
        launcher = root / "run.py"
        python_raw = metadata.get("python_executable")
        if not path_equal(metadata.get("runtime_root"), str(root)):
            return outcome
        if not path_equal(metadata.get("release_root"), str(release)):
            return outcome
        if not isinstance(python_raw, str) or not Path(python_raw).is_file():
            return outcome
        if not release.is_dir() or not launcher.is_file():
            return outcome
        return {
            "valid": True, "source_sha": sha, "python": python_raw,
            "launcher": str(launcher), "root": str(root),
        }
    except (OSError, UnicodeError, ValueError, TypeError, json.JSONDecodeError):
        return outcome


def task_contract_checks(xml: str | None, runtime: dict, runlevel: str) -> dict[str, bool]:
    """Diagnostica o contrato sem serializar XML, caminhos ou identidade."""
    checks = {
        "xml_valid": False,
        "runtime_valid": bool(runtime.get("valid")),
        "boot_trigger": False,
        "logon_s4u": False,
        "runlevel_expected": False,
        "command_matches": False,
        "arguments_match": False,
        "working_dir_matches": False,
    }
    if xml is None:
        return checks
    try:
        tree = ET.fromstring(xml)
        checks["xml_valid"] = True
        checks["boot_trigger"] = tree.find(".//{*}BootTrigger") is not None
        checks["logon_s4u"] = tree.findtext(".//{*}Principal/{*}LogonType") == "S4U"
        checks["runlevel_expected"] = tree.findtext(".//{*}Principal/{*}RunLevel") == runlevel
        command = tree.findtext(".//{*}Actions/{*}Exec/{*}Command")
        arguments = tree.findtext(".//{*}Actions/{*}Exec/{*}Arguments")
        working = tree.findtext(".//{*}Actions/{*}Exec/{*}WorkingDirectory")
        if checks["runtime_valid"]:
            checks["command_matches"] = bool(command) and path_equal(command.strip('"'), runtime.get("python"))
            checks["arguments_match"] = bool(arguments) and path_equal(arguments.strip().strip('"'), runtime.get("launcher"))
            checks["working_dir_matches"] = bool(working) and path_equal(working.strip('"'), runtime.get("root"))
    except (ET.ParseError, OSError, ValueError, TypeError):
        pass
    return checks


def task_contract(xml: str | None, runtime: dict, runlevel: str) -> bool:
    """Valida tarefa existente: boot, S4U, nível e ação exata fixada."""
    return all(task_contract_checks(xml, runtime, runlevel).values())


RECEIPT_CHECK_NAMES = (
    "present", "size_ok", "json_valid", "contract", "host",
    "source_sha_valid", "source_sha_matches_installed", "cluster",
    "database", "cluster_identity", "archive", "backup_verified",
    "restore_verified", "captured_at",
)


def receipt_checks(
    path: Path, expected_sha: str | None, now: datetime,
) -> tuple[dict[str, bool], str | None]:
    """Confere o recibo backup/restore só por booleanos e código de bloqueio.

    Nunca devolve valores do recibo: só os sub-checks e o primeiro código.
    """
    checks = {name: False for name in RECEIPT_CHECK_NAMES}
    try:
        if not path.is_file():
            return checks, "backup_restore_receipt_missing"
        checks["present"] = True
        if path.stat().st_size > MAX_RECEIPT_BYTES:
            return checks, "backup_restore_receipt_too_large"
        checks["size_ok"] = True
        data = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError):
        return checks, "backup_restore_receipt_invalid"
    if not isinstance(data, dict):
        return checks, "backup_restore_receipt_invalid"
    checks["json_valid"] = True

    checks["contract"] = data.get("contract") == RECEIPT_CONTRACT
    checks["host"] = data.get("host") == HOST
    source_sha = data.get("source_sha")
    checks["source_sha_valid"] = (
        isinstance(source_sha, str) and SHA40.fullmatch(source_sha) is not None
    )
    checks["source_sha_matches_installed"] = bool(
        checks["source_sha_valid"] and expected_sha is not None and source_sha == expected_sha
    )
    checks["cluster"] = data.get("cluster") == "15/main" and data.get("port") == TARGET_CLUSTER[2]
    checks["database"] = data.get("database") == "reqsys" and data.get("role") == "reqsys_app"
    system_identifier = data.get("system_identifier")
    checks["cluster_identity"] = isinstance(system_identifier, str) and bool(system_identifier)
    archive = data.get("archive_sha256")
    checks["archive"] = isinstance(archive, str) and SHA256.fullmatch(archive) is not None
    checks["backup_verified"] = data.get("backup_verified") is True
    checks["restore_verified"] = data.get("restore_verified") is True
    captured_raw = data.get("captured_at")
    captured_ok = False
    if isinstance(captured_raw, str):
        try:
            parsed = datetime.fromisoformat(captured_raw.replace("Z", "+00:00"))
            captured_ok = (
                parsed.tzinfo is not None and parsed.utcoffset() is not None and parsed <= now
            )
        except ValueError:
            captured_ok = False
    checks["captured_at"] = captured_ok

    ordered_reasons = (
        ("contract", "backup_restore_receipt_contract_mismatch"),
        ("host", "backup_restore_receipt_host_mismatch"),
        ("source_sha_valid", "source_sha_invalid"),
        ("cluster", "backup_restore_receipt_cluster_mismatch"),
        ("database", "backup_restore_receipt_database_mismatch"),
        ("cluster_identity", "backup_restore_receipt_cluster_identity_missing"),
        ("archive", "backup_restore_receipt_archive_invalid"),
        ("backup_verified", "backup_not_verified"),
        ("restore_verified", "restore_not_verified"),
        ("captured_at", "backup_restore_receipt_captured_at_invalid"),
    )
    for name, code in ordered_reasons:
        if not checks[name]:
            return checks, code
    if not checks["source_sha_matches_installed"]:
        if expected_sha is None:
            return checks, "broker_runtime_invalid"
        return checks, "backup_restore_receipt_sha_mismatch"
    return checks, None


def parse_cluster_rows(raw: str | None) -> dict:
    """Espelha as regras formais do probe de cluster, sem executar nada."""
    outcome: dict = {"valid": False, "present": False, "port": None, "status": None}
    if raw is None:
        return outcome
    lines = [line for line in raw.splitlines() if line.strip()]
    if not lines:
        return outcome
    seen: set[tuple[str, str]] = set()
    rows = []
    for line in lines:
        words = line.split()
        if len(words) < 7:
            return outcome
        version, name, port_raw, status = words[0], words[1], words[2], words[3]
        if re.fullmatch(r"[0-9]{1,2}", version) is None:
            return outcome
        if re.fullmatch(r"[A-Za-z0-9_-]{1,32}", name) is None:
            return outcome
        if status not in CLUSTER_STATES:
            return outcome
        if not port_raw.isdecimal():
            return outcome
        port = int(port_raw)
        if not 1 <= port <= 65535:
            return outcome
        key = (version, name.casefold())
        if key in seen:
            return outcome
        seen.add(key)
        rows.append((version, name, port, status))
    outcome["valid"] = True
    for version, name, port, status in rows:
        if version == TARGET_CLUSTER[0] and name.casefold() == TARGET_CLUSTER[1].casefold():
            outcome.update({"present": True, "port": port, "status": status})
            break
    return outcome


def parse_unit_state(raw: str | None) -> str | None:
    """Devolve só o LoadState normalizado da unidade postgresql.service."""
    if raw is None:
        return None
    allowed = {"loaded", "not-found", "masked", "error", "unknown"}
    values: dict[str, str] = {}
    for line in raw.splitlines():
        key, sep, value = line.partition("=")
        if not sep:
            continue
        normalized = key.strip().casefold()
        if normalized in ("loadstate", "activestate", "unitfilestate"):
            values[normalized] = value.strip().casefold()
    load_state = values.get("loadstate")
    if load_state is None:
        return None
    return load_state if load_state in allowed else "unknown"


def query_task_xml(task_name: str) -> str | None:
    """Somente schtasks /Query: nunca /Run, /Create ou /Change."""
    try:
        process = subprocess.run(
            ["schtasks.exe", "/Query", "/TN", task_name, "/XML"],
            capture_output=True, text=True, check=False, timeout=15,
            encoding=locale.getpreferredencoding(False) or "utf-8", errors="replace",
        )
        return process.stdout if process.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def elevated_token() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError, ValueError):
        return False


def local_gh_auth() -> bool:
    gh = shutil.which("gh")
    if not gh:
        return False
    env = {key: value for key, value in os.environ.items()
           if key.upper() not in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN")}
    try:
        result = subprocess.run(
            [gh, "auth", "status", "--hostname", "github.com"],
            env=env, capture_output=True, text=True, timeout=15, check=False,
        )
        # stdout/stderr podem conter informações da conta: nunca serializar.
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


_WSL_LSCLUSTERS = ("/usr/bin/pg_lsclusters", "-h")
_WSL_INIT_COMM = ("/bin/cat", "/proc/1/comm")
_WSL_SYSTEMD_STATE = ("/usr/bin/systemctl", "is-system-running")
_WSL_PSQL = ("/usr/bin/test", "-x", "/usr/bin/psql")
_WSL_PG_CTLCLUSTER = ("/usr/bin/test", "-x", "/usr/bin/pg_ctlcluster")
_WSL_UNIT_SHOW = (
    "/usr/bin/systemctl", "show", "postgresql.service", "--no-pager",
    "--property=LoadState", "--property=ActiveState", "--property=UnitFileState",
)

_SAFETY_FLAGS = {
    "started_anything": False, "database_started": False,
    "configuration_changed": False, "production_touched": False,
    "secrets_logged": False, "receipt_contents_logged": False,
}


def inspect_native_recovery(
    *, base: Path, host: str, platform: str,
    query_xml: Callable[[str], str | None],
    wsl_exec: Callable[[tuple[str, ...]], tuple[int, str] | None],
    now: datetime,
) -> dict:
    """Preflight local da operação recover-reqsys-dev-native.

    Honestidade de escopo: os coletores originais exigem proveniência de CI
    (run_id, correlation_id) que uma sessão local autenticada não pode
    fabricar. Este preflight NÃO forja esses relatórios: confere apenas os
    pré-requisitos físicos e formais pelas mesmas evidências, por sondas
    locais fixas e somente leitura. A qualificação final continua sendo da
    própria operação, fail-closed, antes de qualquer start.
    """
    if host.casefold() != HOST.casefold() or platform != "nt":
        return {
            "schema_version": "1",
            "status": "BLOCKED_WRONG_HOST_OR_PLATFORM",
            "host_expected": HOST,
            "prerequisites": {},
            "blocked_reasons": {"host_or_platform": "wrong_host_or_platform"},
            **_SAFETY_FLAGS,
        }

    leaf = TASKS["broker"][1]
    runtime = installed_runtime(base, leaf)
    release: Path | None = None
    if runtime.get("valid") and runtime.get("source_sha"):
        release = base / "ReqSys" / leaf / "releases" / str(runtime["source_sha"])
    scripts_dir = release / "scripts" if release is not None else None

    def script_file(name: str) -> Path | None:
        return scripts_dir / name if scripts_dir is not None else None

    recovery_path = script_file(RECOVERY_SCRIPT)
    recovery_script_present = bool(recovery_path is not None and recovery_path.is_file())

    broker_allows = False
    broker_path = script_file("desktop_admin_broker.py")
    if broker_path is not None:
        try:
            if broker_path.is_file() and broker_path.stat().st_size <= 2_000_000:
                broker_allows = "recover-reqsys-dev-native" in broker_path.read_text(
                    encoding="utf-8", errors="replace"
                )
        except OSError:
            broker_allows = False

    collectors_present = bool(
        scripts_dir is not None
        and all((scripts_dir / module).is_file() for module in COLLECTOR_MODULES)
    )

    prerequisites: dict[str, bool] = {}
    blocked: dict[str, str] = {}

    prerequisites["broker_runtime_valid"] = bool(runtime.get("valid"))
    if not prerequisites["broker_runtime_valid"]:
        blocked["broker_runtime_valid"] = "broker_runtime_invalid"

    prerequisites["broker_task_contract"] = task_contract(
        query_xml(TASKS["broker"][0]), runtime, TASKS["broker"][2]
    )
    if not prerequisites["broker_task_contract"]:
        blocked["broker_task_contract"] = "broker_task_contract_mismatch"

    prerequisites["recovery_script_present"] = recovery_script_present
    if not recovery_script_present:
        blocked["recovery_script_present"] = "recovery_script_missing"

    prerequisites["broker_allows_recovery_command"] = broker_allows
    if not broker_allows:
        blocked["broker_allows_recovery_command"] = "broker_recovery_command_not_allowed"

    prerequisites["collectors_present"] = collectors_present
    if not collectors_present:
        blocked["collectors_present"] = "collectors_missing"

    receipt_path = base / "ReqSys" / leaf / "evidence" / RECEIPT_FILE
    expected_sha = runtime.get("source_sha") if runtime.get("valid") else None
    receipt, receipt_reason = receipt_checks(receipt_path, expected_sha, now)
    prerequisites["backup_restore_receipt_valid"] = all(receipt.values())
    if not prerequisites["backup_restore_receipt_valid"]:
        blocked["backup_restore_receipt"] = receipt_reason or "backup_restore_receipt_invalid"

    # --- Cluster e ambiente WSL: argv fixos, somente leitura. ---
    cluster_present = cluster_port_matches = cluster_state_known = False
    ls_result = wsl_exec(_WSL_LSCLUSTERS)
    if ls_result is None or ls_result[0] != 0:
        blocked["cluster_present"] = "wsl_probe_unavailable"
        blocked["cluster_port_matches"] = "wsl_probe_unavailable"
        blocked["cluster_state_known"] = "wsl_probe_unavailable"
    else:
        parsed = parse_cluster_rows(ls_result[1])
        if parsed["valid"]:
            cluster_present = bool(parsed["present"])
            cluster_port_matches = bool(
                cluster_present and parsed["port"] == TARGET_CLUSTER[2]
            )
            cluster_state_known = bool(
                cluster_present and parsed["status"] in CLUSTER_STATES
            )
            if not cluster_present:
                blocked["cluster_present"] = "cluster_absent"
                blocked["cluster_port_matches"] = "cluster_absent"
                blocked["cluster_state_known"] = "cluster_absent"
            elif not cluster_port_matches:
                blocked["cluster_port_matches"] = "cluster_port_mismatch"
        else:
            target_words: list[str] | None = None
            for line in ls_result[1].splitlines():
                words = line.split()
                if (
                    len(words) >= 4 and words[0] == TARGET_CLUSTER[0]
                    and words[1].casefold() == TARGET_CLUSTER[1].casefold()
                ):
                    target_words = words
                    break
            if target_words is None:
                blocked["cluster_present"] = "cluster_absent"
                blocked["cluster_port_matches"] = "cluster_absent"
                blocked["cluster_state_known"] = "cluster_absent"
            else:
                cluster_present = True
                if target_words[2].isdecimal():
                    cluster_port_matches = int(target_words[2]) == TARGET_CLUSTER[2]
                if not cluster_port_matches:
                    blocked["cluster_port_matches"] = "cluster_port_mismatch"
                blocked["cluster_state_known"] = "cluster_state_unknown"
    prerequisites["cluster_present"] = cluster_present
    prerequisites["cluster_port_matches"] = cluster_port_matches
    prerequisites["cluster_state_known"] = cluster_state_known

    init_result = wsl_exec(_WSL_INIT_COMM)
    systemd_result = wsl_exec(_WSL_SYSTEMD_STATE)
    systemd_verified = bool(
        init_result is not None and init_result[0] == 0
        and init_result[1].strip() == "systemd"
        and systemd_result is not None and systemd_result[0] in (0, 1)
        and systemd_result[1].strip() in SYSTEMD_VERIFIED_STATES
    )
    prerequisites["systemd_verified"] = systemd_verified
    if not systemd_verified:
        blocked["systemd_verified"] = "systemd_not_verified"

    psql_result = wsl_exec(_WSL_PSQL)
    prerequisites["psql_present"] = bool(psql_result is not None and psql_result[0] == 0)
    if not prerequisites["psql_present"]:
        blocked["psql_present"] = "psql_absent"

    ctl_result = wsl_exec(_WSL_PG_CTLCLUSTER)
    prerequisites["cluster_tool_present"] = bool(
        ctl_result is not None and ctl_result[0] == 0
    )
    if not prerequisites["cluster_tool_present"]:
        blocked["cluster_tool_present"] = "cluster_tool_absent"

    unit_result = wsl_exec(_WSL_UNIT_SHOW)
    unit_loaded = bool(
        unit_result is not None and unit_result[0] in (0, 1, 4)
        and parse_unit_state(unit_result[1]) == "loaded"
    )
    prerequisites["postgres_unit_loaded"] = unit_loaded
    if not unit_loaded:
        blocked["postgres_unit_loaded"] = "postgres_unit_not_loaded"

    ready = all(prerequisites.values())
    return {
        "schema_version": "1",
        "status": (
            "NATIVE_RECOVERY_PREREQUISITES_READY" if ready
            else "BLOCKED_NATIVE_RECOVERY_PREREQUISITES"
        ),
        "host_expected": HOST,
        "environment": "local/DEV",
        "prerequisites": prerequisites,
        "receipt_checks": receipt,
        "blocked_reasons": blocked,
        **_SAFETY_FLAGS,
    }


def query_wsl(argv: tuple[str, ...]) -> tuple[int, str] | None:
    """Sonda WSL fixa e somente leitura via wsl.exe; nunca comando arbitrário."""
    try:
        process = subprocess.run(
            ["wsl.exe", "--exec", *argv],
            capture_output=True, text=True, check=False, timeout=20, shell=False,
            encoding=locale.getpreferredencoding(False) or "utf-8", errors="replace",
        )
    except (OSError, subprocess.SubprocessError):
        return None
    stdout = process.stdout or ""
    if len(stdout.encode("utf-8", errors="replace")) > 16384:
        return None
    return process.returncode, stdout


def inspect(
    *, base: Path, host: str, platform: str, elevated: bool,
    gh_authenticated: bool, query_xml: Callable[[str], str | None],
) -> dict:
    if host.casefold() != HOST.casefold() or platform != "nt":
        return {"schema_version": "1", "preflight_completed": False,
                "status": "BLOCKED_WRONG_HOST_OR_PLATFORM", "host_expected": HOST}
    runtimes = {key: installed_runtime(base, spec[1]) for key, spec in TASKS.items()}
    task_checks = {
        key: task_contract_checks(query_xml(spec[0]), runtimes[key], spec[2])
        for key, spec in TASKS.items()
    }
    tasks = {key: all(checks.values()) for key, checks in task_checks.items()}
    runtime_ok = all(v["valid"] for v in runtimes.values())
    task_ok = all(tasks.values())
    if not runtime_ok:
        status = "BLOCKED_PERSISTENT_RUNTIME_INVALID"
    elif not task_ok and not elevated:
        status = "BLOCKED_ADMIN_ELEVATION_REQUIRED"
    elif not task_ok:
        status = "NATIVE_REPAIR_ELIGIBLE_NOT_EXECUTED"
    elif not gh_authenticated:
        status = "BLOCKED_GH_LOCAL_AUTH_UNAVAILABLE"
    else:
        status = "EXISTING_TASKS_AND_AUTH_READY"
    return {
        "schema_version": "1", "preflight_completed": True,
        "host_expected": HOST, "environment": "local/DEV",
        "status": status, "runner_is_elevated": bool(elevated),
        "gh_local_auth_available": bool(gh_authenticated),
        "task_contract": tasks,
        "task_contract_checks": task_checks,
        "runtime_contract": {k: v["valid"] for k, v in runtimes.items()},
        "runtime_source_sha": {k: v["source_sha"] for k, v in runtimes.items()},
        "repaired": False, "task_created_or_modified": False,
        "production_touched": False, "secrets_logged": False,
        "reboot_performed": False, "rdc_required": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm", required=True)
    parser.add_argument("--native-recovery", action="store_true")
    args = parser.parse_args()
    if args.confirm != CONFIRM:
        print(json.dumps({"status": "BLOCKED_CONFIRMATION_INVALID", "preflight_completed": False}))
        return 2
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        print(json.dumps({"status": "BLOCKED_LOCALAPPDATA_MISSING", "preflight_completed": False}))
        return 2
    evidence = inspect(
        base=Path(base), host=socket.gethostname(), platform=os.name,
        elevated=elevated_token(), gh_authenticated=local_gh_auth(),
        query_xml=query_task_xml,
    )
    legacy_ready = evidence["status"] in (
        "NATIVE_REPAIR_ELIGIBLE_NOT_EXECUTED", "EXISTING_TASKS_AND_AUTH_READY"
    )
    if not args.native_recovery:
        print(json.dumps(evidence, sort_keys=True))
        return 0 if legacy_ready else 2
    native = inspect_native_recovery(
        base=Path(base), host=socket.gethostname(), platform=os.name,
        query_xml=query_task_xml, wsl_exec=query_wsl,
        now=datetime.now(timezone.utc),
    )
    evidence["native_recovery"] = native
    print(json.dumps(evidence, sort_keys=True))
    return 0 if (
        legacy_ready and native["status"] == "NATIVE_RECOVERY_PREREQUISITES_READY"
    ) else 2


if __name__ == "__main__":
    raise SystemExit(main())

