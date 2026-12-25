#!/usr/bin/env python3
"""Read-only, SHA-bound evidence collector for the existing required-check inventory."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

SHA = re.compile(r"[0-9a-f]{40}")
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
MAX_PAGES = 50
PER_PAGE = 100


class CollectionError(Exception):
    """Only sanitized, fixed diagnostic codes may be published."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class GitHubRead:
    def __init__(self, repo, token):
        if not REPO.fullmatch(repo) or not token:
            raise CollectionError("invalid_repo_or_missing_token")
        self.root = "https://api.github.com/repos/" + repo
        self.token = token
        self.opener = build_opener(NoRedirect())
        self.deadline = time.monotonic() + 240

    def __call__(self, path, **query):
        if not path.startswith("/") or path.startswith("//") or "?" in path:
            raise CollectionError("invalid_api_path")
        url = self.root + path + ("?" + urlencode(query) if query else "")
        request = Request(url, headers={
            "Authorization": "Bearer " + self.token,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "reqsys-required-checks-inventory",
        }, method="GET")
        try:
            remaining = self.deadline - time.monotonic()
            if remaining <= 0:
                raise CollectionError("collection_deadline_exceeded")
            with self.opener.open(request, timeout=min(15, remaining)) as response:
                raw = response.read(16 * 1024 * 1024 + 1)
                if len(raw) > 16 * 1024 * 1024:
                    raise CollectionError("response_too_large")
                return json.loads(raw)
        except HTTPError as exc:
            raise CollectionError("http_" + str(exc.code)) from None
        except (URLError, TimeoutError, OSError, ValueError):
            raise CollectionError("transport_or_json_error") from None


def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False,
                                      separators=(",", ":")).encode()).hexdigest()


def id_key(item):
    value = item.get("id") if isinstance(item, dict) else None
    if type(value) is not int or value <= 0:
        raise CollectionError("record_identity_missing")
    return value


def paginate(get, path, *, field=None, key=id_key, **params):
    records, seen = [], set()
    total = None
    for page in range(1, MAX_PAGES + 1):
        response = get(path, per_page=PER_PAGE, page=page, **params)
        if field:
            if not isinstance(response, dict):
                raise CollectionError("invalid_page")
            count, items = response.get("total_count"), response.get(field)
            if type(count) is not int or count < 0:
                raise CollectionError("invalid_total_count")
            if total is not None and total != count:
                raise CollectionError("total_count_changed")
            total = count
        else:
            items = response
        if not isinstance(items, list) or len(items) > PER_PAGE:
            raise CollectionError("invalid_page")
        for item in items:
            identity = key(item)
            if identity in seen:
                raise CollectionError("duplicate_record_across_pages")
            seen.add(identity)
            records.append(item)
        if field:
            if len(records) > total:
                raise CollectionError("total_count_exceeded")
            if len(records) == total:
                return records, page
            if len(items) != PER_PAGE:
                raise CollectionError("pagination_incomplete")
        elif len(items) < PER_PAGE:
            return records, page
    raise CollectionError("pagination_limit")


def rule_key(rule):
    if not isinstance(rule, dict) or not isinstance(rule.get("type"), str):
        raise CollectionError("invalid_effective_rule")
    if type(rule.get("ruleset_id")) is not int:
        raise CollectionError("ruleset_identity_missing")
    return fingerprint(rule)


def check_requirement(item, app_field=None):
    if not isinstance(item, dict) or not isinstance(item.get("context"), str):
        raise CollectionError("invalid_required_context")
    context = item["context"]
    if not context.strip() or context != context.strip():
        raise CollectionError("invalid_required_context")
    app = item.get(app_field) if app_field else None
    if app in (None, -1):
        app = None
    elif type(app) is not int or app <= 0:
        raise CollectionError("invalid_required_integration")
    return context, app


