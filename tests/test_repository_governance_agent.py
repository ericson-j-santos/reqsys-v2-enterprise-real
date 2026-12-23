import json
import os
import subprocess
from pathlib import Path


WORKFLOW = Path(".github/workflows/repository-governance-agent.yml")


def _text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def test_agent_runs_when_main_advances_and_uses_trusted_pr_target() -> None:
    text = _text()
    assert "push:" in text
    assert "pull_request_target:" not in text
    assert 'workflows: ["Pre-PR Readiness Gate"]' in text
    assert "\n  pull_request:\n" not in text
    assert "branches: [main]" in text
    assert "workflow_dispatch:" in text
    assert "schedule:" not in text


def test_builtin_token_is_read_only_and_app_token_is_contents_write_only() -> None:
    text = _text()
    header = text.split("jobs:", maxsplit=1)[0]

    assert "permissions:\n  contents: read\n  pull-requests: read" in header
    assert "contents: write" not in header
    assert "pull-requests: write" not in header

    assert "actions/create-github-app-token@bcd2ba49218906704ab6c1aa796996da409d3eb1" in text
    assert "actions/create-github-app-token@v2" not in text
    assert "actions/github-script@v7" not in text
    assert "app-id: ${{ vars.REQSYS_STACK_REBASE_APP_ID }}" in text
    assert "private-key: ${{ secrets.REQSYS_STACK_REBASE_PRIVATE_KEY }}" in text
    assert "permission-contents: write" in text
    assert "permission-pull-requests: write" not in text
    assert "permission-actions: write" not in text
    assert "permission-issues: write" not in text


def test_reads_use_builtin_token_and_mutation_uses_app_token() -> None:
    text = _text()

    assert "github-token: ${{ github.token }}" in text
    assert "APP_TOKEN: ${{ steps.app-token.outputs.token }}" in text
    assert "GIT_CONFIG_KEY_0: 'http.https://github.com/.extraheader'" in text
    assert "GIT_CONFIG_VALUE_0: 'AUTHORIZATION: basic ' + basicAuth" in text
    assert "GH_PAT_ACTIONS" not in text
    assert "secrets.GITHUB_TOKEN" not in text


def test_app_configuration_fails_closed() -> None:
    text = _text()
    assert 'APP_ID: ${{ vars.REQSYS_STACK_REBASE_APP_ID }}' in text
    assert 'PRIVATE_KEY: ${{ secrets.REQSYS_STACK_REBASE_PRIVATE_KEY }}' in text
    assert "GitHub App governada não configurada." in text


def test_agent_limits_ci_fanout() -> None:
    text = _text()
    assert 'MAX_BRANCH_SYNCS: "3"' in text
    assert "updatesStarted >= maxSyncs" in text
    assert "branch_sync_budget_exhausted" in text


def test_agent_reads_current_base_branch_sha_instead_of_pr_snapshot_sha() -> None:
    text = _text()

    assert text.count("github.rest.repos.getBranch") == 4
    assert "branch: current.base.ref" in text
    assert "const baseSha = baseBranch.commit.sha;" in text
    assert "const baseSha = current.base.sha;" not in text


def test_agent_fails_closed_before_sync() -> None:
    text = _text()

    assert "current.head.sha !== expectedHeadSha" in text
    assert "current.mergeable === false" in text
    assert "current.mergeable_state === 'dirty'" in text
    assert "observed.mergeable === null" in text
    assert "external_fork" in text
    assert "draft" in text
    assert "remoteHead !== expectedHeadSha" in text
    assert "remoteBase !== baseSha" in text
    assert "head_changed_before_git_sync" in text
    assert "base_changed_before_git_sync" in text


def test_agent_uses_git_object_merge_and_non_force_push() -> None:
    text = _text()

    assert "git', ['init', '--bare'" in text
    assert "'merge-tree', '--write-tree', expectedHeadSha, baseSha" in text
    assert "'commit-tree', treeSha" in text
    assert "'-p', expectedHeadSha" in text
    assert "'-p', baseSha" in text
    assert "'push', '--porcelain', 'origin'" in text
    assert "newSha + ':refs/heads/' + headBranch" in text
    assert "--force" not in text
    assert "github.rest.pulls.updateBranch" not in text


