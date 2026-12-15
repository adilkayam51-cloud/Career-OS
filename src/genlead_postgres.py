"""PostgreSQL runtime for GenLead. Uses injected public-search and verification providers.
No outreach capabilities. One discovery controller per run; verification uses row locks.
Connection credentials are supplied by deployment environment, never by source code.
"""
from __future__ import annotations
import json
import re
from dataclasses import asdict
from datetime import datetime
from urllib.parse import urlsplit
from .genlead import Contact

class PostgresEngine:
    def __init__(self, conn, run_id, targets=(25,25)):
        if len(targets)!=2 or min(targets)<0 or sum(targets)==0:
            raise ValueError("invalid targets")
        self.conn, self.run_id, self.targets = conn, run_id, tuple(targets)
        with conn.transaction():
            conn.execute("INSERT INTO genlead.runs(id,geo_target,remote_target) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING",(run_id,*targets))
            row=conn.execute("SELECT geo_target,remote_target FROM genlead.runs WHERE id=%s",(run_id,)).fetchone()
            if tuple(row)!=self.targets:
                raise ValueError("run targets changed")

    def counts(self):
        with self.conn.transaction():
            rows=self.conn.execute("SELECT status,lane,count(*) FROM genlead.contacts WHERE run_id=%s GROUP BY status,lane",(self.run_id,)).fetchall()
        return dict(discovered=sum(r[2] for r in rows),
                    pending=sum(r[2] for r in rows if r[0]=='pending'),
                    rejected=sum(r[2] for r in rows if r[0]=='rejected'),
                    verified_geo=sum(r[2] for r in rows if r[:2]==('verified','geo')),
                    verified_remote=sum(r[2] for r in rows if r[:2]==('verified','remote')))

    def complete(self):
        c=self.counts()
        return c['verified_geo']>=self.targets[0] and c['verified_remote']>=self.targets[1]

    def done_batch(self,batch_id):
        with self.conn.transaction():
            return bool(self.conn.execute("SELECT 1 FROM genlead.batches WHERE run_id=%s AND batch_id=%s",(self.run_id,batch_id)).fetchone())

    def discovery(self,batch_id,query,search):
        if self.done_batch(batch_id):
            return self.counts()
        contacts=list(search(query))
        with self.conn.transaction():
            for c in contacts:
                email=c.email.strip().casefold()
                if c.lane not in ('geo','remote') or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email):
                    continue
                self.conn.execute("INSERT INTO genlead.contacts(run_id,email,employer,lane,evidence) VALUES(%s,%s,%s,%s,%s::jsonb) ON CONFLICT DO NOTHING",(self.run_id,email,c.employer.strip().casefold(),c.lane,json.dumps(asdict(c))))
            self.conn.execute("INSERT INTO genlead.batches(run_id,batch_id,query_text) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING",(self.run_id,batch_id,query))
        return self.counts()

    def verification(self,verify,limit=100):
        # A verifier must not send mail. Unknown or stale suppression returns pending.
        # Lock one bounded batch; independent workers skip claimed rows.
        import psycopg
        with self.conn.transaction():
            rows=self.conn.execute("SELECT email,evidence FROM genlead.contacts WHERE run_id=%s AND status='pending' ORDER BY created_at,email LIMIT %s FOR UPDATE SKIP LOCKED",(self.run_id,limit)).fetchall()
            for email,payload in rows:
                c=Contact(**payload)
                if not c.employer or not c.role or email not in c.excerpt.casefold() or urlsplit(c.source).scheme not in ('http','https') or not urlsplit(c.source).hostname:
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
                try:
                    with self.conn.transaction(): # savepoint for concurrent uniqueness conflict
                        self.conn.execute("UPDATE genlead.contacts SET status=%s,reason=%s WHERE run_id=%s AND email=%s",(status,reason,self.run_id,email))
                except psycopg.errors.UniqueViolation:
                    self.conn.execute("UPDATE genlead.contacts SET status='rejected',reason='duplicate_verified_employer_or_email' WHERE run_id=%s AND email=%s",(self.run_id,email))
        return self.counts()

    def run(self,batches,search,verify,max_batches=20,event=lambda *_:None):
        if max_batches<0:
            raise ValueError("negative budget")
        n=0
        try:
            if not self.complete():
                self.verification(verify)
            for batch_id,query in batches:
                if self.complete():
                    return self.report('target_met')
                if self.done_batch(batch_id):
                    continue
                if n>=max_batches:
                    return self.report('batch_budget')
                event('discovered',self.discovery(batch_id,query,search))
                n+=1
                event('screened',self.verification(verify))
        except Exception as exc:
            return self.report('provider_or_stage_error:'+type(exc).__name__)
        return self.report('target_met' if self.complete() else 'query_plan_exhausted')

    def report(self,reason):
        return dict(run_id=self.run_id,complete=self.complete(),reason=reason,**self.counts())