def collect_protection(get):
    sources, requirements, errors = {}, [], []
    try:
        rules, pages = paginate(get, "/rules/branches/main", key=rule_key)
        for rule in rules:
            if rule["type"] != "required_status_checks":
                continue
            params = rule.get("parameters")
            checks = params.get("required_status_checks") if isinstance(params, dict) else None
            if not isinstance(checks, list):
                raise CollectionError("invalid_ruleset_checks")
            for item in checks:
                context, app = check_requirement(item, "integration_id")
                requirements.append((context, app, "ruleset:" + str(rule["ruleset_id"])))
        sources["effective_rules"] = {"state": "verified", "pages": pages,
                                      "sha256": fingerprint(sorted(map(fingerprint, rules))),
                                      "ruleset_ids": sorted({r["ruleset_id"] for r in rules})}
    except CollectionError as exc:
        requirements = [r for r in requirements if not r[2].startswith("ruleset:")]
        sources["effective_rules"] = {"state": "unknown", "reason": str(exc)}
        errors.append("effective_rules:" + str(exc))

    try:
        legacy = get("/branches/main/protection/required_status_checks")
        if not isinstance(legacy, dict) or not isinstance(legacy.get("contexts"), list):
            raise CollectionError("invalid_legacy_protection")
        checks = legacy.get("checks", [])
        if not isinstance(checks, list):
            raise CollectionError("invalid_legacy_protection")
        legacy_checks = [check_requirement(c, "app_id") for c in checks]
        pinned_names = {c for c, _ in legacy_checks}
        for context, app in legacy_checks:
            requirements.append((context, app, "legacy"))
        for context in legacy["contexts"]:
            name, _ = check_requirement({"context": context})
            if name not in pinned_names:
                requirements.append((name, None, "legacy"))
        sources["legacy_protection"] = {"state": "verified", "sha256": fingerprint(legacy)}
    except CollectionError as exc:
        requirements = [r for r in requirements if r[2] != "legacy"]
        sources["legacy_protection"] = {"state": "unknown", "reason": str(exc)}
        errors.append("legacy_protection:" + str(exc))
    policies = [{"context": c, "app_id": a, "source": s}
                for c, a, s in sorted(set(requirements), key=lambda x:(x[0], x[1] or 0, x[2]))]
    return {"collection_schema": 2, "contexts": sorted({p["context"] for p in policies}),
            "checks": [], "policies": policies, "sources": sources,
            "coverage": "complete" if not errors else "partial" if policies else "unknown",
            "collection_errors": errors}


def valid_sha(sha):
    return isinstance(sha, str) and SHA.fullmatch(sha) is not None


def head(get):
    ref = get("/git/ref/heads/main")
    obj = ref.get("object", {}) if isinstance(ref, dict) else {}
    sha = obj.get("sha") if isinstance(obj, dict) else None
    if not valid_sha(sha) or ref.get("ref") != "refs/heads/main":
        raise CollectionError("invalid_main_ref")
    return sha


def sample_checks(get, pr, sha, policies):
    if not valid_sha(sha) or type(pr) is not int or pr <= 0:
        raise CollectionError("invalid_sample_identity")
    checks, check_pages = paginate(get, f"/commits/{sha}/check-runs",
                                  field="check_runs", filter="latest")
    statuses, status_pages = paginate(get, f"/commits/{sha}/statuses")
    observed, check_by = set(), {}
    for check in checks:
        if check.get("head_sha") != sha:
            raise CollectionError("check_head_mismatch")
        name = check.get("name")
        if not isinstance(name, str) or not name.strip():
            raise CollectionError("invalid_check_context")
        app = check.get("app")
        app_id = app.get("id") if isinstance(app, dict) else None
        if type(app_id) is not int or app_id <= 0:
            app_id = None
        observed.add(name)
        check_by.setdefault(name, []).append(
            (app_id, check.get("status") == "completed" and check.get("conclusion") == "success"))
    status_by = {}
    for status in statuses:  # documented descending chronology; only latest per context
        name = status.get("context")
        if not isinstance(name, str) or not name.strip():
            raise CollectionError("invalid_status_context")
        observed.add(name)
        status_by.setdefault(name, status.get("state") == "success")
    grouped = {}
    for policy in policies:
        name, app_id = policy["context"], policy["app_id"]
        matched = [success for app, success in check_by.get(name, [])
                   if app_id is None or app == app_id]
        # Commit statuses don't identify a GitHub App; never satisfy a pinned rule.
        if app_id is None and name in status_by:
            matched.append(status_by[name])
        grouped.setdefault(name, []).append((bool(matched), bool(matched) and all(matched)))
    return {"pr_number": pr, "sha": sha, "contexts": sorted(observed),
            "verified_contexts": sorted(n for n, v in grouped.items() if all(p for p, _ in v)),
            "successful_contexts": sorted(n for n, v in grouped.items() if all(s for _, s in v)),
            "check_count": len(checks), "check_pages": check_pages,
            "status_count": len(statuses), "status_pages": status_pages,
            "collection_state": "complete"}


