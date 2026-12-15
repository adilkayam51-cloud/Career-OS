import json
from datetime import datetime, timezone
import pytest
from src.pathlattice_graph import load_graph, relationship_context
from src.pathlattice_changes import candidate_queue
from src.pathlattice_local import execute

def registry_and_graph(tmp_path):
    reg={"sources":[{"Source ID":f"S{i:03}","Source":f"source {i}"} for i in range(1,101)],
         "signals":[{"Signal ID":f"P{i:02}","Canonical Name":f"signal {i}","Weight %":5} for i in range(1,21)],
         "parameters":[{}]*50,"schema":"1.0.0-architecture","workbook_sha256":"fixture","canonical_edges":None}
    graph={"schema_name":"PathLattice_Canonical_Public_Signals","schema_version":"1.1.0",
        "signals":[{"signal_id":s["Signal ID"],"name":s["Canonical Name"],"weight_pct":5} for s in reg["signals"]],
        "source_registry":[{"source_id":s["Source ID"],"name":s["Source"]} for s in reg["sources"]],
        "directed_signal_edges":[{"from":f"P{i:02}","to":f"P{j:02}","type":"fixture"} for i in (1,2) for j in range(3,21)]}
    p=tmp_path/"g.json";p.write_text(json.dumps(graph));return reg,p,graph

def test_graph_valid_and_mismatch(tmp_path):
    reg,p,g=registry_and_graph(tmp_path)
    reg.update(load_graph(p,reg))
    assert len(reg["canonical_edges"])==36
    assert len(relationship_context(reg,[{"signal":"P01"},{"signal":"P03"}])["edges_with_both_signals_observed"])==1
    g["directed_signal_edges"][0]["to"]="P99";p.write_text(json.dumps(g))
    with pytest.raises(ValueError): load_graph(p,reg)

def test_snapshot_delta_and_candidate_expiry(tmp_path):
    reg,p,_=registry_and_graph(tmp_path);reg.update(load_graph(p,reg))
    config={"sources":{"S001":[{"board":"fixture","permission_confirmed":True,"permission_basis":"fixture"}]}}
    def fetch(jobs):
        return lambda _:{"jobs":[{"id":n,"title":title,"absolute_url":f"https://fixture.example/{n}"} for n,title in jobs],"meta":{"total":len(jobs)}}
    db=tmp_path/"state.sqlite"
    r=execute(reg,config,db,"r1",json_fetch=fetch([(1,"Engineer"),(2,"Analyst")]))
    assert r["comparable_snapshot_deltas"][0]["status"]=="baseline_only"
    r=execute(reg,config,db,"r2",json_fetch=fetch([(1,"Senior Engineer"),(3,"Designer")]))
    d=r["comparable_snapshot_deltas"][0]
    assert (d["added_keys"],d["changed_keys"],d["absent_keys"])==(1,1,1)
    assert d["new_listed_identities"]==1 and d["absent_listed_identities"]==1
    assert len(r["public_research_candidates"])==2
    assert all(q["publication_status"].startswith("pending") for q in r["public_research_candidates"])
    assert not candidate_queue(r["observations"],now=datetime(2099,1,1,tzinfo=timezone.utc))
