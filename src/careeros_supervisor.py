"""Local scheduler: durable logical slots and independently claimed work.
No network or private payloads in the public supervisor database.
"""
import argparse, contextlib, datetime as dt, fcntl, hashlib, json, os, re, signal, sqlite3, subprocess, sys, time
from pathlib import Path
from zoneinfo import ZoneInfo
from .pathlattice_local import atomic_json

IST=ZoneInfo("Asia/Kolkata")
UTC=dt.timezone.utc
SCHEDULE={"pathlattice":(420,660,900,1260),"tracker":(480,720,960,1320),
          "genlead":(540,780,1020,1380),"career-review":(630,870,1110),"weekly-public":(1140,)}
PUBLIC={"pathlattice","weekly-public"}
EVENTS={"reviewed-public-signal":"genlead","private-lead-staged":"career-review",
        "receipt-reconciliation-request":"tracker"}
TIMEOUT={"pathlattice":2400,"genlead":4500,"tracker":300,"career-review":300,"weekly-public":300}
def utcnow(): return dt.datetime.now(UTC)
def stamp(t): return t.astimezone(UTC).isoformat()
def parse(s): return dt.datetime.fromisoformat(s)
def key(*parts): return hashlib.sha256(json.dumps(parts,separators=(",",":")).encode()).hexdigest()[:32]
def latest_slot(worker,now):
    local=now.astimezone(IST)
    for offset in range(8):
        day=local.date()-dt.timedelta(days=offset)
        if worker=="weekly-public" and day.weekday()!=0: continue
        for minute in reversed(SCHEDULE[worker]):
            slot=dt.datetime.combine(day,dt.time(minute//60,minute%60),IST)
            if slot<=local: return slot
    raise ValueError("no slot")

class Queue:
    def __init__(self,path,scope):
        self.scope=scope
        self.db=sqlite3.connect(path,timeout=30)
        self.db.row_factory=sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS supervisor_meta(k TEXT PRIMARY KEY,v TEXT);
        CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY,worker TEXT,kind TEXT,ref TEXT,
          due TEXT,status TEXT,attempts INTEGER DEFAULT 0,started TEXT,ended TEXT,detail TEXT);
        CREATE TABLE IF NOT EXISTS health(worker TEXT PRIMARY KEY,heartbeat TEXT,task TEXT,phase TEXT);
        """)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO supervisor_meta VALUES('scope',?)",(scope,))
            if self.db.execute("SELECT v FROM supervisor_meta WHERE k='scope'").fetchone()[0]!=scope:
                raise ValueError("wrong queue scope")
            self.db.execute("INSERT OR IGNORE INTO supervisor_meta VALUES('activated_at',?)",(stamp(utcnow()),))
    def close(self): self.db.close()
    def check(self,worker):
        if worker not in SCHEDULE or (worker in PUBLIC)!=(self.scope=="public"): raise ValueError("worker scope mismatch")
    def enqueue(self,worker,kind,ref,due):
        self.check(worker)
        if kind!="slot" and (self.scope!="private" or EVENTS.get(kind)!=worker): raise ValueError("event scope mismatch")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",ref): raise ValueError("opaque reference required")
        task=key(worker,kind,ref)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO tasks(id,worker,kind,ref,due,status) VALUES(?,?,?,?,?,'queued')",(task,worker,kind,ref,stamp(due)))
        return task
    def schedule(self,worker,now):
        self.check(worker)
        slot=latest_slot(worker,now)
        activated=parse(self.db.execute("SELECT v FROM supervisor_meta WHERE k='activated_at'").fetchone()[0])
        # No pre-install backfill. After sleep, coalesce missed windows into the latest slot.
        if slot<activated:return None
        grace=dt.timedelta(days=2) if worker=="weekly-public" else dt.timedelta(hours=3)
        if now-slot>grace:
            with self.db:self.db.execute("UPDATE tasks SET status='coalesced',ended=?,detail='missed grace window' WHERE worker=? AND kind='slot' AND status='queued' AND due<?",(stamp(now),worker,stamp(now-grace)))
            return None
        ref=slot.strftime("%Y%m%dT%H%M")
        task=self.enqueue(worker,"slot",ref,slot)
        with self.db:
            self.db.execute("UPDATE tasks SET status='coalesced',ended=?,detail='superseded by latest slot' WHERE worker=? AND kind='slot' AND id<>? AND status='queued' AND due<?",(stamp(now),worker,task,stamp(slot)))
        return task
    def event(self,kind,ref,now):
        if self.scope!="private" or kind not in EVENTS: raise ValueError("event not allowed")
        return self.enqueue(EVENTS[kind],kind,ref,now)
    def beat(self,worker,task,phase,now):
        with self.db:self.db.execute("INSERT INTO health VALUES(?,?,?,?) ON CONFLICT(worker) DO UPDATE SET heartbeat=excluded.heartbeat,task=excluded.task,phase=excluded.phase",(worker,stamp(now),task,phase))
    def recover(self,worker,now):
        # Caller MUST hold exclusive worker lock. No blind process termination/retry.
        self.check(worker)
        with self.db:
            self.db.execute("UPDATE tasks SET status='interrupted',ended=?,detail='worker exited without receipt; explicit retry required' WHERE worker=? AND status='running'",(stamp(now),worker))
    def claim(self,worker,now):
        self.check(worker)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row=self.db.execute("SELECT * FROM tasks WHERE worker=? AND status='queued' AND due<=? ORDER BY due,id LIMIT 1",(worker,stamp(now))).fetchone()
            if row:self.db.execute("UPDATE tasks SET status='running',attempts=attempts+1,started=?,ended=NULL WHERE id=?",(stamp(now),row["id"]))
            self.db.commit()
            return dict(row) if row else None
        except BaseException:self.db.rollback();raise
    def finish(self,task,status,detail,now):
        if status not in {"completed","incomplete","failed","interrupted","review-required"}:raise ValueError("invalid terminal status")
        with self.db:self.db.execute("UPDATE tasks SET status=?,detail=?,ended=? WHERE id=? AND status='running'",(status,detail[:500],stamp(now),task))
    def retry(self,task,now):
        with self.db:
            cur=self.db.execute("UPDATE tasks SET status='queued',due=?,detail='explicit retry' WHERE id=? AND status IN ('failed','interrupted','incomplete') AND attempts<2",(stamp(now),task))
            return cur.rowcount==1
    def status(self):
        return {"scope":self.scope,"tasks":[dict(r) for r in self.db.execute("SELECT * FROM tasks ORDER BY due DESC LIMIT 100")],
                "health":[dict(r) for r in self.db.execute("SELECT * FROM health ORDER BY worker")]}

@contextlib.contextmanager
def worker_lock(root,worker):
    with (root/(worker+".lock")).open("a+") as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:yield False;return
        yield True

def terminate(proc):
    if proc.poll() is not None:return
    os.killpg(proc.pid,signal.SIGTERM)
    try:proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid,signal.SIGKILL);proc.wait()

def subprocess_run(command,q,worker,task,root):
    logfile=root/(task+".log")
    with logfile.open("ab") as f:
        proc=subprocess.Popen(command,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
        deadline=time.monotonic()+TIMEOUT[worker]
        try:
            while proc.poll() is None:
                q.beat(worker,task,"running",utcnow())
                if time.monotonic()>=deadline:
                    terminate(proc);return "interrupted","time budget reached; checkpoint retained"
                time.sleep(2)
            code=proc.returncode
            return ("completed" if code==0 else "incomplete" if code==2 else "failed"),"exit="+str(code)+"; see local log"
        finally:terminate(proc)

def execute(worker,task,q,root,repo,local_execution):
    # Scope-specific supervisors never read the other database.
    rid="sched-"+task["id"]
    launcher=["/bin/bash",str(repo/"scripts/Start_CareerOS.command")]
    if worker=="pathlattice":
        public=Path.home()/"Library/Application Support/PathLattice"
        return subprocess_run([sys.executable,"-m","src.pathlattice_local","--registry",str(public/"registry.xlsx"),
            "--graph",str(public/"canonical-graph.json"),"--config",str(public/"sources.json"),
            "--data-dir",str(public),"--run-id",rid,"--respect-cadence"],q,worker,task["id"],root)
    if worker=="genlead" and local_execution:
        return subprocess_run(launcher+["research",rid,"--budget","20" if task["kind"]=="slot" else "5"],q,worker,task["id"],root)
    if worker=="weekly-public":
        # Public aggregate only; no private data, no unsubstantiated trend claims.
        public=Path.home()/"Library/Application Support/PathLattice"
        state=public/"state.sqlite"
        if not state.is_file():return "review-required","public observation database missing"
        with contextlib.closing(sqlite3.connect(state.resolve().as_uri()+"?mode=ro",uri=True)) as db:
            end=utcnow();start=end-dt.timedelta(days=7);prior=start-dt.timedelta(days=7)
            def count(a,b):
                return dict(db.execute("""SELECT o.signal,count(DISTINCT o.id) FROM pl_seen s JOIN pl_observations o ON o.id=s.observation
                    WHERE s.seen>=? AND s.seen<? GROUP BY o.signal""",(stamp(a),stamp(b))))
            report={"window_start":stamp(start),"window_end":stamp(end),"observations_by_signal":count(start,end),
                "prior_observations_by_signal":count(prior,start),"interpretation":"Coverage counts, not market growth; independent source and period comparability review required."}
        atomic_json(root/("weekly-"+rid+".json"),report)
        return "review-required","public coverage summary saved; substantive weekly review pending"
    if worker=="tracker":
        return "review-required","canonical Tracker Sync remains external; no automatic reconciliation claimed"
    if worker=="career-review":
        inbox=Path.home()/"Library/Application Support/CareerOS/review-inbox.sqlite"
        if not inbox.is_file():return "review-required","private review inbox missing"
        with contextlib.closing(sqlite3.connect(inbox.resolve().as_uri()+"?mode=ro",uri=True)) as db:
            counts=dict(db.execute("SELECT stage,count(*) FROM review_inbox GROUP BY stage"))
        atomic_json(root/("review-"+rid+".json"),{"stage_counts":counts,"applications":0,"authorization":"none"})
        return "review-required","private review counts saved; independent qualification required"
    return "review-required","local GenLead disabled pending explicit scheduler cutover"

def observe_private_events(q,worker,now,home=None):
    """Observe validated public hints or private inbox IDs; no payload crosses back."""
    base=(home or Path.home())/"Library/Application Support"
    if worker=="genlead":
        from .public_intelligence_gateway import consume
        path=base/"PathLattice/PublicHandoff/signals.json"
        if not path.is_file():return
        try:hints=consume(json.loads(path.read_text()),now)
        except (OSError,ValueError,KeyError,TypeError):return
        refs=sorted({x["observation_id"] for x in hints if x["employer_domain"] and x["action"]=="research"})
        if not refs:return
        ref=key("reviewed",*refs)
        if q.db.execute("SELECT 1 FROM tasks WHERE worker='genlead' AND kind='reviewed-public-signal' AND due>=?",(stamp(now-dt.timedelta(hours=4)),)).fetchone():return
        q.event("reviewed-public-signal",ref,now)
    elif worker=="career-review":
        path=base/"CareerOS/review-inbox.sqlite"
        if not path.is_file():return
        try:
            with contextlib.closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
                refs=sorted(r[0] for r in db.execute("SELECT id FROM review_inbox WHERE stage='REVIEW_REQUIRED'"))
        except sqlite3.Error:return
        if refs:q.event("private-lead-staged",key("review",*refs),now)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--scope",choices=["public","private"],required=True)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--repo",type=Path,default=Path(__file__).resolve().parents[1])
    sub=p.add_subparsers(dest="cmd",required=True)
    t=sub.add_parser("tick");t.add_argument("worker",choices=SCHEDULE);t.add_argument("--local-execution",action="store_true")
    e=sub.add_parser("event");e.add_argument("kind",choices=EVENTS);e.add_argument("ref")
    r=sub.add_parser("retry");r.add_argument("task")
    sub.add_parser("status")
    a=p.parse_args();os.umask(0o077);a.root.mkdir(parents=True,exist_ok=True)
    q=Queue(a.root/"supervisor.sqlite",a.scope)
    try:
        if a.cmd=="status":print(json.dumps(q.status(),indent=2));return
        if a.cmd=="event":print(q.event(a.kind,a.ref,utcnow()));return
        if a.cmd=="retry":print(json.dumps({"requeued":q.retry(a.task,utcnow())}));return
        q.check(a.worker)
        with worker_lock(a.root,a.worker) as acquired:
            if not acquired:return
            q.recover(a.worker,utcnow());q.schedule(a.worker,utcnow())
            if a.scope=="private":observe_private_events(q,a.worker,utcnow())
            task=q.claim(a.worker,utcnow())
            q.beat(a.worker,task["id"] if task else None,"idle" if not task else "starting",utcnow())
            if task:
                try:status,detail=execute(a.worker,task,q,a.root,a.repo,a.local_execution)
                except Exception as exc:status,detail="failed",type(exc).__name__
                q.finish(task["id"],status,detail,utcnow());q.beat(a.worker,task["id"],status,utcnow())
        atomic_json(a.root/(a.worker+"-status.json"),q.status())
    finally:q.close()
if __name__=="__main__":main()