def test_agent_requires_independent_post_read() -> None:
    text = _text()

    assert "async function confirmSync" in text
    assert "after.head.sha === expectedHeadSha" in text
    assert "basehead: baseSha + '...' + after.head.sha" in text
    assert "afterComparison.behind_by" in text
    assert "post_read_base_not_ancestor" in text
    assert "sync_not_confirmed" in text


def test_agent_never_executes_candidate_code() -> None:
    text = _text()
    self_sync = text.split("sync-current-pr:", maxsplit=1)[1].split(
        "sync-open-prs:", maxsplit=1
    )[0]

    assert "actions/checkout" not in self_sync
    assert "'init', '--bare'" in self_sync
    assert "'checkout'" not in self_sync
    assert "'switch'" not in self_sync


def test_agent_never_integrates_pr_or_deploys() -> None:
    text = _text()

    assert "github.rest.pulls.merge" not in text
    assert "merge_method" not in text
    assert "github.rest.repos.createDeployment" not in text
    assert "fly deploy" not in text.lower()
    assert "newSha + ':refs/heads/main'" not in text
    assert "A sincronização só atualiza a branch head; não integra PR na main" in text


def test_agent_has_scoped_concurrency_lane() -> None:
    text = _text()
    assert "group: repository-governance-agent-" in text
    assert "main-sync" in text
    assert "github.event.workflow_run.pull_requests[0].number" in text
    assert "cancel-in-progress: true" in text


def test_global_sync_only_runs_for_main_push_or_manual_dispatch() -> None:
    text = _text()
    marker = "sync-open-prs:"
    block = text.split(marker, maxsplit=1)[1]
    assert "if: github.event_name == 'push' || github.event_name == 'workflow_dispatch'" in block


def test_self_sync_only_runs_from_trusted_readiness() -> None:
    text = _text()
    marker = "sync-current-pr:"
    block = text.split(marker, maxsplit=1)[1].split("sync-open-prs:", maxsplit=1)[0]
    assert "if: github.event_name == 'workflow_run'" in block
    assert "context.payload.workflow_run.pull_requests[0].number" in block


def test_mutation_failures_are_explicit() -> None:
    text = _text()

    assert "git_push_failed" in text
    assert "invalid_merge_tree_sha" in text
    assert "invalid_merge_commit_sha" in text
    assert "post_read_base_not_ancestor" in text
    assert "sync_not_confirmed" in text
    assert "core.setFailed" in text


def _git(cwd: Path, *args: str, check: bool = True, env: dict[str, str] | None = None):
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )
    if check and result.returncode != 0:
        raise AssertionError(
            f"git {' '.join(args)} failed with {result.returncode}: "
            f"{result.stdout}\n{result.stderr}"
        )
    return result


def _commit_env() -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "GIT_AUTHOR_NAME": "reqsys-repository-governance[bot]",
            "GIT_AUTHOR_EMAIL": "actions@github.com",
            "GIT_COMMITTER_NAME": "reqsys-repository-governance[bot]",
            "GIT_COMMITTER_EMAIL": "actions@github.com",
        }
    )
    return env


def _build_sync_commit(
    worker: Path, expected_head_sha: str, base_sha: str, message: str
) -> str:
    merge_tree = _git(
        worker,
        "merge-tree",
        "--write-tree",
        expected_head_sha,
        base_sha,
    ).stdout.strip().splitlines()[0]
    return _git(
        worker,
        "commit-tree",
        merge_tree,
        "-p",
        expected_head_sha,
        "-p",
        base_sha,
        "-m",
        message,
        env=_commit_env(),
    ).stdout.strip()


