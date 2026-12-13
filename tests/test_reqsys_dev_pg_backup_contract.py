"""Local contract checks; these never connect to a PostgreSQL instance."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
BACKUP = SCRIPTS / "reqsys_dev_pg_backup.sh"
REHEARSAL = SCRIPTS / "reqsys_dev_native_restore_rehearsal.sh"
API = SCRIPTS / "reqsys_dev_native_api_pg_rehearsal.sh"


@pytest.mark.parametrize("script", [BACKUP, REHEARSAL, API])
def test_valid_bash(script):
    bash = shutil.which("bash")
    if bash is None or os.name == "nt":
        pytest.skip("requires native Bash")
    result = subprocess.run([bash, "-n", str(script)], capture_output=True, check=False)
    assert result.returncode == 0, result.stderr.decode()


def test_invalid_profile_fails_before_any_backup(tmp_path):
    bash = shutil.which("bash")
    if bash is None or os.name == "nt":
        pytest.skip("requires native Bash")
    profile = tmp_path / "profile"
    custody = tmp_path / "custody"
    profile.mkdir(mode=0o700)
    custody.mkdir(mode=0o700)
    result = subprocess.run(
        [bash, str(BACKUP), str(profile), str(custody), "A" * 40],
        capture_output=True,
        text=True,
        check=False,
        timeout=5,
    )
    assert result.returncode == 2
    assert result.stderr.strip() == "SOURCE_PROFILE_INCOMPLETE"
    assert not list(custody.iterdir())


def test_checks_precede_capture_and_promotion():
    source = BACKUP.read_text(encoding="utf-8")
    gates = (
        "SOURCE_IDENTITY_MISMATCH",
        "SOURCE_VERSION_MISMATCH",
        "BACKUP_CAPTURE_FAILED",
        "RESTORE_INVENTORY_MISMATCH",
        "ENCRYPTED_READBACK_FAILED",
        "CUSTODY_COMMIT_FAILED",
    )
    offsets = [source.index(gate) for gate in gates]
    assert offsets == sorted(set(offsets))
    assert "default_transaction_read_only=on" in source
    assert "listen_addresses=''" in source
    assert "ln --" in source
