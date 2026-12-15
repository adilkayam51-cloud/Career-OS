"""Public-only PathLattice local controller, no paid providers or private candidate inputs."""
from __future__ import annotations
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from urllib.parse import urlsplit

def now():
    return datetime.now(timezone.utc).isoformat()

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":")).encode()).hexdigest()

class Controller:
    def __init__(self,path,run_id,source_ids,signal_ids,*,registry_fingerprint=None):
        self.db=sqlite3.connect(path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.run_id=run_id
        self.sources=tuple(dict.fromkeys(source_ids))
        self.signals=set(signal_ids)
        if not self.sources or not self.signals:
            raise ValueError("registry required")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS pl_runs(id TEXT PRIMARY KEY,registry TEXT,started TEXT,heartbeat TEXT);
        CREATE TABLE IF NOT EXISTS pl_tasks(run TEXT,source TEXT,status TEXT,attempts INTEGER,reason TEXT,updated TEXT,PRIMARY KEY(run,source));
        CREATE TABLE IF NOT EXISTS pl_observations(id TEXT PRIMARY KEY,source TEXT,signal TEXT,identity TEXT,payload TEXT,first_seen TEXT);
        CREATE TABLE IF NOT EXISTS pl_seen(run TEXT,observation TEXT,seen TEXT,PRIMARY KEY(run,observation));
        """)
        registry=digest([self.sources,sorted(self.signals),registry_fingerprint])
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO pl_runs VALUES(?,?,?,?)",(run_id,registry,now(),now()))
            if self.db.execute("SELECT registry FROM pl_runs WHERE id=?",(run_id,)).fetchone()[0]!=registry:
                raise ValueError("registry changed within run")
            self.db.executemany("INSERT OR IGNORE INTO pl_tasks VALUES(?,?,'pending',0,NULL,?)",[(run_id,s,now()) for s in self.sources])

    def close(self):
        self.db.close()

    def validate(self,source,row):
        required={"signal","identity","url","event_time","value","unit","period","evidence","permission"}
        if set(row)!=required or row["signal"] not in self.signals:
            raise ValueError("invalid observation fields")
        u=urlsplit(row["url"])
        if u.scheme!="https" or not u.hostname or u.username or u.password:
            raise ValueError("invalid evidence URL")
        if row["permission"]!="public_use_confirmed":
            raise PermissionError("unconfirmed source permission")
        if not all(row[k] for k in ("identity","event_time","unit","period","evidence")) or row["value"] is None:
            raise ValueError("missing evidence")
        dt=datetime.fromisoformat(row["event_time"].replace("Z","+00:00"))
        if dt.tzinfo is None or dt>datetime.now(timezone.utc):
            raise ValueError("invalid event timestamp")
        # Observation identity excludes retrieval timestamps, includes source and evidence value.
        oid=digest([source,row["signal"],row["identity"],dt.astimezone(timezone.utc).isoformat(),row["value"],row["unit"],row["period"]])
        return oid

    def scan(self,source,fetch,retries=2):
        if source not in self.sources:
            raise ValueError("unknown source")
        state=self.db.execute("SELECT status,attempts FROM pl_tasks WHERE run=? AND source=?",(self.run_id,source)).fetchone()
        if state[0]=="ok": return
        if retries<0: raise ValueError('negative retry limit')
        for attempt in range(retries+1):
            with self.db:
                self.db.execute("UPDATE pl_tasks SET status='running',attempts=attempts+1,updated=? WHERE run=? AND source=?",(now(),self.run_id,source))
            try:
                rows=list(fetch(source))
                validated=[(self.validate(source,r),r) for r in rows]
                with self.db:
                    for oid,r in validated:
                        self.db.execute("INSERT OR IGNORE INTO pl_observations VALUES(?,?,?,?,?,?)",(oid,source,r["signal"],r["identity"],json.dumps(r,sort_keys=True),now()))
                        self.db.execute("INSERT OR IGNORE INTO pl_seen VALUES(?,?,?)",(self.run_id,oid,now()))
                    self.db.execute("UPDATE pl_tasks SET status='ok',reason=NULL,updated=? WHERE run=? AND source=?",(now(),self.run_id,source))
                return
            except NotImplementedError:
                reason,status="no_reviewed_adapter_or_configuration","unconfigured"
                break
            except PermissionError as exc:
                reason,status=str(exc)[:240] or "permission_or_access_denied","blocked"
                break
            except (TimeoutError,ConnectionError):
                reason,status="transient_provider_failure","failed"
                if attempt<retries:
                    import time
                    time.sleep(2**attempt)
                    continue
                break
            except Exception as exc:
                reason,status=type(exc).__name__,"failed"
                break
        with self.db:
            self.db.execute("UPDATE pl_tasks SET status=?,reason=?,updated=? WHERE run=? AND source=?",(status,reason,now(),self.run_id,source))

    def run(self,fetch,*,max_sources=None):
        if max_sources is not None and max_sources<0: raise ValueError("negative source budget")
        count=0
        for source in self.sources:
            status=self.db.execute("SELECT status FROM pl_tasks WHERE run=? AND source=?",(self.run_id,source)).fetchone()[0]
            if status in ("ok","blocked","unconfigured"): continue
            if max_sources is not None and count>=max_sources: break
            self.scan(source,fetch)
            count+=1
            with self.db:
                self.db.execute("UPDATE pl_runs SET heartbeat=? WHERE id=?",(now(),self.run_id))
        return self.report()

    def report(self):
        rows=dict(self.db.execute("SELECT status,count(*) FROM pl_tasks WHERE run=? GROUP BY status",(self.run_id,)))
        observed=self.db.execute("SELECT count(*) FROM pl_seen WHERE run=?",(self.run_id,)).fetchone()[0]
        fresh=self.db.execute("""SELECT count(*) FROM pl_seen s WHERE s.run=? AND NOT EXISTS
        (SELECT 1 FROM pl_seen p JOIN pl_runs pr ON pr.id=p.run JOIN pl_runs cr ON cr.id=s.run
        WHERE p.observation=s.observation AND pr.started<cr.started)""",(self.run_id,)).fetchone()[0]
        signals=self.db.execute("SELECT count(DISTINCT o.signal) FROM pl_seen s JOIN pl_observations o ON o.id=s.observation WHERE s.run=?",(self.run_id,)).fetchone()[0]
        return dict(run_id=self.run_id,registered=len(self.sources),accessible=rows.get("ok",0),
                    blocked=rows.get("blocked",0),failed=rows.get("failed",0),unconfigured=rows.get("unconfigured",0),
                    attempted=sum(rows.get(k,0) for k in ("ok","blocked","failed","running")),
                    pending=rows.get("pending",0)+rows.get("running",0),
                    observations=observed,new_observation_ids=fresh,signals_observed=signals,
                    coverage_complete=rows.get("ok",0)==len(self.sources))
