"""Local integration entry point. No sends, drafts, ATS actions or production writes."""
import argparse, fcntl, json, os, re, sqlite3, time
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlsplit
from .public_intelligence_gateway import publish,consume,prioritize,domain
from .careeros_suppression import load_suppression
from .genlead import Engine
from .genlead_free import discover,screen
from .pathlattice_local import atomic_json
from .pathlattice_controller import digest

def now(): return datetime.now(timezone.utc).isoformat()
def read_json(p): return json.loads(Path(p).read_text(encoding="utf-8"))
def safe_manifest(entries):
    if not isinstance(entries,list): raise ValueError("manifest must be a list")
    result=[];seen=set()
    for e in entries:
        if not isinstance(e,dict) or set(e)-{"url","employer","lane","role","access_permitted","employer_alias","permission_basis"}:
            raise ValueError("unexpected manifest fields")
        if e.get("access_permitted") is not True or not e.get("permission_basis"): raise PermissionError("reviewed source permission required")
        if e["lane"] not in {"geo","remote"}: raise ValueError("invalid lane")
        d=domain(e["employer"]);u=urlsplit(e["url"])
        if u.scheme!="https" or u.username or u.password or u.port not in (None,443) or not u.hostname or (u.hostname!=d and not u.hostname.endswith("."+d)):
            raise ValueError("manifest requires employer-controlled HTTPS page")
        if e["url"] in seen: continue
        result.append(dict(e,employer=d));seen.add(e["url"])
    return result
def run_research(state,run_id,entries,suppression,hints=(),budget=100,search=discover):
    if not 0<=budget<=1000: raise ValueError("invalid budget")
    entries=safe_manifest(entries)
    ordered=prioritize(entries,hints)
    engine=Engine(str(state),run_id)
    held=set(suppression.get("employers",[]));aliases=set(suppression.get("aliases",[]))
    try:
        engine.db.executescript("""CREATE TABLE IF NOT EXISTS gl_integrated_runs(run TEXT PRIMARY KEY,manifest TEXT,created TEXT);
        CREATE TABLE IF NOT EXISTS gl_source_health(run TEXT,batch TEXT,status TEXT,attempts INTEGER,reason TEXT,updated TEXT,PRIMARY KEY(run,batch));""")
        fingerprint=digest(entries)
        with engine.db:
            engine.db.execute("INSERT OR IGNORE INTO gl_integrated_runs VALUES(?,?,?)",(run_id,fingerprint,now()))
            if engine.db.execute("SELECT manifest FROM gl_integrated_runs WHERE run=?",(run_id,)).fetchone()[0]!=fingerprint:
                raise ValueError("source manifest changed; use new run ID")
        def health(key,status,reason,attempts=0):
            with engine.db:
                engine.db.execute("""INSERT INTO gl_source_health VALUES(?,?,?,?,?,?)
                ON CONFLICT(run,batch) DO UPDATE SET status=excluded.status,attempts=gl_source_health.attempts+excluded.attempts,reason=excluded.reason,updated=excluded.updated""",
                    (run_id,key,status,attempts,reason,now()))
        def verify(c):
            return screen(c,suppression)
        # No pending starvation: evaluate all current pending rows on each pass.
        engine.verification(verify,limit=max(1,engine.counts()["pending"]))
        n=0
        for e in ordered:
            key=digest(e)
            prev=engine.db.execute("SELECT status,attempts FROM gl_source_health WHERE run=? AND batch=?",(run_id,key)).fetchone()
            if e["employer"] in held or str(e.get("employer_alias","")).strip().casefold() in aliases:
                health(key,"held","private_suppression");continue
            if prev and prev[0] in {"blocked","held"}: continue
            if engine.db.execute("SELECT 1 FROM gl_batches WHERE run=? AND id=?",(run_id,key)).fetchone(): continue
            if engine.complete() or n>=budget: break
            n+=1
            for attempt in range(3):
                health(key,"running","",1)
                try:
                    engine.discovery(key,lambda:search(e))
                    health(key,"ok","")
                    break
                except Exception as exc:
                    code=getattr(exc,"code",None)
                    if isinstance(exc,PermissionError) or code in (401,403,429):
                        health(key,"blocked","access_or_rate_limit");break
                    if isinstance(exc,(TimeoutError,ConnectionError,OSError)) and code not in (404,) and attempt<2:
                        time.sleep(2**attempt);continue
                    health(key,"failed",type(exc).__name__);break
            engine.verification(verify,limit=max(1,engine.counts()["pending"]))
        statuses=dict(engine.db.execute("SELECT status,count(*) FROM gl_source_health WHERE run=? GROUP BY status",(run_id,)))
        completed=engine.db.execute("SELECT count(*) FROM gl_batches WHERE run=?",(run_id,)).fetchone()[0]
        reason="target_met" if engine.complete() else "budget_reached" if n>=budget else "approved_source_plan_exhausted_or_blocked"
        result=engine.report(reason)
        result.update(configured_sources=len(entries),completed_batches=completed,source_statuses=statuses,
                      attempted_this_call=n,reviewed_public_hints=len(hints),clearance="pending_independent_review",
                      note="No verified lead without independent recruitment, eligibility and suppression review.")
        return result
    finally: engine.close()

