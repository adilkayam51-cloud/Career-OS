import json
import sqlite3
from datetime import datetime,timezone,timedelta
from openpyxl import Workbook
from src.genlead import Contact
from src.public_intelligence_gateway import publish,consume,prioritize
from src.careeros_suppression import load_suppression
from src.careeros_local import run_research,stage_private
import pytest

def public_fixture():
    now=datetime.now(timezone.utc)
    observed=(now-timedelta(hours=1)).isoformat()
    row={"observation_id":"obs1","source_id":"S001","identity":"fixture-vacancy","signal":"P01",
         "url":"https://fixture.example/jobs/1","observed_at":observed,"event_time":observed,
         "permission":"public_use_confirmed","private_test_marker":"MUST_NOT_EXPORT"}
    checkpoint={"schema":"1.0.0-architecture","canonical_graph_loaded":True,"observations":[row]}
    review={"observation_id":"obs1","source_url":row["url"],"reviewed_at":now.isoformat(),
        "expires_at":(now+timedelta(hours=12)).isoformat(),"employer_domain":"fixture.example",
        "action":"research","public_evidence_reviewed":True,"reuse_permission_reviewed":True}
    return checkpoint,review,now
def entry(d,lane="geo"):
    return {"url":"https://"+d+"/careers","employer":d,"lane":lane,"role":"BDM","access_permitted":True,"permission_basis":"fixture"}
def ledger(path):
    b=Workbook();b.active.title="Suppression"
    b.active.append(["Kind","Employer or alias","Email","Domain","State"])
    b.active.append(["PREMIUM","Reserved","careers@held.example","held.example","PROTECTED"])
    s=b.create_sheet("Sent Evidence");s.append(["Recipient","Domain","Gmail ID","Delivery state"])
    s.append(["jobs@sent.example","sent.example","fixture","FAILURE"])
    s=b.create_sheet("Active Conversations");s.append(["Employer","Contact","State"])
    s.append(["Warm","hr@warm.example","RESPONSE RECEIVED"])
    s=b.create_sheet("Opportunity Pipeline");s.append(["Employer","Contact","State"])
    s.append(["Excluded","jobs@excluded.example","EXCLUDED"])
    b.save(path);b.close()

def test_public_boundary_and_expiry():
    cp,review,now=public_fixture()
    envelope=publish(cp,[review],now)
    assert "MUST_NOT_EXPORT" not in json.dumps(envelope)
    assert len(consume(envelope,now))==1
    assert consume(envelope,now+timedelta(days=2))==[]
    envelope["signals"][0]["action"]="deprioritize"
    with pytest.raises(ValueError):consume(envelope,now)
    assert publish(cp,[dict(review,reuse_permission_reviewed=False)],now)["signals"]==[]
def test_priority_preserves_lanes_and_independent_sources():
    cp,review,now=public_fixture();h=consume(publish(cp,[review],now),now)
    es=[entry("other.example"),entry("fixture.example"),entry("remote.example","remote"),entry("last.example")]
    result=prioritize(es,h)
    assert result[0]["employer"]=="fixture.example" and result[1]["lane"]=="remote"
    assert {e["url"] for e in result}=={e["url"] for e in es}
def test_end_to_end_private_review(tmp_path):
    cp,review,now=public_fixture();h=consume(publish(cp,[review],now),now)
    p=tmp_path/"ledger.xlsx";ledger(p);snap=load_suppression(p)
    assert {"held.example","sent.example","warm.example","excluded.example"}<=set(snap["employers"])
    assert snap["clearance"].startswith("unknown")
    es=[entry("held.example"),entry("blocked.example"),entry("fixture.example"),entry("remote.example","remote")]
    seen=[]
    def search(e):
        seen.append(e["employer"])
        if e["employer"]=="blocked.example":raise PermissionError()
        email="careers@"+e["employer"]
        return [Contact(email,e["employer"],e["lane"],e["url"],"BDM",now.date().isoformat(),email)]
    db=tmp_path/"gl.sqlite";inbox=tmp_path/"private.sqlite"
    r=run_research(db,"r1",es,snap,h,search=search)
    assert r["discovered"]==2 and r["pending"]==2 and r["verified_geo"]==r["verified_remote"]==0
    assert r["source_statuses"]=={"blocked":1,"held":1,"ok":2}
    assert seen[0]=="fixture.example" and "held.example" not in seen
    result=stage_private(db,"r1",inbox)
    assert result["review_candidates"]==2 and result["ready_email"]==result["ready_ats"]==result["applications"]==0
    assert stage_private(db,"r1",inbox)==result
    before=list(seen);run_research(db,"r1",es,snap,search=search);assert seen==before
    with sqlite3.connect(inbox) as c:
        assert c.execute("select count(*) from review_inbox").fetchone()[0]==2
        assert c.execute("select distinct stage from review_inbox").fetchall()==[("REVIEW_REQUIRED",)]
    with pytest.raises(ValueError):run_research(db,"r1",es[:-1],snap,search=search)
def test_no_private_source_injection(tmp_path):
    e=entry("fixture.example");e["url"]="https://other.example/careers"
    with pytest.raises(ValueError):run_research(tmp_path/"x","r",[e],{},search=lambda _:pytest.fail("network"))
def test_expired_and_mismatched_review():
    cp,r,now=public_fixture()
    with pytest.raises(ValueError):publish(cp,[dict(r,source_url="https://unrelated.example")],now)
    assert publish(cp,[dict(r,expires_at=(now-timedelta(seconds=1)).isoformat())],now)["signals"]==[]