def collect(get, expected_sha, ref, repository, progress=None):
    start = time.monotonic()
    def emit(phase, **details):
        if progress:
            progress({"phase": phase, "elapsed_ms": int((time.monotonic()-start)*1000), **details})
    protection = {"collection_schema": 2, "contexts": [], "checks": [],
                  "coverage": "unknown", "policies": [], "sources": {}, "collection_errors": []}
    output = {"collection_schema": 2, "samples": [], "repository": repository,
              "main_sha": expected_sha, "ref": ref, "collection_errors": [],
              "sample_policy": "up_to_10_merged_from_30_recent_closed_main_prs"}
    try:
        if ref != "refs/heads/main" or not valid_sha(expected_sha) or head(get) != expected_sha:
            raise CollectionError("main_head_mismatch")
        protection = collect_protection(get)
        emit("protection", coverage=protection["coverage"])
        pulls = get("/pulls", state="closed", base="main", sort="updated",
                    direction="desc", per_page=30, page=1)
        if not isinstance(pulls, list) or len(pulls) > 30:
            raise CollectionError("invalid_pull_sample")
        selected = []
        for pull in pulls:
            if not isinstance(pull, dict) or "merged_at" not in pull:
                raise CollectionError("invalid_pull_sample")
            if pull["merged_at"] is None:
                continue
            base, prhead = pull.get("base"), pull.get("head")
            if (not isinstance(base, dict) or base.get("ref") != "main" or
                    not isinstance(prhead, dict) or not valid_sha(prhead.get("sha"))):
                raise CollectionError("invalid_pull_sample")
            selected.append((pull.get("number"), prhead["sha"]))
            if len(selected) == 10:
                break
        if len(set(selected)) != len(selected) or len({p for p, _ in selected}) != len(selected):
            raise CollectionError("duplicate_pull_sample")
        for pr, sha in selected:
            try:
                result = sample_checks(get, pr, sha, protection["policies"])
            except CollectionError as exc:
                result = {"pr_number": pr, "sha": sha, "contexts": [],
                          "verified_contexts": [], "successful_contexts": [],
                          "collection_state": "incomplete", "reason": str(exc)}
                output["collection_errors"].append("sample:" + str(pr) + ":" + str(exc))
            output["samples"].append(result)
            emit("sample", pr_number=pr, state=result["collection_state"], check_pages=result.get("check_pages", 0))
        if head(get) != expected_sha:
            raise CollectionError("main_changed_during_collection")
        if collect_protection(get) != protection:
            raise CollectionError("protection_changed_during_collection")
    except CollectionError as exc:
        output["collection_errors"].append(str(exc))
    emit("terminal", error_count=len(protection["collection_errors"])+len(output["collection_errors"]))
    return protection, output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--protection", type=Path, required=True)
    parser.add_argument("--samples", type=Path, required=True)
    args = parser.parse_args()
    repo, sha, ref = (os.environ.get(k, "") for k in ("GITHUB_REPOSITORY", "GITHUB_SHA", "GITHUB_REF"))
    try:
        client = GitHubRead(repo, os.environ.get("GH_TOKEN", ""))
        protection, samples = collect(client, sha, ref, repo, progress=lambda event: print(json.dumps(event), flush=True))
    except CollectionError as exc:
        protection = {"collection_schema": 2, "coverage": "unknown", "contexts": [],
                      "checks": [], "policies": [], "sources": {}, "collection_errors": [str(exc)]}
        samples = {"collection_schema": 2, "repository": repo, "main_sha": sha,
                   "ref": ref, "samples": [], "collection_errors": [str(exc)]}
    for path, data in ((args.protection, protection), (args.samples, samples)):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"coverage": protection["coverage"], "sample_count": len(samples["samples"]),
                      "error_count": len(protection["collection_errors"]) + len(samples["collection_errors"]),
                      "main_sha": sha}, ensure_ascii=False))
    return 0  # report-only collection; evaluator's strict mode owns failure decision


if __name__ == "__main__":
    raise SystemExit(main())
