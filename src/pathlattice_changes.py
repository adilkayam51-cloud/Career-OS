"""Comparable-snapshot differences and public research candidates, not hiring assertions."""
import json
from datetime import datetime, timezone, timedelta
from .pathlattice_controller import digest

def delta(c,observations):
    registry,started=c.db.execute("SELECT registry,started FROM pl_runs WHERE id=?",(c.run_id,)).fetchone()
    result=[]
    for source, in c.db.execute("SELECT source FROM pl_tasks WHERE run=? AND status='ok'",(c.run_id,)):
        prior=c.db.execute("""SELECT r.id FROM pl_runs r JOIN pl_tasks t ON r.id=t.run
            WHERE r.registry=? AND r.started<? AND t.source=? AND t.status='ok'
            ORDER BY r.started DESC LIMIT 1""",(registry,started,source)).fetchone()
        cur={ (x["signal"],x["identity"],x["period"]):x["observation_id"] for x in observations if x["source_id"]==source }
        if not prior:
            result.append(dict(source_id=source,baseline_run=None,status="baseline_only",current=len(cur)))
            continue
        old={}
        for oid,payload in c.db.execute("""SELECT o.id,o.payload FROM pl_seen s JOIN pl_observations o ON s.observation=o.id
            WHERE s.run=? AND o.source=?""",(prior[0],source)):
            x=json.loads(payload); old[(x["signal"],x["identity"],x["period"])]=oid
        added=set(cur)-set(old); removed=set(old)-set(cur); changed={k for k in cur.keys()&old.keys() if cur[k]!=old[k]}
        result.append(dict(source_id=source,baseline_run=prior[0],status="comparable_source_snapshot",
            current=len(cur),previous=len(old),added_keys=len(added),changed_keys=len(changed),
            absent_keys=len(removed),new_listed_identities=sum(k[0]=="P01" for k in added),
            absent_listed_identities=sum(k[0]=="P01" for k in removed),
            interpretation="Added or absent in configured source snapshot only; absence is not confirmed closure and first seen is not publication time."))
    return result
def candidate_queue(observations,now=None):
    now=now or datetime.now(timezone.utc)
    out=[]
    for x in observations:
        value=x.get("value")
        if not isinstance(value,dict) or x["signal"] not in {"P01","P04","P16","P18"}: continue
        # Only current sightings or recent dated events; do not revive historic filings.
        observed=datetime.fromisoformat(x["observed_at"].replace("Z","+00:00"))
        event=datetime.fromisoformat(x["event_time"].replace("Z","+00:00"))
        unknown=value.get("event_time_kind") in {"unknown_sentinel","release_unknown"} or event.year==1970
        if x["signal"]=="P01": expires=observed+timedelta(hours=48)
        elif x["signal"]=="P04":
            if unknown: continue
            expires=event+timedelta(days=30)
        else:
            if unknown: continue
            expires=event+timedelta(days=7)
        if expires<=now: continue
        category={"P01":"listed_vacancy_snapshot","P04":"capital_offering_or_funding_candidate","P16":"corporate_filing_metadata","P18":"regulatory_guidance_version"}[x["signal"]]
        out.append(dict(signal_id=digest([x["source_id"],x["identity"],x["signal"]]),canonical_signal_ids=[x["signal"]],
            observation_id=x["observation_id"],source_id=x["source_id"],source_url=x["url"],event_time=None if unknown else x["event_time"],
            observed_at=x["observed_at"],expiry=expires.isoformat(),evidence_type=category,
            employer_or_subject=value.get("issuer") or value.get("title") or x["identity"],evidence_summary=x["evidence"],
            confidence="source_metadata_only",publication_status="pending_independent_license_and_evidence_review",
            inference="Research candidate only; no hiring, funding completion, legal eligibility, or closure established.",
            recommended_branch={"P01":"review original listing and employer", "P04":"review issuer release or offering filing", "P16":"review filing for material company change", "P18":"compare current guidance and effective rules"}[x["signal"]],
            priority="review",negative_risk_flag="unverified_inference",last_validated=x["observed_at"]))
    return out
