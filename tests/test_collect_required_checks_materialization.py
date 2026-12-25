import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.collect_required_checks_materialization import (
    CollectionError, collect, collect_protection, paginate, sample_checks, NoRedirect,
)
from scripts.evaluate_required_checks_materialization import evaluate_materialization, main

FIXTURE = Path(__file__).parent / "fixtures" / "required_checks_replay"
BASE_SHA = "247a0496e8a062a2f9d880762f9d5b3dedd862a7"
REPO = "ericson-j-santos/reqsys-v2-enterprise-real"
REF = "refs/heads/main"


def load(path):
    return json.loads(path.read_text())


class Replay:
    """Real check-run snapshots, synthetic transport/protection response, no network."""
    def __init__(self, legacy_error=True):
        rs = load(FIXTURE / "ruleset.json")
        assert rs["enforcement"] == "active"
        self.rules = [{**r, "ruleset_id":rs["id"]} for r in rs["rules"]]
        self.samples = [load(p) for p in sorted(FIXTURE.glob("pr*.json"))]
        self.calls = []
        self.legacy_error = legacy_error
        self.head = BASE_SHA
        self.statuses = {}
        self.override = {}
        self.head_count = 0

    def __call__(self, path, **query):
        self.calls.append((path, query))
        key = (path, query.get("page", 1))
        if key in self.override:
            value = self.override[key]
            if isinstance(value, Exception):
                raise value
            return copy.deepcopy(value)
        if path == "/git/ref/heads/main":
            self.head_count += 1
            return {"ref": REF, "object": {"sha": self.head}}
        if path == "/rules/branches/main":
            return self.rules if query["page"] == 1 else []
        if path == "/branches/main/protection/required_status_checks":
            if self.legacy_error:
                raise CollectionError("http_403")
            return {"contexts": [], "checks": []}
        if path == "/pulls":
            return [{"number": s["pr_number"], "merged_at": "historical",
                     "base": {"ref":"main"}, "head": {"sha": s["sha"]}} for s in self.samples]
        for s in self.samples:
            if path == f'/commits/{s["sha"]}/check-runs':
                return copy.deepcopy(s["pages"][query["page"]-1])
            if path == f'/commits/{s["sha"]}/statuses':
                return self.statuses.get(s["sha"], []) if query["page"] == 1 else []
        raise AssertionError(path)


def report(replay):
    protection, samples = collect(replay, BASE_SHA, REF, REPO)
    return evaluate_materialization(protection_payload=protection, samples_payload=samples)


