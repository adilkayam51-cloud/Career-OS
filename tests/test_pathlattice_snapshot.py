import copy
from datetime import datetime,timezone
from src.pathlattice_controller import Controller,digest
from src.pathlattice_snapshot import export_snapshot,import_snapshot,SCOPE
from src.public_intelligence_gateway import publish
import pytest

def registry():
    return dict(sources=[{"Source ID":f"S{i:03}"} for i in range(1,101)],
        signals=[{"Signal ID":f"P{i:02}"} for i in range(1,21)],parameters=[{}]*50,
        schema="1.0.0-architecture",workbook_sha256="fixture",graph_sha256="fixture",
        canonical_edges=[{"from":"P06","to":"P18","type":"fixture"}])
def bundle(tmp_path):
    c=Controller(str(tmp_path/"source.sqlite"),"test",SCOPE,["P06","P18"])
    def get(sid):
        s,i,u=SCOPE[sid]
        return [dict(signal=s,identity=i,url=u,event_time="2025-01-01T00:00:00Z",value={"fixture":1},
            unit="fixture",period="2025",evidence="synthetic fixture",permission="public_use_confirmed")]
    c.run(get)
    b=export_snapshot(c,"fixture");c.close();return b
def test_import_is_idempotent_and_review_only(tmp_path):
    b=bundle(tmp_path);state=tmp_path/"dest.sqlite"
    a=import_snapshot(b,registry(),state);r=import_snapshot(b,registry(),state)
    assert r["report"]["observations"]==3 and r["report"]["registered"]==100
    assert r["report"]["unconfigured"]==97 and r["local_network_attempts"]==0
    assert a["report"]==r["report"] and r["database_integrity"]=="ok"
    assert {x["observed_at"] for x in r["observations"]}=={x["observed_at"] for x in b["observations"]}
    assert publish(r,[])["signals"]==[]
def test_reject_tamper_before_write(tmp_path):
    b=bundle(tmp_path);p=tmp_path/"dest.sqlite"
    b["observations"][0]["row"]["url"]="https://other.example"
    with pytest.raises(ValueError):import_snapshot(b,registry(),p)
    assert not p.exists()
    b["content_sha256"]=digest({k:v for k,v in b.items() if k!="content_sha256"})
    with pytest.raises(ValueError):import_snapshot(b,registry(),p)
    assert not p.exists()