def test_git_object_sync_smoke_and_concurrent_push_is_rejected(tmp_path: Path) -> None:
    remote = tmp_path / "remote.git"
    remote.mkdir()
    _git(remote, "init", "--bare")

    seed = tmp_path / "seed"
    seed.mkdir()
    _git(seed, "init")
    _git(seed, "config", "user.name", "test-user")
    _git(seed, "config", "user.email", "test@example.com")
    _git(seed, "branch", "-M", "main")
    (seed / "base.txt").write_text("base\n", encoding="utf-8")
    _git(seed, "add", "base.txt")
    _git(seed, "commit", "-m", "base")
    _git(seed, "remote", "add", "origin", str(remote))
    _git(seed, "push", "-u", "origin", "main")

    _git(seed, "switch", "-c", "feature")
    (seed / "feature.txt").write_text("feature\n", encoding="utf-8")
    _git(seed, "add", "feature.txt")
    _git(seed, "commit", "-m", "feature")
    feature_sha = _git(seed, "rev-parse", "HEAD").stdout.strip()
    _git(seed, "push", "-u", "origin", "feature")

    _git(seed, "switch", "main")
    (seed / "main.txt").write_text("main advanced\n", encoding="utf-8")
    _git(seed, "add", "main.txt")
    _git(seed, "commit", "-m", "main advanced")
    base_sha = _git(seed, "rev-parse", "HEAD").stdout.strip()
    _git(seed, "push", "origin", "main")

    worker = tmp_path / "worker.git"
    worker.mkdir()
    _git(worker, "init", "--bare")
    _git(worker, "remote", "add", "origin", str(remote))
    _git(
        worker,
        "fetch",
        "--no-tags",
        "origin",
        "+refs/heads/main:refs/remotes/origin/main",
        "+refs/heads/feature:refs/remotes/origin/feature",
    )
    assert _git(worker, "rev-parse", "refs/remotes/origin/feature").stdout.strip() == feature_sha
    assert _git(worker, "rev-parse", "refs/remotes/origin/main").stdout.strip() == base_sha

    sync_sha = _build_sync_commit(worker, feature_sha, base_sha, "sync feature with main")
    _git(worker, "push", "origin", f"{sync_sha}:refs/heads/feature")

    assert _git(remote, "rev-parse", "refs/heads/feature").stdout.strip() == sync_sha
    assert _git(remote, "merge-base", "--is-ancestor", base_sha, sync_sha).returncode == 0
    parents = _git(worker, "show", "-s", "--format=%P", sync_sha).stdout.strip().split()
    assert parents == [feature_sha, base_sha]

    _git(seed, "branch", "feature-race", feature_sha)
    _git(seed, "push", "origin", "feature-race")

    race_worker = tmp_path / "race-worker.git"
    race_worker.mkdir()
    _git(race_worker, "init", "--bare")
    _git(race_worker, "remote", "add", "origin", str(remote))
    _git(
        race_worker,
        "fetch",
        "--no-tags",
        "origin",
        "+refs/heads/main:refs/remotes/origin/main",
        "+refs/heads/feature-race:refs/remotes/origin/feature-race",
    )
    race_sync_sha = _build_sync_commit(
        race_worker,
        feature_sha,
        base_sha,
        "sync raced feature with main",
    )

    _git(seed, "switch", "feature-race")
    (seed / "concurrent.txt").write_text("concurrent\n", encoding="utf-8")
    _git(seed, "add", "concurrent.txt")
    _git(seed, "commit", "-m", "concurrent advance")
    concurrent_sha = _git(seed, "rev-parse", "HEAD").stdout.strip()
    _git(seed, "push", "origin", "feature-race")

    rejected = _git(
        race_worker,
        "push",
        "origin",
        f"{race_sync_sha}:refs/heads/feature-race",
        check=False,
    )
    assert rejected.returncode != 0
    assert _git(remote, "rev-parse", "refs/heads/feature-race").stdout.strip() == concurrent_sha

def test_recovered_draft_queue_is_serial_and_explicit() -> None:
    text = _text()
    assert "ci:recuperado" in text
    assert "recoveredPulls" in text
    assert "recoveredPulls.slice(0, 1)" in text
    assert "(observed.draft && !recoveredDraft)" in text
    assert "(current.draft && !currentRecoveredDraft)" in text
    assert "draft_not_recovered" in text


def _job_with_preflight(lane: str) -> str:
    text = _text()
    first, second = text.split("\n  sync-open-prs:\n", 1)
    return first if lane == "self" else second


def _preflight_script(lane: str) -> str:
    job = _job_with_preflight(lane)
    source = job.split("        id: readonly_eligibility\n", 1)[1]
    source = source.split("          script: |\n", 1)[1]
    source = source.split("\n      - name:", 1)[0]
    return "\n".join(line[12:] for line in source.splitlines() if line.strip())


