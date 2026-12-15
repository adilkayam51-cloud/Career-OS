"""Public-only source cadence. Defaults are polling ceilings, not release calendars.
Historical task health is authoritative; imported acceptance runs have a different
registry fingerprint. A blocked source stays held until reviewed config changes.
"""
from datetime import datetime,timezone,timedelta

HOURS={"S001":4,"S002":4,"S003":4,"S063":24,"S064":24,"S065":24,
       "S067":168,"S091":4,"S096":24}
def interval(sid):
    return timedelta(hours=HOURS.get(sid,6 if sid.startswith("EXT-ISSUER-") else 24))
def due_plan(c,active,now=None):
    now=now or datetime.now(timezone.utc)
    registry,started=c.db.execute("SELECT registry,started FROM pl_runs WHERE id=?",(c.run_id,)).fetchone()
    result={}
    for sid in sorted(active):
        prev=c.db.execute("""SELECT t.status,t.updated FROM pl_tasks t JOIN pl_runs r ON r.id=t.run
            WHERE t.source=? AND r.registry=? AND r.id<>? AND r.started<? AND t.status IN ('ok','failed','blocked')
            ORDER BY t.updated DESC LIMIT 1""",(sid,registry,c.run_id,started)).fetchone()
        if not prev: result[sid]={"due":True,"next_due":None,"reason":"first_scan"};continue
        status,updated=prev
        at=datetime.fromisoformat(updated)
        if status=="blocked":
            result[sid]={"due":False,"next_due":None,"reason":"blocked_requires_reviewed_configuration_change"};continue
        next_due=at+(interval(sid) if status=="ok" else timedelta(hours=1))
        result[sid]={"due":now>=next_due,"next_due":next_due.isoformat(),"reason":"normal_cadence" if status=="ok" else "failure_cooldown"}
    return result
