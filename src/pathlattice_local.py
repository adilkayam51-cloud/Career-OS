"""Unified local public-only PathLattice CLI. Run via python -m src.pathlattice_local."""
import argparse, fcntl, json, os, sqlite3, tempfile, uuid
from pathlib import Path
from datetime import datetime, timezone
from .pathlattice_registry import load_registry
from .pathlattice_controller import Controller,digest
from .pathlattice_ats import adapter,PROVIDERS
from .pathlattice_public import public_adapter
from .pathlattice_issuer import issuer_feed
from .pathlattice_graph import load_graph, relationship_context
from .pathlattice_changes import delta, candidate_queue
from .pathlattice_cadence import due_plan

OFFICIAL={"S063","S064","S065","S067","S091","S096"}
SUPPORTED=set(PROVIDERS)|OFFICIAL
def validate_config(config,registered):
    if set(config)-{"sources","issuer_feeds"}: raise ValueError("unexpected config keys")
    sources=config.get("sources",{})
    if not isinstance(sources,dict) or not set(sources)<=SUPPORTED.intersection(registered):
        raise ValueError("unknown or unsupported registered source")
    for sid,entries in sources.items():
        if not isinstance(entries,list) or len(entries)>20: raise ValueError("per-source configuration limit is 20")
        if any(not isinstance(e,dict) or e.get("permission_confirmed") is not True or not e.get("permission_basis") for e in entries):
            raise ValueError("each entry must have explicit permission confirmation and basis")
    feeds=config.get("issuer_feeds",{})
    if not isinstance(feeds,dict) or len(feeds)>20: raise ValueError("invalid issuer feed config")
    import re
    for sid,entry in feeds.items():
        if not re.fullmatch(r"EXT-ISSUER-[A-Za-z0-9_-]{1,40}",sid) or not isinstance(entry,dict):
            raise ValueError("invalid extension source ID")
        if entry.get("permission_confirmed") is not True or not entry.get("permission_basis"): raise ValueError("issuer permission required")
    return sources,feeds
def make_fetch(sources,feeds,*,json_fetch=None,feed_fetch=None,sec_agent=None):
    def fetch(sid):
        if sid in feeds: return issuer_feed(feeds[sid],fetch=feed_fetch)
        entries=sources.get(sid)
        if not entries: raise NotImplementedError("unconfigured source")
        if sid in PROVIDERS: return adapter(sid,sources,**({"fetch":json_fetch} if json_fetch else {}))
        return public_adapter(sid,entries,fetch=json_fetch,sec_agent=sec_agent)
    return fetch