def _has_readonly_preflight_guard(job: str, update_name: str) -> bool:
    names = [
        "Verificar elegibilidade somente leitura antes do token",
        "Validar configuração da GitHub App",
        "Gerar token temporário de branch sync",
        update_name,
    ]
    markers = ["      - name: " + name + "\n" for name in names]
    if not all(marker in job for marker in markers):
        return False
    if [job.index(marker) for marker in markers] != sorted(
        job.index(marker) for marker in markers
    ):
        return False
    condition = "        if: steps.readonly_eligibility.outputs.eligible == 'true'\n"
    if not all(marker + condition in job for marker in markers[1:]):
        return False
    before_token = job.split(markers[0], 1)[1].split(markers[1], 1)[0]
    return all(
        required in before_token
        for required in (
            "github-token:",
            "github.token",
            "core.setOutput('eligible', 'false')",
            "comparison.behind_by > 0",
            "core.setOutput('eligible', 'true')",
        )
    ) and "APP_TOKEN" not in before_token and "PRIVATE_KEY" not in before_token


def test_readonly_eligibility_precedes_token_request_both_lanes() -> None:
    assert _has_readonly_preflight_guard(
        _job_with_preflight("self"), "Atualizar PR atual com proteção por HEAD"
    )
    assert _has_readonly_preflight_guard(
        _job_with_preflight("global"), "Atualizar branches com proteção por HEAD"
    )


def test_guard_test_detects_unprotected_token_step() -> None:
    job = _job_with_preflight("self")
    assert _has_readonly_preflight_guard(job, "Atualizar PR atual com proteção por HEAD")
    original = (
        "      - name: Gerar token temporário de branch sync\n"
        "        if: steps.readonly_eligibility.outputs.eligible == 'true'\n"
    )
    assert original in job
    broken = job.replace(
        original, "      - name: Gerar token temporário de branch sync\n", 1
    )
    assert not _has_readonly_preflight_guard(
        broken, "Atualizar PR atual com proteção por HEAD"
    )


_NODE_PREFLIGHT_HARNESS = r"""
const fs = require('fs');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const options = input.options;
const owner = 'test-owner', repo = 'test-repo';
const pr = {
  number: 123, changed_files: 1,
  state: options.closed ? 'closed' : 'open',
  draft: !!options.draft,
  labels: options.recovered ? [{name: 'ci:recuperado'}] : [],
  base: {ref: options.nonMain ? 'develop' : 'main'},
  head: {
    sha: options.stale ? 'b'.repeat(40) : 'a'.repeat(40),
    repo: {full_name: options.foreign ? 'other/fork' : owner + '/' + repo},
  },
  mergeable: options.unknown ? null : true,
  mergeable_state: options.dirty ? 'dirty' : 'clean',
};
const calls = {compare: 0};
const github = {
  paginate: async (fn) => fn === 'files' ? [{filename:options.control || 'docs/a.md'}] : options.empty ? [] : [pr],
  rest: {
    pulls: {listFiles: "files", list: () => {}, get: async () => ({data: pr})},
    repos: {
      getBranch: async () => ({data: {commit: {sha: 'b'.repeat(40)}}}),
      compareCommitsWithBasehead: async () => {
        calls.compare += 1;
        if (options.compareFailure) throw new Error('COMPARE_UNAVAILABLE');
        return {data: {behind_by: options.invalidComparison ? null : (options.behind ?? 0)}};
      },
    },
  },
};
const context = {repo: {owner, repo}, payload: {workflow_run: {workflow_id:357164606, path:".github/workflows/pre-pr-readiness.yml", event:"pull_request", conclusion:"success", head_repository:{full_name:owner+"/"+repo}, head_sha:"a".repeat(40), pull_requests:[{number:123,head:{sha:"a".repeat(40)}}], ...options.source}}};
const fetch = async () => ({ok: !options.unavailable, json: async()=>({
  total_count:1, jobs:[{name:'READY_FOR_PR',run_id:44,run_attempt:1,head_sha:'a'.repeat(40),conclusion:'failure',
  steps:[{name:'SOURCE_STALE_ONLY_V1',number:10,conclusion:options.proof || 'success'},
  {name:'Bloquear publicação de PR quando não estiver pronta',number:11,conclusion:'failure'},
  ...(options.extra ? [{name:'other',conclusion:'failure'}] : [])]}]
})});
const outputs = {};
const core = {
  setOutput: (key, value) => { outputs[key] = value; },
  setFailed: (reason) => { throw new Error(reason); },
  notice: () => {},
};
(async () => {
  let error = null;
  try {
    const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
    await new AsyncFunction('github', 'context', 'core', 'fetch', input.source)(
      github, context, core, fetch
    );
  } catch (exception) {
    error = String(exception.message);
  }
  console.log(JSON.stringify({
    eligible: outputs.eligible, comparisons: calls.compare, error,
  }));
})();
"""


