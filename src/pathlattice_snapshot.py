"""Bounded official public API test snapshot transport.
Local trusted artifacts only; SHA-256 is integrity checking, not origin authentication.
No credentials, private records, publication approval, or new network targets.
"""
import argparse, fcntl, json, os, re, sqlite3
from pathlib import Path
from datetime import datetime, timezone, timedelta
from .pathlattice_controller import Controller,digest
from .pathlattice_local import atomic_json,checkpoint
from .pathlattice_registry import load_registry
from .pathlattice_graph import load_graph

SCHEMA="pathlattice-official-acceptance/1"
SCOPE={
    "S065":("P06","BLS:LNS14000000","https://api.bls.gov/publicAPI/v1/timeseries/data/LNS14000000"),
    "S067":("P06","WB:IND:SL.UEM.TOTL.ZS","https://api.worldbank.org/v2/country/IND/indicator/SL.UEM.TOTL.ZS?format=json&per_page=100"),
    "S096":("P18","GOVUK:/skilled-worker-visa","https://www.gov.uk/skilled-worker-visa"),
}
ROW_KEYS={"signal","identity","url","event_time","value","unit","period","evidence","permission"}
def instant(s):
    d=datetime.fromisoformat(s.replace("Z","+00:00"))
    if not d.tzinfo: raise ValueError("timezone required")
    return d.astimezone(timezone.utc)

def export_snapshot(c,runner_id):
    health=[dict(zip(("source_id","status","attempts","reason","updated_at"),r)) for r in c.db.execute(
        "SELECT source,status,attempts,reason,updated FROM pl_tasks WHERE run=? ORDER BY source",(c.run_id,))]
    rows=[]
    for oid,source,payload,seen in c.db.execute("""SELECT o.id,o.source,o.payload,s.seen FROM pl_seen s
        JOIN pl_observations o ON s.observation=o.id WHERE s.run=? ORDER BY o.id""",(c.run_id,)):
        rows.append(dict(observation_id=oid,source_id=source,observed_at=seen,row=json.loads(payload)))
    p=dict(schema=SCHEMA,runner_id=runner_id,generated_at=datetime.now(timezone.utc).isoformat(),source_health=health,observations=rows)
    return dict(p,content_sha256=digest(p))

def validate_snapshot(bundle,c,now=None):
    now=now or datetime.now(timezone.utc)
    keys={"schema","runner_id","generated_at","source_health","observations","content_sha256"}
    if set(bundle)!=keys or bundle["schema"]!=SCHEMA: raise ValueError("unexpected snapshot schema")
    if digest({k:v for k,v in bundle.items() if k!="content_sha256"})!=bundle["content_sha256"]: raise ValueError("snapshot digest mismatch")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}",bundle["runner_id"]): raise ValueError("invalid runner identifier")
    generated=instant(bundle["generated_at"])
    if generated>now or generated<now-timedelta(days=7): raise ValueError("snapshot outside acceptance window")
    health={}
    for h in bundle["source_health"]:
        if set(h)!={"source_id","status","attempts","reason","updated_at"}: raise ValueError("invalid source health")
        sid=h["source_id"]
        if sid not in SCOPE or sid in health or h["status"] not in {"ok","failed","blocked"}: raise ValueError("invalid source health scope")
        if type(h["attempts"]) is not int or not 1<=h["attempts"]<=2 or instant(h["updated_at"])>generated: raise ValueError("invalid source attempt evidence")
        health[sid]=h
    if set(health)!=set(SCOPE): raise ValueError("incomplete test source health")
    seen=set();rows=[]
    if len(bundle["observations"])>500: raise ValueError("snapshot size limit")
    for item in bundle["observations"]:
        if set(item)!={"observation_id","source_id","observed_at","row"}: raise ValueError("invalid observation envelope")
        sid=item["source_id"];r=item["row"]
        if sid not in SCOPE or health[sid]["status"]!="ok" or set(r)!=ROW_KEYS: raise ValueError("unaccepted source")
        if (r["signal"],r["identity"],r["url"])!=SCOPE[sid]: raise ValueError("observation outside fixed public API scope")
        oid=c.validate(sid,r);observed=instant(item["observed_at"])
        if oid!=item["observation_id"] or oid in seen or not generated-timedelta(hours=1)<=observed<=generated: raise ValueError("invalid observation identity/time")
        seen.add(oid);rows.append((oid,sid,r,observed.isoformat()))
    if any(h["status"]=="ok" and not any(sid==s for _,s,_,_ in rows) for sid,h in health.items()): raise ValueError("empty successful source")
    return health,rows

