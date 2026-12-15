import json
import pytest
from openpyxl import Workbook
from src.pathlattice_registry import load_registry
from src.pathlattice_local import execute, validate_config
from src.pathlattice_public import public_adapter
from src.pathlattice_issuer import parse_feed

def workbook(path):
    b=Workbook()
    b.active.title="Read Me"
    b.create_sheet("20 Daily Signals")
    s=b.create_sheet("100 Global Sources")
    s.append(["Source ID","Source"])
    for i in range(1,101): s.append([f"S{i:03}","fixture"])
    s=b.create_sheet("Relationships")
    s.append(["From signal","To signal"])
    for i in range(35): s.append(["P01","P02"])
    s=b.create_sheet("50 Parameter Library")
    s.append(["Parameter","Name"])
    for i in range(50): s.append([f"X{i}","fixture"])
    b.create_sheet("Daily Runbook")
    s=b.create_sheet("Canonical Signal Registry")
    s.append(["Schema Version","Signal ID","Weight %","Canonical Name"])
    for i in range(1,21): s.append(["1.0.0-architecture",f"P{i:02}",5,f"Signal {i}"])
    s=b.create_sheet("Legacy Signal Mapping")
    s.append(["Legacy version","Old ID","Canonical targets"])
    for i in range(1,21): s.append(["legacy",f"P{i:02}","P01"])
    b.save(path)
    b.close()

def test_full_registry_controller_and_adapters(tmp_path,monkeypatch):
    monkeypatch.setattr("src.pathlattice_issuer.time.sleep",lambda _:None)
    x=tmp_path/"registry.xlsx"; workbook(x)
    reg=load_registry(x)
    assert len(reg["sources"])==100 and len(reg["signals"])==20 and reg["canonical_edges"] is None
    def approved(**kw): return dict(permission_confirmed=True,permission_basis="synthetic test",**kw)
    config={"sources":{
        "S001":[approved(board="fixture")],
        "S063":[approved(series="JTS000000000000000JOL",signal="P06",definition="fixture openings",unit="thousands")],
        "S067":[approved(country="IND",indicator="SL.UEM.TOTL.ZS",signal="P06",unit="percent")],
        "S091":[approved(cik="1234")],
        "S096":[approved(path="/skilled-worker-visa")]},
        "issuer_feeds":{"EXT-ISSUER-fixture":approved(host="fixture.example",url="https://fixture.example/rss",issuer="fixture")}}
    def fetch(url):
        if "greenhouse" in url: return {"jobs":[{"id":1,"title":"Engineer","absolute_url":"https://fixture.example/1"}],"meta":{"total":1}}
        if "bls.gov" in url: return {"status":"REQUEST_SUCCEEDED","Results":{"series":[{"seriesID":"JTS000000000000000JOL","data":[{"year":"2025","period":"M01","value":"100"}]}]}}
        if "worldbank" in url: return [{"pages":1},[{"indicator":{"id":"SL.UEM.TOTL.ZS","value":"unemployment"},"country":{"value":"India"},"date":"2025","value":4.5}]]
        if "sec.gov" in url: return {"cik":1234,"name":"Fixture issuer","filings":{"recent":{"form":["D","8-K"],"accessionNumber":["0000001234-25-000001","0000001234-25-000002"],"filingDate":["2025-01-02","2025-01-03"]}}}
        if "gov.uk" in url: return {"base_path":"/skilled-worker-visa","title":"Fixture guidance","public_updated_at":"2025-01-01T00:00:00Z","details":{"body":"fixture"}}
        raise AssertionError(url)
    def feed(url):
        if url.endswith("robots.txt"): return b"User-agent: *\nDisallow: /private"
        return b"<rss><channel><item><title>Fixture funding announcement</title><link>https://fixture.example/release</link><pubDate>Wed, 01 Jan 2025 00:00:00 GMT</pubDate></item></channel></rss>"
    state=tmp_path/"state.sqlite"
    r=execute(reg,config,state,"first",max_sources=1,json_fetch=fetch,feed_fetch=feed)
    assert r["report"]["accessible"]==1 and r["report"]["unconfigured"]==95 and r["report"]["pending"]==5
    r=execute(reg,config,state,"first",json_fetch=fetch,feed_fetch=feed)
    assert r["registered_accessible"]==5 and r["extension_sources"]==1
    assert r["report"]["observations"]==7 and r["report"]["signals_observed"]==5
    assert r["report"]["new_observation_ids"]==7 and not r["report"]["coverage_complete"]
    r2=execute(reg,config,state,"next",json_fetch=fetch,feed_fetch=feed)
    assert r2["report"]["observations"]==7 and r2["report"]["new_observation_ids"]==0
    assert all("observed_at" in row and "source_id" in row for row in r2["observations"])
    with pytest.raises(ValueError): execute(reg,{"sources":{}},state,"first",json_fetch=fetch)
def test_invalid_permission_and_unknown_sources():
    with pytest.raises(ValueError): validate_config({"sources":{"S099":[{}]}},["S099"])
    with pytest.raises(PermissionError): public_adapter("S091",[{"cik":"1234","permission_confirmed":False}],fetch=lambda _:pytest.fail("called"))
def test_invalid_stats_and_xml():
    with pytest.raises(ValueError): public_adapter("S067",[{"country":"IND","indicator":"SL.UEM.TOTL.ZS","signal":"P06","unit":"percent","permission_confirmed":True}],fetch=lambda _:[{"pages":2},[]])
    with pytest.raises(ValueError): parse_feed(b"<!DOCTYPE rss><rss/>",{})

def test_cli_empty_config_and_resume(tmp_path,capsys):
    from src.pathlattice_local import main
    import subprocess
    x=tmp_path/"registry.xlsx"; workbook(x)
    reg=load_registry(x)
    graph={"schema_name":"PathLattice_Canonical_Public_Signals","schema_version":"1.1.0",
        "signals":[{"signal_id":s["Signal ID"],"name":s["Canonical Name"],"weight_pct":s["Weight %"]} for s in reg["signals"]],
        "source_registry":[{"source_id":s["Source ID"],"name":s["Source"]} for s in reg["sources"]],
        "directed_signal_edges":[{"from":f"P{i:02}","to":f"P{j:02}","type":"fixture"} for i in (1,2) for j in range(3,21)]}
    g=tmp_path/"graph.json";g.write_text(json.dumps(graph))
    cfg=tmp_path/"sources.json";cfg.write_text('{"sources":{}}')
    data=tmp_path/"data"
    args=["--registry",str(x),"--graph",str(g),"--config",str(cfg),"--data-dir",str(data),"--run-id","smoke"]
    assert main(args)==2
    p=data/"checkpoint-smoke.json"
    checkpoint=json.loads(p.read_text())
    assert checkpoint["report"]["unconfigured"]==100 and checkpoint["report"]["attempted"]==0
    assert checkpoint["canonical_graph_loaded"] is True and checkpoint["observations"]==[]
    assert main(args)==2
    assert json.loads(p.read_text())["report"]==checkpoint["report"]
    subprocess.run(["bash","-n","scripts/Start_PathLattice.command"],check=True)
