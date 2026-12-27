#!/usr/bin/env python3
"""Evaluate whether configured required checks materialize on sampled PR head SHAs."""
from __future__ import annotations
import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

def load_object(path: Path)->dict[str,Any]:
    payload=json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(payload,dict):
        raise ValueError(f'{path} must contain a JSON object')
    return payload

def required_contexts(protection:dict[str,Any])->list[str]:
    if protection.get('unavailable'):
        return []
    contexts=set()
    raw=protection.get('contexts') or []
    if isinstance(raw,list):
        contexts.update(str(i).strip() for i in raw if str(i).strip())
    checks=protection.get('checks') or []
    if isinstance(checks,list):
        for item in checks:
            if isinstance(item,dict) and str(item.get('context') or '').strip():
                contexts.add(str(item['context']).strip())
    return sorted(contexts)

def _evaluate_legacy_materialization(*,protection_payload:dict[str,Any],samples_payload:dict[str,Any],observed_at:datetime|None=None)->dict[str,Any]:
    required=required_contexts(protection_payload)
    samples=samples_payload.get('samples') or []
    if not isinstance(samples,list):
        raise ValueError('samples must be a list')
    if protection_payload.get('unavailable'):
        decision='branch_protection_unavailable'
        inconclusive=True
    elif not required:
        decision='no_required_checks_configured'
        inconclusive=True
    elif not samples:
        decision='no_pr_samples_available'
        inconclusive=True
    else:
        decision='required_checks_materialized'
        inconclusive=False
    normalized=[]
    missing_by={c:[] for c in required}
    for sample in samples:
        if not isinstance(sample,dict):
            continue
        sha=str(sample.get('sha') or '').strip()
        pr=int(sample.get('pr_number') or 0)
        raw=sample.get('contexts') or []
        contexts=sorted({str(i).strip() for i in raw if str(i).strip()}) if isinstance(raw,list) else []
        missing=[c for c in required if c not in contexts]
        for c in missing:
            missing_by[c].append(sha or f'pr:{pr}')
        normalized.append({'pr_number':pr,'sha':sha,'contexts':contexts,'missing_required_contexts':missing})
    count=len(normalized)
    materialization=[]
    for c in required:
        missing=missing_by[c]
        present=count-len(missing)
        materialization.append({'context':c,'sample_count':count,'present_count':present,'missing_count':len(missing),'materialization_rate':round(present/count,4) if count else 0.0,'missing_on':missing})
    if not inconclusive and any(i['missing_count'] for i in materialization):
        decision='required_checks_missing_on_samples'
    ts=observed_at or datetime.now(UTC)
    return {'schema_version':'1.0.0','contract':'reqsys-required-checks-materialization','observed_at':ts.astimezone(UTC).isoformat(),'decision':decision,'inconclusive':inconclusive,'required_contexts':required,'sample_count':count,'materialization':materialization,'samples':normalized,'automatic_branch_protection_change_allowed':False,'automatic_context_removal_allowed':False,'production_touched':False}

