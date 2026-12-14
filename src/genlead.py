"""Read-only GenLead orchestration prototype. Providers are injected; no outreach."""
from __future__ import annotations
import json
import re
import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from urllib.parse import urlsplit

@dataclass(frozen=True)
class Contact:
    email: str
    employer: str  # canonical employer/domain, supplied by resolver
    lane: str
    source: str
    role: str
    evidence_date: str
    excerpt: str

class Engine:
    def __init__(self, path: str, run_id: str, targets=(25, 25)):
        if len(targets) != 2 or min(targets) < 0 or sum(targets) == 0:
            raise ValueError("invalid targets")
        self.db = sqlite3.connect(path)
        self.run_id = run_id
        self.targets = tuple(targets)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS gl_runs(id TEXT PRIMARY KEY, targets TEXT);
        CREATE TABLE IF NOT EXISTS gl_batches(run TEXT, id TEXT, PRIMARY KEY(run,id));
        CREATE TABLE IF NOT EXISTS gl_contacts(run TEXT,email TEXT,employer TEXT,lane TEXT,
          payload TEXT,status TEXT DEFAULT 'pending',reason TEXT,
          PRIMARY KEY(run,email));
        CREATE UNIQUE INDEX IF NOT EXISTS gl_one_employer ON gl_contacts(employer)
          WHERE status='verified';
        CREATE UNIQUE INDEX IF NOT EXISTS gl_one_email ON gl_contacts(email)
          WHERE status='verified';
        """)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO gl_runs VALUES (?,?)",(run_id,json.dumps(self.targets)))
        stored=self.db.execute("SELECT targets FROM gl_runs WHERE id=?",(run_id,)).fetchone()[0]
        if tuple(json.loads(stored)) != self.targets:
            raise ValueError("run targets changed")

    def close(self):
        self.db.close()

    def counts(self):
        rows=self.db.execute("SELECT status,lane,count(*) FROM gl_contacts WHERE run=? GROUP BY status,lane",(self.run_id,)).fetchall()
        return dict(discovered=sum(r[2] for r in rows),
                    pending=sum(r[2] for r in rows if r[0]=='pending'),
                    rejected=sum(r[2] for r in rows if r[0]=='rejected'),
                    verified_geo=sum(r[2] for r in rows if r[:2]==('verified','geo')),
                    verified_remote=sum(r[2] for r in rows if r[:2]==('verified','remote')))

    def complete(self):
        c=self.counts()
        return c['verified_geo']>=self.targets[0] and c['verified_remote']>=self.targets[1]

    def discovery(self, batch_id: str, search: Callable[[], Iterable[Contact]]):
        """Search and count immediately, without calling the verifier."""
        if self.db.execute("SELECT 1 FROM gl_batches WHERE run=? AND id=?",(self.run_id,batch_id)).fetchone():
            return self.counts()
        contacts=list(search()) # provider failure leaves batch retryable
        with self.db:
            for c in contacts:
                email=c.email.strip().casefold()
                if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email):
                    continue
                self.db.execute("INSERT OR IGNORE INTO gl_contacts(run,email,employer,lane,payload) VALUES(?,?,?,?,?)",
                    (self.run_id,email,c.employer.strip().casefold(),c.lane,json.dumps(asdict(c))))
            self.db.execute("INSERT INTO gl_batches VALUES(?,?)",(self.run_id,batch_id))
        return self.counts()

    def verification(self, verify: Callable[[Contact], tuple[str,str]], limit=100):
        """Provider must verify public recruitment evidence, fit, eligibility and suppression.
        A stale suppression snapshot must return pending, never verified."""
        rows=self.db.execute("SELECT email,payload,employer,lane FROM gl_contacts WHERE run=? AND status='pending' ORDER BY rowid LIMIT ?",(self.run_id,limit)).fetchall()
        for email,payload,employer,lane in rows:
            c=Contact(**json.loads(payload))
            if lane not in ('geo','remote') or not employer or not c.role or not c.excerpt or email not in c.excerpt.casefold() or urlsplit(c.source).scheme not in ('https','http') or not urlsplit(c.source).hostname:
                status,reason='rejected','missing_evidence'
            else:
                try:
                    datetime.fromisoformat(c.evidence_date)
                except ValueError:
                    status,reason='rejected','invalid_evidence_date'
                else:
                    status,reason=verify(c)
            if status not in ('verified','rejected','pending') or not reason:
                raise ValueError("invalid verifier result")
            with self.db:
                try:
                    self.db.execute("UPDATE gl_contacts SET status=?,reason=? WHERE run=? AND email=? AND status='pending'",(status,reason,self.run_id,email))
                except sqlite3.IntegrityError:
                    self.db.execute("UPDATE gl_contacts SET status='rejected',reason='duplicate_verified_employer_or_email' WHERE run=? AND email=?",(self.run_id,email))
        return self.counts()

    def run(self, batches, verify, max_batches=20, event=lambda *_: None):
        """Bounded deterministic scheduler; separate stages, interleaved in one worker.
        Stable batch IDs and a persistent file permit restart. No paid provider is enabled."""
        if max_batches < 0:
            raise ValueError("negative budget")
        if not self.complete():
            self.verification(verify)
        n=0
        for batch_id, search in batches:
            if self.complete():
                break
            if self.db.execute("SELECT 1 FROM gl_batches WHERE run=? AND id=?",(self.run_id,batch_id)).fetchone():
                continue
            if n>=max_batches:
                return self.report('batch_budget')
            try:
                event('discovered', self.discovery(batch_id,search))
                n+=1
                event('screened', self.verification(verify))
            except Exception as exc:
                return self.report('provider_or_stage_error:'+type(exc).__name__)
        return self.report('target_met' if self.complete() else 'query_plan_exhausted')

    def report(self, reason):
        return dict(run_id=self.run_id, complete=self.complete(), reason=reason, **self.counts())