def atomic_json(path,payload):
    path=Path(path)
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,delete=False) as f:
        json.dump(payload,f,indent=2,ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
        tmp=f.name
    os.replace(tmp,path)
def checkpoint(c,registry,configured,extension_ids):
    health=[dict(zip(("source_id","status","attempts","reason","updated_at"),r)) for r in c.db.execute("SELECT source,status,attempts,reason,updated FROM pl_tasks WHERE run=? ORDER BY source",(c.run_id,))]
    observations=[]
    for oid,source,payload,first,seen in c.db.execute("SELECT o.id,o.source,o.payload,o.first_seen,s.seen FROM pl_seen s JOIN pl_observations o ON o.id=s.observation WHERE s.run=? ORDER BY o.id",(c.run_id,)):
        observations.append(dict(observation_id=oid,source_id=source,first_seen=first,observed_at=seen,**json.loads(payload)))
    registered_count=len(registry["sources"])
    registry_health=[h for h in health if h["source_id"] not in extension_ids]
    good=sum(h["status"]=="ok" for h in registry_health)
    return dict(schema=registry["schema"],workbook_sha256=registry["workbook_sha256"],
        report=c.report(),registered_candidate_sources=registered_count,
        registered_accessible=good,registered_coverage_fraction=good/registered_count,
        configured_registered_sources=len(configured),extension_sources=len(extension_ids),
        canonical_signals_registered=len(registry["signals"]),parameters_registered=len(registry["parameters"]),
        canonical_graph_loaded=registry["canonical_edges"] is not None,
        graph_sha256=registry.get("graph_sha256"),relationship_context=relationship_context(registry,observations),
        source_health=health,observations=observations,
        comparable_snapshot_deltas=delta(c,observations),public_research_candidates=candidate_queue(observations),
        interpretation="New observation IDs are not necessarily new vacancies, funding, or market changes. No weighted score or vacancy closures inferred. No workbook sync performed.")
def execute(registry,config,state,run_id,*,max_sources=None,json_fetch=None,feed_fetch=None,sec_agent=None,respect_cadence=False):
    registered=[s["Source ID"] for s in registry["sources"]]
    sources,feeds=validate_config(config,registered)
    active={s for s,v in sources.items() if v}
    c=Controller(str(state),run_id,registered+sorted(feeds),[s["Signal ID"] for s in registry["signals"]],
                 registry_fingerprint=digest([registry["workbook_sha256"],registry.get("graph_sha256"),config]))
    try:
        # Explicitly distinguish absent configuration from a genuine network attempt.
        with c.db:
            for sid in registered:
                if sid not in active:
                    c.db.execute("UPDATE pl_tasks SET status='unconfigured',reason='no reviewed adapter/configuration' WHERE run=? AND source=? AND status='pending'",(run_id,sid))
        cadence=due_plan(c,active|set(feeds)) if respect_cadence else {}
        with c.db:
            for sid,plan in cadence.items():
                if not plan["due"]:
                    c.db.execute("UPDATE pl_tasks SET status='deferred',reason=? WHERE run=? AND source=? AND status='pending'",(plan["reason"],run_id,sid))
        c.run(make_fetch(sources,feeds,json_fetch=json_fetch,feed_fetch=feed_fetch,sec_agent=sec_agent),max_sources=max_sources)
        result=checkpoint(c,registry,active,set(feeds))
        result["cadence_plan"]=cadence
        if respect_cadence:
            rep=result["report"]
            held=sum(p["reason"]=="blocked_requires_reviewed_configuration_change" for p in cadence.values())
            result["scheduled_cycle_complete"]=bool(active or feeds) and not (rep["failed"] or rep["blocked"] or rep["pending"] or held)
        return result
    finally: c.close()
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--registry",required=True)
    p.add_argument("--config",required=True)
    p.add_argument("--graph",required=True,help="Canonical v1.1 JSON; never substitute legacy relationships")
    p.add_argument("--data-dir",default=str(Path.home()/"Library/Application Support/PathLattice"))
    p.add_argument("--run-id",help="Supply existing run ID to resume; omit for new run")
    p.add_argument("--max-sources",type=int,default=20)
    p.add_argument("--respect-cadence",action="store_true")
    args=p.parse_args(argv)
    if not 0<=args.max_sources<=120: p.error("max-sources must be between 0 and 120")
    os.umask(0o077)
    d=Path(args.data_dir).expanduser()
    d.mkdir(parents=True,exist_ok=True)
    os.chmod(d,0o700)
    with (d/"worker.lock").open("a+") as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: p.exit(2,"PathLattice worker already running\n")
        rid=args.run_id or uuid.uuid4().hex
        import re
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",rid): p.error("invalid run ID")
        registry=load_registry(args.registry)
        registry.update(load_graph(args.graph,registry))
        config=json.loads(Path(args.config).read_text())
        print("Run ID:",rid,flush=True)
        atomic_json(d/"current-run.json",{"run_id":rid,"started_at":datetime.now(timezone.utc).isoformat()})
        result=execute(registry,config,d/"state.sqlite",rid,max_sources=args.max_sources,sec_agent=os.environ.get("PATHLATTICE_SEC_USER_AGENT"),respect_cadence=args.respect_cadence)
        path=d/("checkpoint-"+rid+".json")
        atomic_json(path,result)
        print(json.dumps({k:v for k,v in result.items() if k not in {"observations","source_health","public_research_candidates"}},indent=2))
        print("Checkpoint:",path)
        return 0 if (result.get("scheduled_cycle_complete") if args.respect_cadence else result["report"]["coverage_complete"]) else 2
if __name__=="__main__": raise SystemExit(main())