def stage_private(genlead_db,run_id,inbox):
    """Durable private review inbox; never marks READY or calls CareerOS action gateway."""
    uri=Path(genlead_db).resolve().as_uri()+"?mode=ro"
    src=sqlite3.connect(uri,uri=True)
    try: rows=src.execute("SELECT email,payload,status,reason FROM gl_contacts WHERE run=? AND status IN ('pending','verified')",(run_id,)).fetchall()
    finally: src.close()
    db=sqlite3.connect(inbox)
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS review_inbox(id TEXT PRIMARY KEY,run TEXT,contact TEXT,lead_status TEXT,
            lead_reason TEXT,stage TEXT,updated TEXT)""")
        with db:
            for email,payload,status,reason in rows:
                # Private bridge retains evidence for independent human review. No job ID invented.
                key=digest([run_id,email])
                db.execute("""INSERT INTO review_inbox VALUES(?,?,?,?,?,'REVIEW_REQUIRED',?)
                    ON CONFLICT(id) DO UPDATE SET contact=excluded.contact,lead_status=excluded.lead_status,lead_reason=excluded.lead_reason,updated=excluded.updated""",
                    (key,run_id,payload,status,reason,now()))
            # Withdraw previously staged contacts that are no longer eligible for review.
            current={digest([run_id,e]) for e,*_ in rows}
            for key, in db.execute("SELECT id FROM review_inbox WHERE run=?",(run_id,)).fetchall():
                if key not in current: db.execute("UPDATE review_inbox SET stage='WITHDRAWN',updated=? WHERE id=?",(now(),key))
        return {"run_id":run_id,"review_candidates":len(rows),"ready_email":0,"ready_ats":0,"applications":0,"tracker_writeback":"not_performed"}
    finally: db.close()

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="cmd",required=True)
    q=sub.add_parser("publish");q.add_argument("--checkpoint",required=True);q.add_argument("--reviews",required=True);q.add_argument("--output",required=True)
    q=sub.add_parser("research");q.add_argument("--manifest",required=True);q.add_argument("--ledger",required=True);q.add_argument("--hints");q.add_argument("--run-id",required=True);q.add_argument("--data-dir",required=True);q.add_argument("--budget",type=int,default=100);q.add_argument("--private-inbox",required=True)
    args=p.parse_args(argv)
    os.umask(0o077)
    if args.cmd=="publish":
        envelope=publish(read_json(args.checkpoint),read_json(args.reviews))
        atomic_json(Path(args.output),envelope)
        print(json.dumps({"published_hints":len(envelope["signals"]),"applications":0}));return 0
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",args.run_id):p.error("invalid run ID")
    d=Path(args.data_dir);d.mkdir(parents=True,exist_ok=True);os.chmod(d,0o700)
    inbox=Path(args.private_inbox);inbox.parent.mkdir(parents=True,exist_ok=True)
    with (d/"worker.lock").open("a+") as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: p.exit(2,"GenLead worker already running\n")
        hints=[];hint_state="unavailable_independent_research"
        if args.hints:
            try: hints=consume(read_json(args.hints));hint_state="reviewed_hints_loaded"
            except (ValueError,KeyError,TypeError,OSError): hint_state="invalid_or_missing_independent_research"
        snap=load_suppression(args.ledger)
        report=run_research(d/"state.sqlite",args.run_id,read_json(args.manifest),snap,hints,args.budget)
        handoff=stage_private(d/"state.sqlite",args.run_id,inbox)
        report.update(public_signal_state=hint_state,private_suppression_rows=snap["source_rows"],career_review=handoff)
        atomic_json(d/("integrated-"+args.run_id+".json"),report)
        print(json.dumps(report,indent=2));return 0 if report["complete"] else 2
if __name__=="__main__": raise SystemExit(main())