def evaluate_materialization(*, protection_payload:dict[str,Any], samples_payload:dict[str,Any], observed_at:datetime|None=None)->dict[str,Any]:
    """Keep the original report contract; v2 collection must prove visibility and success."""
    if protection_payload.get("collection_schema") != 2 and samples_payload.get("collection_schema") != 2:
        return _evaluate_legacy_materialization(protection_payload=protection_payload, samples_payload=samples_payload, observed_at=observed_at)
    if protection_payload.get("collection_schema") != 2 or samples_payload.get("collection_schema") != 2:
        raise ValueError("mixed collection schemas")
    required = required_contexts(protection_payload)
    samples = samples_payload.get("samples")
    if not isinstance(samples, list):
        raise ValueError("samples must be a list")
    errors = list(protection_payload.get("collection_errors", [])) + list(samples_payload.get("collection_errors", []))
    main_sha = samples_payload.get("main_sha")
    if not isinstance(main_sha, str) or len(main_sha) != 40 or any(c not in "0123456789abcdef" for c in main_sha) or samples_payload.get("ref") != "refs/heads/main" or not isinstance(samples_payload.get("repository"), str) or not samples_payload["repository"]:
        errors.append("invalid_collection_source")
    sources = protection_payload.get("sources", {})
    coverage = protection_payload.get("coverage", "unknown")
    complete_protection = (
        coverage == "complete" and isinstance(sources, dict) and
        all(isinstance(sources.get(k), dict) and sources[k].get("state") == "verified"
            for k in ("effective_rules", "legacy_protection"))
    )
    if coverage == "complete" and not complete_protection:
        errors.append("unproven_protection_coverage")
    normalized, seen = [], set()
    for sample in samples:
        if not isinstance(sample, dict):
            errors.append("invalid_sample")
            continue
        pr, sha = sample.get("pr_number"), sample.get("sha")
        if type(pr) is not int or pr <= 0 or not isinstance(sha, str) or len(sha) != 40 or any(c not in "0123456789abcdef" for c in sha) or pr in seen:
            errors.append("invalid_or_duplicate_sample")
            continue
        seen.add(pr)
        row = dict(sample)
        complete = sample.get("collection_state") == "complete"
        verified, successful, contexts = (sample.get(k) for k in ("verified_contexts", "successful_contexts", "contexts"))
        if not all(isinstance(v, list) and all(isinstance(c, str) for c in v) for v in (verified, successful, contexts)):
            complete = False
        if complete and (any(type(sample.get(k)) is not int or sample[k] < 1 for k in ("check_pages","status_pages")) or any(type(sample.get(k)) is not int or sample[k] < 0 for k in ("check_count","status_count"))):
            complete = False
        if complete and (not set(successful) <= set(verified) or not set(verified) <= set(contexts) or not set(verified) <= set(required)):
            complete = False
        if not complete:
            errors.append("incomplete_sample:" + str(pr))
            row.update(collection_state="incomplete", missing_required_contexts=None,
                       unsuccessful_required_contexts=None, verified_contexts=[], successful_contexts=[])
        else:
            row.update(missing_required_contexts=sorted(set(required)-set(verified)),
                       unsuccessful_required_contexts=sorted(set(required)-set(successful)))
        normalized.append(row)
    usable = [s for s in normalized if s["collection_state"] == "complete"]
    records = []
    for context in required:
        present = [s for s in usable if context in s["verified_contexts"]]
        success = [s for s in usable if context in s["successful_contexts"]]
        missing = [s["sha"] for s in usable if context not in s["verified_contexts"]]
        records.append({"context": context, "sample_count": len(usable),
                        "present_count": len(present), "missing_count": len(missing),
                        "success_count": len(success), "unknown_count": len(normalized)-len(usable),
                        "materialization_rate": round(len(present)/len(usable),4) if usable else None,
                        "missing_on": missing})
    if not required:
        scoped = "no_verified_required_checks"
    elif not usable:
        scoped = "no_complete_pr_samples"
    elif any(r["missing_count"] for r in records):
        scoped = "required_checks_missing_on_samples"
    elif any(r["success_count"] != len(usable) for r in records):
        scoped = "required_checks_not_successful"
    else:
        scoped = "required_checks_materialized"
    # Never certify a full inventory when any protection or sample could not be read.
    if errors or not complete_protection or not required or not usable:
        decision = ("partial_protection_visibility" if not complete_protection and required
                    else "collection_incomplete" if errors
                    else "branch_protection_unavailable" if not complete_protection
                    else "no_required_checks_configured" if not required
                    else "no_pr_samples_available")
        inconclusive = True
    else:
        decision, inconclusive = scoped, False
    ts=observed_at or datetime.now(UTC)
    return {"schema_version":"1.0.0","contract":"reqsys-required-checks-materialization",
            "collection_schema":2,"observed_at":ts.astimezone(UTC).isoformat(),"decision":decision,
            "scoped_decision":scoped,"inconclusive":inconclusive,"required_contexts":required,
            "sample_count":len(normalized),"complete_sample_count":len(usable),
            "materialization":records,"samples":normalized,"protection_coverage":coverage,
            "protection_sources":sources,"policies":protection_payload.get("policies",[]),
            "collection_errors":sorted(set(errors)),"repository":samples_payload.get("repository"),
            "main_sha":samples_payload.get("main_sha"),"ref":samples_payload.get("ref"),
            "sample_policy":samples_payload.get("sample_policy"),
            "automatic_branch_protection_change_allowed":False,"automatic_context_removal_allowed":False,
            "production_touched":False}

def main()->int:
    p=argparse.ArgumentParser()
    p.add_argument('--protection',type=Path,required=True)
    p.add_argument('--samples',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--strict',action='store_true')
    a=p.parse_args()
    report=evaluate_materialization(protection_payload=load_object(a.protection),samples_payload=load_object(a.samples))
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))
    blocking=report['inconclusive'] or report['decision']!='required_checks_materialized'
    return 1 if a.strict and blocking else 0
if __name__=='__main__':
    raise SystemExit(main())