class InventoryTests(unittest.TestCase):
    def test_real_snapshot_replay_80_of_80_and_19_recovered(self):
        api = Replay()
        r = report(api)
        self.assertEqual(r["complete_sample_count"], 10)
        self.assertEqual(len(r["required_contexts"]), 8)
        self.assertEqual(sum(x["present_count"] for x in r["materialization"]), 80)
        self.assertEqual(sum(x["success_count"] for x in r["materialization"]), 80)
        first_page = sum(len(set(r["required_contexts"]) & {c["name"] for c in s["pages"][0]["check_runs"]}) for s in api.samples)
        self.assertEqual(first_page, 61)
        self.assertEqual(80-first_page, 19)
        self.assertEqual(sum(s["check_pages"] == 2 for s in r["samples"]), 5)
        self.assertEqual(r["scoped_decision"], "required_checks_materialized")
        self.assertTrue(r["inconclusive"])
        self.assertEqual(r["decision"], "partial_protection_visibility")
        self.assertFalse(r["automatic_branch_protection_change_allowed"])

    def test_both_protection_sources_readable(self):
        r = report(Replay(legacy_error=False))
        self.assertFalse(r["inconclusive"])
        self.assertEqual(r["decision"], "required_checks_materialized")

    def test_403_is_not_zero_rules(self):
        r = report(Replay())
        self.assertEqual(r["protection_sources"]["legacy_protection"]["state"], "unknown")
        self.assertEqual(r["protection_sources"]["legacy_protection"]["reason"], "http_403")
        self.assertEqual(len(r["required_contexts"]), 8)

    def test_effective_404_keeps_unknown(self):
        api=Replay()
        api.override[("/rules/branches/main",1)]=CollectionError("http_404")
        r=report(api)
        self.assertTrue(r["inconclusive"])
        self.assertEqual(r["protection_coverage"],"unknown")

    def test_legacy_404_keeps_partial(self):
        api=Replay()
        api.override[("/branches/main/protection/required_status_checks",1)]=CollectionError("http_404")
        self.assertTrue(report(api)["inconclusive"])

    def test_second_page_interrupted(self):
        api=Replay()
        s=next(x for x in api.samples if len(x["pages"]) == 2)
        api.override[(f'/commits/{s["sha"]}/check-runs',2)]=CollectionError("http_503")
        r=report(api)
        self.assertEqual(r["complete_sample_count"],9)
        self.assertTrue(r["inconclusive"])
        self.assertTrue(any(x["collection_state"]=="incomplete" and x["missing_required_contexts"] is None for x in r["samples"]))

    def test_unexpected_total_change(self):
        api=Replay()
        s=next(x for x in api.samples if len(x["pages"])==2)
        s["pages"][1]["total_count"] += 1
        with self.assertRaisesRegex(CollectionError,"total_count_changed"):
            sample_checks(api,s["pr_number"],s["sha"],[])

    def test_duplicate_record_across_pages(self):
        api=Replay()
        s=next(x for x in api.samples if len(x["pages"])==2)
        s["pages"][1]["check_runs"][0]=s["pages"][0]["check_runs"][0]
        with self.assertRaisesRegex(CollectionError,"duplicate_record"):
            sample_checks(api,s["pr_number"],s["sha"],[])

    def test_early_empty_page(self):
        api=Replay()
        s=next(x for x in api.samples if len(x["pages"])==2)
        s["pages"][1]["check_runs"]=[]
        with self.assertRaisesRegex(CollectionError,"pagination_incomplete"):
            sample_checks(api,s["pr_number"],s["sha"],[])

    def test_head_divergence(self):
        api=Replay()
        s=api.samples[0]
        s["pages"][0]["check_runs"][0]["head_sha"]="a"*40
        with self.assertRaisesRegex(CollectionError,"check_head_mismatch"):
            sample_checks(api,s["pr_number"],s["sha"],[])

    def test_main_mismatch(self):
        api=Replay()
        api.head="1"*40
        r=report(api)
        self.assertTrue(r["inconclusive"])
        self.assertIn("main_head_mismatch",r["collection_errors"])

    def test_main_changes_during_collection(self):
        api=Replay(legacy_error=False)
        class Changing:
            def __call__(self,path,**q):
                if path == "/git/ref/heads/main" and api.head_count:
                    api.head="2"*40
                return api(path,**q)
        r=report(Changing())
        self.assertTrue(r["inconclusive"])
        self.assertIn("main_changed_during_collection",r["collection_errors"])

    def test_rules_drift(self):
        api=Replay(legacy_error=False)
        class Changing:
            def __call__(self,path,**q):
                if path=="/rules/branches/main" and sum(p==path for p,_ in api.calls):
                    api.rules=[]
                return api(path,**q)
        self.assertIn("protection_changed_during_collection",report(Changing())["collection_errors"])

    def test_no_rules_not_approved(self):
        api=Replay(legacy_error=False)
        api.rules=[]
        r=report(api)
        self.assertTrue(r["inconclusive"])

    def test_pinned_app_wrong_identity_and_status_not_sufficient(self):
        api=Replay()
        s=api.samples[0]
        name=s["pages"][0]["check_runs"][0]["name"]
        api.statuses[s["sha"]]=[{"id":99999999,"context":name,"state":"success"}]
        sample=sample_checks(api,s["pr_number"],s["sha"],[{"context":name,"app_id":999999999,"source":"ruleset:1"}])
        self.assertIn(name,sample["contexts"])
        self.assertNotIn(name,sample["verified_contexts"])

    def test_non_success_and_missing_separate(self):
        api=Replay(legacy_error=False)
        policy=next(r for r in api.rules if r["type"]=="required_status_checks")
        ctx=policy["parameters"]["required_status_checks"][0]["context"]
        for s in api.samples:
            for page in s["pages"]:
                for c in page["check_runs"]:
                    if c["name"]==ctx:
                        c["conclusion"]="skipped"
        r=report(api)
        self.assertEqual(r["scoped_decision"],"required_checks_not_successful")
        self.assertEqual(next(c for c in r["materialization"] if c["context"]==ctx)["success_count"],0)

    def test_missing_context(self):
        api=Replay(legacy_error=False)
        policy=next(r for r in api.rules if r["type"]=="required_status_checks")
        policy["parameters"]["required_status_checks"].append({"context":"absent_test"})
        self.assertEqual(report(api)["decision"],"required_checks_missing_on_samples")

    def test_multi_page_rules_and_statuses(self):
        pages=[[{"id":i} for i in range(1,101)],[{"id":101}]]
        records,n=paginate(lambda path,**q: pages[q["page"]-1],"/statuses")
        self.assertEqual((len(records),n),(101,2))

    def test_partial_report_strict_exit(self):
        p,s=collect(Replay(),BASE_SHA,REF,REPO)
        with tempfile.TemporaryDirectory() as d:
            d=Path(d)
            for name,data in (("p",p),("s",s)):
                (d/name).write_text(json.dumps(data))
            import sys
            args=["cli","--protection",str(d/"p"),"--samples",str(d/"s"),"--output",str(d/"output"),"--strict"]
            with patch.object(sys,"argv",args), patch("builtins.print"):
                self.assertEqual(main(),1)
            self.assertEqual(load(d/"output")["scoped_decision"],"required_checks_materialized")

    def test_replay_no_effect_and_no_redirect(self):
        a,b=report(Replay()),report(Replay())
        for r in (a,b):
            del r["observed_at"]
        self.assertEqual(a,b)
        self.assertIsNone(NoRedirect().redirect_request(None,None,302,"",{}, "https://example.org"))


class LegacyRegression(unittest.TestCase):
    def test_original_contract(self):
        p={"contexts":["CI","Evidence"],"checks":[{"context":"Security","app_id":1}]}
        def ev(protection, samples):
            return evaluate_materialization(protection_payload=protection,samples_payload={"samples":samples})
        all_sample={"sha":"a","contexts":["CI","Evidence","Security"],"pr_number":1}
        self.assertEqual(ev(p,[all_sample])["decision"],"required_checks_materialized")
        self.assertEqual(ev(p,[{**all_sample,"contexts":["CI","Security"]}])["decision"],"required_checks_missing_on_samples")
        self.assertTrue(ev({"unavailable":True,"reason":"403"},[])["inconclusive"])
        self.assertTrue(ev({"contexts":[],"checks":[]},[all_sample])["inconclusive"])
        self.assertEqual(ev(p,[])["decision"],"no_pr_samples_available")
        self.assertEqual(ev({"contexts":["CI","CI"],"checks":[{"context":"Security"},{"context":"Evidence"}]},[all_sample])["required_contexts"],["CI","Evidence","Security"])
        with self.assertRaises(ValueError):
            ev(p,"x")


if __name__=="__main__":
    unittest.main()