def import_snapshot(bundle,registry,state):
    ids=[s["Source ID"] for s in registry["sources"]]
    if not set(SCOPE)<=set(ids) or not registry.get("canonical_edges"): raise ValueError("actual registry and graph required")
    # Reject malformed snapshots before touching the durable database.
    probe=Controller(":memory:","validation",ids,[s["Signal ID"] for s in registry["signals"]])
    try: health,rows=validate_snapshot(bundle,probe)
    finally: probe.close()
    rid="acceptance-"+bundle["content_sha256"][:24]
    c=Controller(str(state),rid,ids,[s["Signal ID"] for s in registry["signals"]],
        registry_fingerprint=digest(["acceptance-import",registry["workbook_sha256"],registry.get("graph_sha256"),sorted(SCOPE)]))
    try:
        with c.db:
            c.db.execute("""CREATE TABLE IF NOT EXISTS pl_acceptance_imports(
            digest TEXT PRIMARY KEY,run_id TEXT UNIQUE,runner_id TEXT,generated_at TEXT,imported_at TEXT)""")
            c.db.execute("INSERT OR IGNORE INTO pl_acceptance_imports VALUES(?,?,?,?,?)",(bundle["content_sha256"],rid,bundle["runner_id"],bundle["generated_at"],datetime.now(timezone.utc).isoformat()))
            for sid in ids:
                if sid not in health:
                    c.db.execute("UPDATE pl_tasks SET status='unconfigured',reason='outside bounded acceptance scope' WHERE run=? AND source=?",(rid,sid))
                else:
                    h=health[sid]
                    c.db.execute("UPDATE pl_tasks SET status=?,attempts=?,reason=?,updated=? WHERE run=? AND source=?",(h["status"],h["attempts"],h["reason"],h["updated_at"],rid,sid))
            for oid,sid,r,observed in rows:
                c.db.execute("INSERT OR IGNORE INTO pl_observations VALUES(?,?,?,?,?,?)",(oid,sid,r["signal"],r["identity"],json.dumps(r,sort_keys=True),observed))
                c.db.execute("INSERT OR IGNORE INTO pl_seen VALUES(?,?,?)",(rid,oid,observed))
        result=checkpoint(c,registry,set(SCOPE),set())
        result["acquisition_origin"]="bounded official API acceptance artifact; not local network acquisition"
        result["artifact_digest"]=bundle["content_sha256"]
        result["runner_id"]=bundle["runner_id"]
        result["local_network_attempts"]=0
        result["database_integrity"]=c.db.execute("PRAGMA integrity_check").fetchone()[0]
        return result
    finally:c.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--snapshot",required=True);p.add_argument("--registry",required=True);p.add_argument("--graph",required=True)
    p.add_argument("--data-dir",default=str(Path.home()/"Library/Application Support/PathLattice"))
    args=p.parse_args()
    os.umask(0o077)
    d=Path(args.data_dir).expanduser();d.mkdir(parents=True,exist_ok=True)
    with (d/"worker.lock").open("a+") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        reg=load_registry(args.registry);reg.update(load_graph(args.graph,reg))
        path=Path(args.snapshot)
        if path.stat().st_size>2_000_000: raise ValueError("snapshot too large")
        result=import_snapshot(json.loads(path.read_text()),reg,d/"state.sqlite")
        atomic_json(d/("checkpoint-"+result["report"]["run_id"]+".json"),result)
        print(json.dumps({k:v for k,v in result.items() if k not in {"observations","source_health","public_research_candidates"}},indent=2))
if __name__=="__main__":main()