def _simulate_preflight(lane: str, options: dict) -> dict:
    result = subprocess.run(
        ["node", "-e", _NODE_PREFLIGHT_HARNESS],
        input=json.dumps({"source": _preflight_script(lane), "options": options}),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


def test_preflight_positive_negative_and_api_failure_both_lanes() -> None:
    cases = [
        ({"behind": 1}, "true", 1, None),
        ({"behind": 0}, "false", 1, None),
        ({"draft": True, "behind": 1}, "false", 0, None),
        ({"draft": True, "recovered": True, "behind": 1}, "true", 1, None),
        ({"foreign": True, "behind": 1}, "false", 0, None),
        ({"closed": True, "behind": 1}, "false", 0, None),
        ({"unknown": True, "behind": 1}, "false", 0, None),
        ({"dirty": True, "behind": 1}, "false", 0, None),
        ({"nonMain": True, "behind": 1}, "false", 0, None),
        ({"behind": 1, "compareFailure": True}, "false", 1, "COMPARE_UNAVAILABLE"),
    ]
    for lane in ("self", "global"):
        for options, eligible, comparisons, error in cases:
            observed = _simulate_preflight(lane, options)
            assert observed == {
                "eligible": eligible,
                "comparisons": comparisons,
                "error": error,
            }, f"lane={lane} options={options!r} observed={observed!r}"


def test_global_preflight_empty_list_is_noop_and_idempotent() -> None:
    expected = {"eligible": "false", "comparisons": 0, "error": None}
    for _ in range(2):
        assert _simulate_preflight("global", {"empty": True, "behind": 1}) == expected


def test_preflight_invalid_behind_value_fails_closed() -> None:
    for lane in ("self", "global"):
        assert _simulate_preflight(
            lane, {"behind": 1, "invalidComparison": True}
        ) == {
            "eligible": "false",
            "comparisons": 1,
            "error": "INVALID_BRANCH_COMPARISON",
        }


def test_guard_test_detects_unprotected_token_in_global_lane() -> None:
    job = _job_with_preflight("global")
    target = "Atualizar branches com proteção por HEAD"
    assert _has_readonly_preflight_guard(job, target)
    marker = (
        "      - name: Gerar token temporário de branch sync\n"
        "        if: steps.readonly_eligibility.outputs.eligible == 'true'\n"
    )
    assert marker in job
    broken = job.replace(
        marker, "      - name: Gerar token temporário de branch sync\n", 1
    )
    assert not _has_readonly_preflight_guard(broken, target)


def test_governance_validator_workflow_is_readonly_and_sha_bound() -> None:
    advisory = Path(".github/workflows/pr-quality-review.yml").read_text(encoding="utf-8")
    advisory_trigger = advisory.split("permissions:", 1)[0]
    assert "workflow_dispatch:" in advisory_trigger
    assert "\n  pull_request:\n" not in advisory_trigger
    source = Path(".github/workflows/pr-governed-ci-validation.yml").read_text(encoding="utf-8")
    assert "\n  pull_request:\n" in source
    assert '      - ".github/workflows/repository-governance-agent.yml"' in source
    assert "  validate-pr-ci:" in source
    assert "workflow_dispatch:" in source
    validator = source.split("\n  validator-pr-governance:\n", 1)[1]
    first_job, readback = validator.split("\n  validator-evidence-readback:\n", 1)
    assert "github.event.pull_request.head.repo.full_name == github.repository" in first_job
    assert "permissions:\n      contents: read\n      pull-requests: read" in first_job
    assert "ref: ${{ github.event.pull_request.head.sha }}" in first_job
    assert "ref: ${{ github.event.pull_request.base.sha }}" in first_job
    assert "persist-credentials: false" in first_job
    assert "VALIDATOR_SHA_OR_IDENTITY_DRIFT" in first_job
    assert "REVIEW_FALLBACK_OR_HEAD_DRIFT" in first_job
    assert "TRUSTED_BASE_REVIEW_SHA_CONFIRMED" in first_job
    assert "pytest -q tests/test_repository_governance_agent.py" in first_job
    assert "BASELINE_UNEXPECTEDLY_ACCEPTED" in first_job
    assert "TARGETED_TECHNICAL_VALIDATION_PASSED" in first_job
    assert '"ready_for_merge": False' in first_job
    assert "retention-days: 30" in first_job
    assert "sha256sum -c technical-validator.sha256" in readback
    assert "VALIDATOR_INDEPENDENT_READBACK_OK" in readback
    assert "contents: write" not in validator
    assert "issues: write" not in validator
    assert "pull-requests: write" not in validator

def test_invalid_readiness_never_admits_token():
    for source in ({"workflow_id": 1}, {"path": "wrong"}, {"event": "push"},
                   {"conclusion": "cancelled"}, {"head_repository": {"full_name": "other/fork"}},
                   {"pull_requests": []}, {"pull_requests": [{}, {}]}, {"head_sha": "b"*40}):
        result = _simulate_preflight("self", {"behind": 1, "source": source})
        assert result == {"eligible": "false", "comparisons": 0, "error": "INVALID_READINESS_SOURCE"}
    assert _simulate_preflight("self", {"behind": 1, "stale": True})["eligible"] == "false"

def test_governance_scope_single_change_and_unrelated_ci():
    text = Path(".github/workflows/pr-governed-ci-validation.yml").read_text()
    script = text.split("id: scope", 1)[1].split("script: |", 1)[1].split("      - name:", 1)[0]
    assert "needs.validate-pr-ci.outputs.governance == 'true'" in text
    harness = """
const assert = require("node:assert/strict")
const check = async (rows, count = rows.length) => {
  const context = {repo:{},payload:{pull_request:{number:1,changed_files:count}}}
  const github = {paginate:async()=>rows,rest:{pulls:{}}}
""" + script + """
}
;(async()=>{
  for(const filename of [".github/workflows/repository-governance-agent.yml","tests/test_repository_governance_agent.py",".github/workflows/pr-governed-ci-validation.yml"]) assert.equal(await check([{filename}]),true)
  assert.equal(await check([{filename:".github/workflows/ci.yml"}]),false)
  assert.equal(await check([{previous_filename:"tests/test_repository_governance_agent.py"}]),true)
  await assert.rejects(check([],1),/INCOMPLETE_PR_FILES/)
})().catch(e=>{console.error(e);process.exitCode=1})
"""
    subprocess.run(["node","-e",harness],check=True)

def test_stale_only_exact_attempt_and_rejection():
    source = {"conclusion":"failure","id":44,"run_attempt":1,
              "pull_requests":[{"number":123,"head":{"sha":"a"*40},"base":{"sha":"b"*40}}]}
    args = {"source":source,"behind":1}
    assert _simulate_preflight("self",args)["eligible"] == "true"
    for bad in ({"behind":0},{"proof":"skipped"},{"proof":"failure"},{"extra":True},
                {"source":dict(source,run_attempt=2)},{"unavailable":True},
                {"control":"scripts/pre_pr_readiness.py"},{"stale":True}):
        assert _simulate_preflight("self",{**args,**bad})["eligible"] == "false"

def test_stale_proof_requires_exclusive_blocker(tmp_path):
    import sys
    import textwrap
    source = Path(".github/workflows/pre-pr-readiness.yml").read_text()
    code = source.split("name: SOURCE_STALE_ONLY_V1",1)[1].split("<<'PY'\n",1)[1].split("\n          PY",1)[0]
    folder = tmp_path / "artifacts/pre-pr-readiness"
    folder.mkdir(parents=True)
    p = dict(status="blocked", base_ref="main", base_sha="b"*40, head_sha="a"*40,
             changed_files=["a"], behind_by=1, correlation_id="test",
             blockers=["branch está 1 commit(s) atrás de main; atualizar antes da PR"],
             checks=[{"status":"passed"}], preventive_invariants=[
                 {"name":name, "status":"passed"} for name in ("sdd:contract","security:changed-diff",
                 "workflow:surface-budget","workflow:action-immutability","workflow:regression-contracts")])
    for bad in ({},{"blockers":p["blockers"]+["security"]},{"behind_by":0},{"checks":[]},
                {"checks":[{"status":"failed"}]},{"head_sha":"x"},{"base_sha":"x"},
                {"correlation_id":"old"},{"preventive_invariants":[]}):
        (folder / "pre-pr-readiness.json").write_text(json.dumps({**p,**bad}))
        result = subprocess.run([sys.executable,"-I","-c",textwrap.dedent(code)],cwd=tmp_path,
            capture_output=True,env=dict(os.environ,EXPECTED_BASE=p["base_sha"],EVALUATED_SHA=p["head_sha"],CORRELATION_ID="test"))
        assert (result.returncode == 0) == (not bad), result.stderr
