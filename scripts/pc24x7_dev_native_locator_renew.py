"""Renovação do localizador ReqSys DEV, sem provisionar o túnel ou a identidade."""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

ORIGIN = "http://127.0.0.1:8083"
ROUTES = {
    "/api/health": 200,
    "/api/runtime/health": 200,
    "/api/runtime/readiness": 200,
    "/api/runtime/build-info": 200,
    "/task-console": 200,
    "/@vite/client": 404,
    "/v1/cofre/runtime/control-status": 401,
    "/v1/teams-gateway/flow-bot/owners": 401,
}
URL_RE = re.compile(r"https://[a-z0-9]+(?:-[a-z0-9]+)*\.trycloudflare\.com")
PUBLISHER_DIGEST = "89ac805c7ee63c0f760d65529637451af458aa40ba693313fefefe4493ff3e01"
RESOLVER_DIGEST = "1ce07c6d0f8e96dad79aeaaa569d7267e40019a3244e4220e730bfeb7c696ce2"


class Blocked(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def ready(base: str) -> bool:
    opener = build_opener(NoRedirect())
    for path, expected in ROUTES.items():
        request = Request(base + path, headers={"User-Agent": "ReqSysDevLocatorRenew/1.0"})
        try:
            with opener.open(request, timeout=4) as response:
                status = response.status
        except HTTPError as exc:
            status = exc.code
            exc.close()
        except OSError:
            return False
        if status != expected:
            return False
    return True


def exact(path: Path, digest: str) -> Path:
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise Blocked("integrity_mismatch")
    return path


def publish_checked(publisher, url: str) -> int:
    # O publicador legado admite um envelope vazio; esta integração o impede
    # inclusive se o segundo probe interno divergir do primeiro.
    original = publisher.healthy_urls

    def require_current():
        if original() != [url]:
            raise Blocked("publisher_health_not_confirmed")
        return [url]

    publisher.healthy_urls = require_current
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            return publisher.main()
    finally:
        publisher.healthy_urls = original


def atomic_json(target: Path, value):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8",
                                     dir=target.parent, delete=False) as stream:
        temporary = Path(stream.name)
        json.dump(value, stream, sort_keys=True)
    try:
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def readback(node: Path, resolver: Path, url: str, started: int, expected_expires: int):
    env = os.environ.copy()
    for key in ("GITHUB_OUTPUT", "NODE_OPTIONS", "NODE_PATH"):
        env.pop(key, None)
    result = subprocess.run([str(node), str(resolver)], capture_output=True,
                            timeout=12, check=False, env=env)
    if result.returncode != 0:
        raise Blocked("independent_readback_failed")
    data = json.loads(result.stdout)
    issued = data.get("issued_at")
    expires = data.get("expires_at")
    if (data.get("selected_url") != url or not isinstance(issued, int)
            or not isinstance(expires, int) or issued < started
            or expires != expected_expires or expires - issued != 900):
        raise Blocked("independent_readback_mismatch")
    return {"issued_at": issued, "expires_at": expires}


def run(root: Path, node: Path, expected_host: str) -> None:
    if not expected_host or os.environ.get("COMPUTERNAME", "").upper() != expected_host.upper():
        raise Blocked("wrong_host")
    if not node.is_absolute() or not node.is_file():
        raise Blocked("node_unavailable")
    directory = root / "NativeDevTunnel"
    candidate = json.loads((directory / "candidate.json").read_text(encoding="utf-8-sig"))
    url = candidate.get("url")
    if not isinstance(url, str) or not URL_RE.fullmatch(url):
        raise Blocked("invalid_tunnel_url")
    resolver = exact(directory / "renew-resolver.mjs", RESOLVER_DIGEST)
    source = exact(root / "RuntimeSupervisor/scripts/pc24x7_dev_locator_publisher.py",
                   PUBLISHER_DIGEST)
    if not ready(ORIGIN) or not ready(url):
        raise Blocked("readiness_failed_no_publish")
    spec = importlib.util.spec_from_file_location("verified_locator_publisher", source)
    publisher = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(publisher)
    publisher.parse_args = lambda: argparse.Namespace(bootstrap_identity=False, confirm="")
    publisher.CF_STATE = directory / "renew-locator-input.json"
    publisher.PUBLISH_STATE = directory / "renew-locator-result.json"
    atomic_json(publisher.CF_STATE, {"tunnels": [{"url": url}]})
    started = int(time.time())
    if publish_checked(publisher, url) != 0:
        raise Blocked("publisher_rejected")
    result = json.loads(publisher.PUBLISH_STATE.read_text(encoding="utf-8"))
    if result.get("healthy_url_count") != 1 or result.get("publish_status") != 200:
        raise Blocked("publication_unconfirmed")
    # A publicação pode demorar alguns segundos para aparecer no GET público.
    # Repetir somente a leitura: jamais republicar no mesmo ciclo.
    for delay in (0, 2, 4, 8):
        time.sleep(delay)
        try:
            receipt = readback(node, resolver, url, started, result.get("expires_at"))
            break
        except (Blocked, subprocess.TimeoutExpired):
            if delay == 8:
                raise
    history_path = directory / "renew-readback.json"
    history = json.loads(history_path.read_text(encoding="utf-8")) if history_path.exists() else []
    if not isinstance(history, list):
        raise Blocked("invalid_receipt_history")
    history = [record for record in history if isinstance(record, dict)
               and record.get("issued_at", 0) < receipt["issued_at"]]
    atomic_json(history_path, (history + [receipt])[-4:])


def main():
    import msvcrt
    import sys

    root = Path(os.environ["LOCALAPPDATA"]) / "ReqSys"
    lock = root / "NativeDevTunnel/renew-run.lock"
    try:
        with lock.open("a+b") as handle:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            try:
                run(root, Path(sys.argv[1]), sys.argv[2])
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    except Blocked as exc:
        print(f"DEV_LOCATOR_BLOCKED:{exc}")
        return 2
    except Exception as exc:
        print(f"DEV_LOCATOR_BLOCKED:{type(exc).__name__}")
        return 2
    print("DEV_LOCATOR_RENEWED_VERIFIED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
