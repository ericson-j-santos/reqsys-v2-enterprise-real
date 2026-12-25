"""Read one current health report over GitHub's existing actions:read grant.

No dispatch, no writes, no token in artifact/logs; only metadata and bytes.
"""
from __future__ import annotations

import json
import re
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPOSITORY = "ericson-j-santos/reqsys-v2-enterprise-real"
API = f"https://api.github.com/repos/{REPOSITORY}"
RUNS = "/actions/workflows/301198850/runs?branch=main&per_page=100"
LIMIT = 2_000_000

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def permitted_archive_location(url: str) -> bool:
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    return (parsed.scheme == "https" and parsed.username is None and parsed.password is None
            and parsed.port in (None, 443)
            and (host.endswith(".blob.core.windows.net") or host.endswith(".actions.githubusercontent.com")
                 or host.endswith(".githubusercontent.com")))

class GitHubRead:
    def __init__(self, token: str):
        self.token = token
        self.opener = build_opener(NoRedirect())

    def request(self, path: str, *, binary: bool = False):
        if not self.token or not path.startswith("/") or path.startswith("//"):
            raise ValueError("invalid_auth_or_path")
        req = Request(API + path, headers={"Authorization": "Bearer " + self.token,
                      "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
        try:
            response = self.opener.open(req, timeout=15)
        except HTTPError as e:
            if not binary or e.code not in (302, 303, 307, 308):
                raise RuntimeError("github_read_failed") from None
            location = e.headers.get("Location", "")
            e.close()
            if not permitted_archive_location(location):
                raise RuntimeError("untrusted_archive_location") from None
            # Deliberately do not forward Authorization to the signed download URL.
            response = self.opener.open(Request(location), timeout=15)
        with response:
            raw = response.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError("source_too_large")
        return raw if binary else json.loads(raw)

def latest_run(reader):
    page = reader.request(RUNS)
    rows = page["workflow_runs"]
    # The API returns newest first. Refuse ambiguous/incomplete ordering, never
    # choose an older success after a newer failure or queued run.
    if not isinstance(rows, list) or not rows or len(rows) > 100:
        raise ValueError("missing_runs")
    ids = [(r["run_number"], r["id"]) for r in rows]
    if any(type(n) is not int or n <= 0 or type(i) is not int or i <= 0 for n,i in ids):
        raise ValueError("invalid_run_id")
    if len({n for n,i in ids}) != len(rows) or len({i for n,i in ids}) != len(rows):
        raise ValueError("ambiguous_runs")
    return max(rows, key=lambda r:r["run_number"])

def collect_health_source(reader, expected_sha: str):
    """Return independently observed metadata and exact ZIP or fail closed."""
    if not re.fullmatch(r"[0-9a-f]{40}", expected_sha):
        return None, None
    try:
        if reader.request("/branches/main")["commit"]["sha"] != expected_sha:
            return None,None
        first = latest_run(reader)
        rid = first["id"]
        row = reader.request(f"/actions/runs/{rid}")
        if (row["id"] != rid or row["head_sha"] != expected_sha
            or row["workflow_id"] != 301198850 or row["head_branch"] != "main"
            or row["status"] != "completed" or row["conclusion"] != "success"
            or row["run_attempt"] != 1 or row["run_number"] != first["run_number"]
            or row["repository"]["full_name"] != REPOSITORY
            or row["head_repository"]["full_name"] != REPOSITORY):
            return None,None
        path = f"/actions/runs/{rid}/artifacts?per_page=100"
        items = reader.request(path)
        artifacts = items["artifacts"]
        if items["total_count"] != len(artifacts):
            return None,None
        matches = [a for a in artifacts if a["name"] == "runtime-health-validator-evidence"]
        if len(matches)!=1:
            return None,None
        a = matches[0]
        aid = a["id"]
        if (type(aid) is not int or aid <= 0 or a["expired"] is not False
            or type(a["size_in_bytes"]) is not int or not 0 < a["size_in_bytes"] <= LIMIT):
            return None,None
        archive = reader.request(f"/actions/artifacts/{aid}/zip",binary=True)
        # Read again to detect re-run, supersession, artifact replacement or base drift.
        if (reader.request(path) != items or reader.request(f"/actions/runs/{rid}") != row
            or latest_run(reader)["id"] != rid
            or reader.request("/branches/main")["commit"]["sha"] != expected_sha):
            return None,None
        return {"run":row,"artifacts":artifacts}, archive
    except (KeyError, TypeError, ValueError, AttributeError, OSError, RuntimeError):
        return None,None
